"""手机号+密码账号体系：注册、登录、绑定与数据延续。"""

from __future__ import annotations

import sqlite3

from server.db import init_schema
from tests.helpers import create_tree, login


def test_init_schema_migrates_legacy_user_table(tmp_path):
    """旧库 user 表缺账号列时，init_schema 应补列且幂等。"""
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE user (id TEXT PRIMARY KEY, nickname TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    conn.commit()
    conn.close()

    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    init_schema(conn)  # 不应抛错
    init_schema(conn)  # 幂等
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(user)")}
    conn.close()
    assert {"phone", "password_hash", "password_salt"} <= cols


def test_register_and_password_login_same_identity(client):
    reg = client.post(
        "/api/v1/auth/register",
        json={"phone": "13800000001", "password": "secret123", "nickname": "阿诗"},
    )
    assert reg.status_code == 200, reg.text
    token = reg.json()["token"]
    user = reg.json()["user"]
    assert user["phone"] == "13800000001"
    assert user["nickname"] == "阿诗"

    # 同一手机号再次密码登录，必须拿到同一 user_id（数据延续的前提）
    again = client.post(
        "/api/v1/auth/login/password",
        json={"phone": "13800000001", "password": "secret123"},
    )
    assert again.status_code == 200, again.text
    assert again.json()["user"]["id"] == user["id"]


def test_password_login_wrong_password(client):
    client.post(
        "/api/v1/auth/register",
        json={"phone": "13800000002", "password": "secret123", "nickname": "阿词"},
    )
    bad = client.post(
        "/api/v1/auth/login/password",
        json={"phone": "13800000002", "password": "wrongpass"},
    )
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "UNAUTHORIZED"


def test_duplicate_phone_conflict(client):
    payload = {"phone": "13800000003", "password": "secret123", "nickname": "甲"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 200
    dup = client.post("/api/v1/auth/register", json={**payload, "nickname": "乙"})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "CONFLICT"


def test_invalid_phone_rejected(client):
    bad = client.post(
        "/api/v1/auth/register",
        json={"phone": "12345", "password": "secret123", "nickname": "甲"},
    )
    assert bad.status_code == 400


def test_bind_phone_keeps_user_and_tree(client):
    # 先用旧的昵称登录建一棵树
    user, headers = login(client, "老用户")
    tree = create_tree(client, headers)
    assert tree["owner"]["id"] == user["id"]

    # 绑定手机号，user_id 不变
    bound = client.post(
        "/api/v1/auth/bind",
        json={"phone": "13900000001", "password": "secret123"},
        headers=headers,
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["user"]["id"] == user["id"]

    # 手机号登录仍是同一身份，且能看到之前建的树
    relogin = client.post(
        "/api/v1/auth/login/password",
        json={"phone": "13900000001", "password": "secret123"},
    )
    assert relogin.json()["user"]["id"] == user["id"]
    new_headers = {"Authorization": f"Bearer {relogin.json()['token']}"}
    mine = client.get("/api/v1/me/trees", headers=new_headers)
    assert tree["id"] in [item["id"] for item in mine.json()["items"]]


def test_me_account_reflects_bind_state(client):
    user, headers = login(client, "待绑定")
    before = client.get("/api/v1/me/account", headers=headers).json()
    assert before["bound"] is False
    assert before["phone"] is None

    client.post(
        "/api/v1/auth/bind",
        json={"phone": "13700000001", "password": "secret123"},
        headers=headers,
    )
    after = client.get("/api/v1/me/account", headers=headers).json()
    assert after["bound"] is True
    assert after["phone"] == "13700000001"


def test_changelog_endpoint(client):
    resp = client.get("/api/v1/changelog")
    assert resp.status_code == 200
    assert "no-store" in resp.headers.get("cache-control", "")  # 版本记录禁缓存
    data = resp.json()
    assert data["latest_version"]
    assert isinstance(data["releases"], list)
    assert data["releases"][0]["version"] == data["latest_version"]
