"""v0.76.0 上云前置：登录令牌改为 HMAC 签名，dev_<user_id> 仅开发态兼容。"""

from __future__ import annotations

import stat
from pathlib import Path

from server import auth
from tests.helpers import login


def _token(headers: dict) -> str:
    return headers["Authorization"].split(" ", 1)[1]


def test_issued_token_is_hmac_signed(client):
    user, headers = login(client, "签名用户")
    token = _token(headers)
    assert token.startswith("s1.")
    assert token.split(".")[1] == user["id"]
    assert token != f"dev_{user['id']}"  # 不再可凭 id 伪造
    assert len(token.rsplit(".", 1)[1]) == 32


def test_tampered_or_forged_signature_rejected(client):
    user, headers = login(client, "被篡改")
    token = _token(headers)
    # 篡改签名末位
    bad_sig = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert client.get("/api/v1/me/account", headers={"Authorization": f"Bearer {bad_sig}"}).status_code == 401
    # 空签名/伪造签名
    forged = f"s1.{user['id']}.{'0' * 32}"
    assert client.get("/api/v1/me/account", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    # 用别人的 user_id 配自己的签名（签名与 id 不匹配）
    _, other_headers = login(client, "另一位")
    other_id = _token(other_headers).split(".")[1]
    sig = token.rsplit(".", 1)[1]
    swapped = f"s1.{other_id}.{sig}"
    assert client.get("/api/v1/me/account", headers={"Authorization": f"Bearer {swapped}"}).status_code == 401
    # 原令牌仍有效
    assert client.get("/api/v1/me/account", headers=headers).status_code == 200


def test_dev_token_only_when_dev_auth_enabled(client, monkeypatch):
    user, headers = login(client, "开发态")
    dev = f"dev_{user['id']}"
    monkeypatch.setenv("DEV_AUTH", "0")
    # 关闭开发态后 dev_<id> 失效（上公网必须 DEV_AUTH=0）
    assert client.get("/api/v1/me/account", headers={"Authorization": f"Bearer {dev}"}).status_code == 401
    # 签名令牌不受 DEV_AUTH 影响
    assert client.get("/api/v1/me/account", headers=headers).status_code == 200


def test_secret_file_created_0600_and_survives_restart(client, db_file):
    user, headers = login(client, "重启前后")
    path = Path(db_file).parent / "token_secret"
    assert path.exists()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    before = path.read_text().strip()
    auth._SECRET_CACHE.clear()  # 模拟进程重启后重新读取同一份密钥
    assert client.get("/api/v1/me/account", headers=headers).status_code == 200
    assert path.read_text().strip() == before


def test_secret_env_change_invalidates_old_tokens(client, monkeypatch):
    _, headers = login(client, "换密钥")
    monkeypatch.setenv("SHICI_TOKEN_SECRET", "k" * 64)
    assert client.get("/api/v1/me/account", headers=headers).status_code == 401
