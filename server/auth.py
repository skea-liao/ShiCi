"""鉴权：HMAC 签名令牌 `s1.<user_id>.<sig>`，仅开发态兼容旧 `dev_<user_id>`。

token 来源按优先级：Authorization 头 -> query 参数 `token` -> Cookie `shici_token`。
后两者用于兼容会覆盖 Authorization 头的反向代理 / 发布网关。

v0.76.0（上云前置）之前 token 就是 `dev_<user_id>`：知道 user_id 就能冒充登录，
只在平台分享码/内网环境勉强可用，暴露到公网前必须改掉。现在：

- 签名：`s1.<user_id>.<HMAC-SHA256(secret, "s1.<user_id>") 前 32 位十六进制>`，
  校验用常量时间比较；user_id 被改动或签名伪造都过不了。
- 密钥：优先环境变量 `SHICI_TOKEN_SECRET`；否则 `SHICI_TOKEN_SECRET_FILE`；
  都没有则读写 `<数据库目录>/token_secret`（首次自动生成 32 字节随机串，0600，
  与 data/ 一起被 git 忽略）。删除该文件等于让所有人重新登录，改它等于吊销全部令牌。
- `dev_<user_id>` 只在 `DEV_AUTH=1` 时仍被接受（本地开发与现有测试兼容）；
  生产（上云）不设 DEV_AUTH，于是 dev_ 形式一律无效，且 `/auth/login` 关闭。
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path

from fastapi import Cookie, Depends, Header, Query

from server.db import fetch_user, get_db
from server.errors import ApiError

TOKEN_PREFIX = "s1."
_DEV_PREFIX = "dev_"
_SECRET_CACHE: dict[str, bytes] = {}


def dev_auth_enabled() -> bool:
    return os.environ.get("DEV_AUTH") == "1"


def _secret_path() -> Path:
    explicit = os.environ.get("SHICI_TOKEN_SECRET_FILE")
    if explicit:
        return Path(explicit)
    db = os.environ.get("SHICI_DB")
    base = Path(db).expanduser().resolve().parent if db else Path(__file__).resolve().parents[1] / "data"
    return base / "token_secret"


def _secret() -> bytes:
    env = os.environ.get("SHICI_TOKEN_SECRET")
    if env:
        return env.encode("utf-8")
    path = _secret_path()
    key = str(path)
    cached = _SECRET_CACHE.get(key)
    if cached is not None:
        return cached
    data = b""
    try:
        data = path.read_bytes().strip()
    except FileNotFoundError:
        data = b""
    if not data:
        path.parent.mkdir(parents=True, exist_ok=True)
        # O_EXCL：多进程同时首启时只有一个写成功，其余重读同一份，避免各自生成不同密钥。
        try:
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            data = path.read_bytes().strip()
        else:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(secrets.token_hex(32) + "\n")
            data = path.read_bytes().strip()
    _SECRET_CACHE[key] = data
    return data


def _sign(user_id: str) -> str:
    return hmac.new(_secret(), f"s1.{user_id}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def make_token(user_id: str) -> str:
    """签发登录令牌（`s1.<user_id>.<sig>`）。"""
    return f"{TOKEN_PREFIX}{user_id}.{_sign(user_id)}"


def parse_token(token: str) -> str | None:
    """校验令牌并返回 user_id；签名不符、格式异常或已关闭的 dev_ 形式返回 None。"""
    if token.startswith(TOKEN_PREFIX):
        user_id, sep, sig = token[len(TOKEN_PREFIX):].rpartition(".")
        if not sep or not user_id or not sig:
            return None
        return user_id if hmac.compare_digest(sig, _sign(user_id)) else None
    if token.startswith(_DEV_PREFIX):
        return token[len(_DEV_PREFIX):] or None if dev_auth_enabled() else None
    return None


def _extract_token(
    authorization: str | None,
    token_query: str | None,
    token_cookie: str | None,
) -> str | None:
    """从多个来源解析出本应用签发的令牌。**

    Authorization 头可能被发布网关注入成平台 token（非本应用格式），此时不报错，
    继续尝试 query / cookie；三处都没有本应用令牌则视为匿名访客。
    """
    candidates = []
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer":
            candidates.append(value.strip())
    if token_query:
        candidates.append(token_query.strip())
    if token_cookie:
        candidates.append(token_cookie.strip())
    for token in candidates:
        if token.startswith(TOKEN_PREFIX):
            return token
        # 旧 dev_ 令牌：仅 DEV_AUTH=1（开发/测试/现托管环境）接受；
        # 生产关闭 DEV_AUTH 后，dev_ 与网关注入的任意头一样按“非本应用凭证”忽略。
        if token.startswith(_DEV_PREFIX) and dev_auth_enabled():
            return token
    return None


def resolve_token(
    conn,
    authorization: str | None,
    token_query: str | None = None,
    token_cookie: str | None = None,
) -> dict | None:
    token = _extract_token(authorization, token_query, token_cookie)
    if token is None:
        return None
    user_id = parse_token(token)
    if user_id is None:
        # 形状是本应用令牌但签名不对/被篡改：明确 401，不静默降级。
        raise ApiError("UNAUTHORIZED", 401, "token 无效")
    user = fetch_user(conn, user_id)
    if user is None:
        raise ApiError("UNAUTHORIZED", 401, "token 无效")
    return user


def optional_user(
    authorization: str | None = Header(default=None),
    token_query: str | None = Query(default=None, alias="token"),
    token_cookie: str | None = Cookie(default=None, alias="shici_token"),
    conn=Depends(get_db),
) -> dict | None:
    """没有凭证视为匿名访客；有凭证但无效则 401。"""
    return resolve_token(conn, authorization, token_query, token_cookie)


def require_user(user: dict | None = Depends(optional_user)) -> dict:
    if user is None:
        raise ApiError("UNAUTHORIZED", 401, "请先登录")
    return user
