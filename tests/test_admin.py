"""管理后台与意见反馈（v0.104.19）：反馈提交、管理口令登录、概览与用户/反馈列表。"""

from __future__ import annotations

import sqlite3

import pytest

from server.ids import now_iso
from tests.helpers import create_tree

ADMIN_PW = "test-admin-pw-123456"


@pytest.fixture(autouse=True)
def _reset_admin_limits():
    """口令/反馈限速是进程内计数，用例之间清空避免互相影响。"""
    from server import admin as admin_mod

    admin_mod._fails.clear()
    admin_mod._fb_hits.clear()
    yield
    admin_mod._fails.clear()
    admin_mod._fb_hits.clear()


@pytest.fixture()
def admin_on(monkeypatch):
    monkeypatch.setenv("SHICI_ADMIN_PASSWORD", ADMIN_PW)
    return ADMIN_PW


def _register(client, phone: str, nickname: str):
    resp = client.post(
        "/api/v1/auth/register",
        json={"phone": phone, "password": "secret123", "nickname": nickname},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return data["user"], {"Authorization": f"Bearer {data['token']}"}


def _admin_headers(client, password: str = ADMIN_PW):
    resp = client.post("/api/v1/admin/login", json={"password": password})
    assert resp.status_code == 200, resp.text
    return {"X-Admin-Token": resp.json()["token"]}


def test_admin_login_gate_and_token(client, admin_on):
    """管理口令正确才发令牌；所有管理接口必须带有效令牌，普通用户 token 无效。"""
    # 错口令 401
    bad = client.post("/api/v1/admin/login", json={"password": "wrong-password"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "UNAUTHORIZED"

    headers = _admin_headers(client)
    auth = headers["X-Admin-Token"]
    assert auth.startswith("a1.")

    # 无令牌 / 伪造令牌都拒绝
    assert client.get("/api/v1/admin/overview").status_code == 401
    assert client.get("/api/v1/admin/overview", headers={"X-Admin-Token": "a1.9999999999.deadbeef"}).status_code == 401

    # 普通用户的 Bearer token 不能当管理令牌
    _, user_headers = _register(client, "13800000101", "普通用户")
    assert client.get("/api/v1/admin/overview", headers=user_headers).status_code == 401

    ok = client.get("/api/v1/admin/overview", headers=headers)
    assert ok.status_code == 200
    data = ok.json()
    assert data["users"]["total"] == 1
    assert data["users"]["today"] == 1
    assert data["active"]["today"] >= 1
    assert set(data) >= {"today", "server_time", "users", "active", "content", "feedback"}


def test_admin_disabled_without_password(client, monkeypatch):
    """未配置管理口令时后台一律不可用，防止忘了设密码就裸奔。"""
    monkeypatch.delenv("SHICI_ADMIN_PASSWORD", raising=False)
    resp = client.post("/api/v1/admin/login", json={"password": "anything"})
    assert resp.status_code == 403
    assert "未开启" in resp.json()["error"]["message"]
    assert client.get("/api/v1/admin/overview", headers={"X-Admin-Token": "a1.1.2"}).status_code == 403


def test_admin_login_rate_limited(client, admin_on):
    for _ in range(5):
        assert client.post("/api/v1/admin/login", json={"password": "nope"}).status_code == 401
    blocked = client.post("/api/v1/admin/login", json={"password": ADMIN_PW})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"


def test_feedback_anonymous_and_logged_in(client, admin_on):
    _, headers = _register(client, "13800000102", "写反馈的人")

    anon = client.post(
        "/api/v1/feedback",
        json={"content": "搜索框有点小，能不能大一点", "contact": "微信 abc", "page": "#/"},
    )
    assert anon.status_code == 200, anon.text
    assert anon.json()["ok"] is True

    logged = client.post(
        "/api/v1/feedback",
        json={"content": "希望加个夜间模式定时切换", "page": "#/me"},
        headers=headers,
    )
    assert logged.status_code == 200, logged.text

    # 空内容 / 超长内容拒绝
    assert client.post("/api/v1/feedback", json={"content": "   "}).status_code == 400
    assert client.post("/api/v1/feedback", json={"content": "字" * 1001}).status_code == 400

    admin = _admin_headers(client)
    listing = client.get("/api/v1/admin/feedback", headers=admin)
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 2
    assert body["unread"] == 2
    by_content = {item["content"]: item for item in body["items"]}

    anon_item = by_content["搜索框有点小，能不能大一点"]
    assert anon_item["nickname"] == "" and anon_item["user_id"] == ""
    assert anon_item["contact"] == "微信 abc"
    assert anon_item["status"] == "new"

    user_item = by_content["希望加个夜间模式定时切换"]
    assert user_item["nickname"] == "写反馈的人"
    assert user_item["phone"] == "13800000102"
    assert user_item["page"] == "#/me"

    # 概览里的未读数随反馈变化
    overview = client.get("/api/v1/admin/overview", headers=admin).json()
    assert overview["feedback"] == {"total": 2, "new": 2}

    # 标记已读
    read = client.post(
        f"/api/v1/admin/feedback/{user_item['id']}/status",
        json={"read": True},
        headers=admin,
    )
    assert read.status_code == 200 and read.json()["status"] == "read"
    after = client.get("/api/v1/admin/feedback", headers=admin).json()
    assert after["unread"] == 1
    assert client.post("/api/v1/admin/feedback/fb_missing/status", json={"read": True}, headers=admin).status_code == 404


def test_feedback_rate_limit(client, admin_on):
    for i in range(6):
        resp = client.post("/api/v1/feedback", json={"content": f"第 {i} 条反馈"})
        assert resp.status_code == 200, resp.text
    blocked = client.post("/api/v1/feedback", json={"content": "刷屏"})
    assert blocked.status_code == 429


def test_overview_and_users_usage_counts(client, admin_on, db_file):
    """用户列表给出每人发帖/回复/划线/订阅计数，概览给出总量与今日新增。"""
    u1, h1 = _register(client, "13800000103", "爱写的人")
    u2, _ = _register(client, "13800000104", "沉默的人")
    tree = create_tree(client, h1)

    conn = sqlite3.connect(db_file)
    ts = now_iso()
    conn.execute(
        "INSERT INTO node (id, tree_id, author_id, anchor_verse_id, type, content, status, created_at) "
        "VALUES (?, ?, ?, ?, 'note', ?, 'visible', ?)",
        ("nod_admin_1", tree["id"], u1["id"], "v_test_1", "回复一下", ts),
    )
    conn.execute(
        "INSERT INTO profile_note (id, profile_id, block_key, start, end, quote, author_id, content, created_at) "
        "VALUES (?, 'sushi', 'b1', 0, 2, '苏轼', ?, '划线共评', ?)",
        ("pnote_admin_1", u1["id"], ts),
    )
    conn.execute(
        "INSERT INTO subscription (user_id, kind, value, created_at) VALUES (?, 'poet', '李白', ?)",
        (u1["id"], ts),
    )
    conn.commit()
    conn.close()

    admin = _admin_headers(client)
    overview = client.get("/api/v1/admin/overview", headers=admin).json()
    assert overview["users"]["total"] == 2
    assert overview["users"]["today"] == 2
    assert overview["active"]["today"] == 2
    assert overview["content"]["posts"] == 1
    assert overview["content"]["posts_today"] == 1
    assert overview["content"]["replies"] == 1
    assert overview["content"]["replies_today"] == 1
    assert overview["content"]["notes"] == 1

    users = client.get("/api/v1/admin/users", headers=admin).json()
    assert users["total"] == 2
    rows = {row["nickname"]: row for row in users["items"]}
    assert rows["爱写的人"]["phone"] == "13800000103"
    assert rows["爱写的人"]["posts"] == 1
    assert rows["爱写的人"]["replies"] == 1
    assert rows["爱写的人"]["notes"] == 1
    assert rows["爱写的人"]["subs"] == 1
    assert rows["沉默的人"]["posts"] == 0 and rows["沉默的人"]["replies"] == 0
    assert rows["爱写的人"]["last_seen_at"]

    # 搜索：昵称与手机号都能命中
    by_name = client.get("/api/v1/admin/users?q=爱写", headers=admin).json()
    assert [r["nickname"] for r in by_name["items"]] == ["爱写的人"]
    by_phone = client.get("/api/v1/admin/users?q=104", headers=admin).json()
    assert [r["nickname"] for r in by_phone["items"]] == ["沉默的人"]

    # 分页：limit=1 每次只回一条，total 保持 2
    page = client.get("/api/v1/admin/users?limit=1&offset=1", headers=admin).json()
    assert len(page["items"]) == 1 and page["total"] == 2 and page["offset"] == 1


def test_me_ping_records_daily_activity(client, admin_on):
    _, headers = _register(client, "13800000105", "天天来")
    resp = client.post("/api/v1/me/ping", headers=headers)
    assert resp.status_code == 200 and resp.json()["ok"] is True
    # 匿名不可上报
    assert client.post("/api/v1/me/ping").status_code == 401

    admin = _admin_headers(client)
    overview = client.get("/api/v1/admin/overview", headers=admin).json()
    assert overview["active"]["today"] == 1
    assert overview["active"]["week"] == 1


def test_admin_frontend_contract(client):
    """前端契约：「我的」有反馈与后台入口，/admin 页面与接口齐备。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    assert "function feedbackRow(" in app and 'id="feedback-entry"' in app
    assert "function adminEntryRow(" in app and 'href="#/admin"' in app
    assert "function openFeedbackSheet(" in app and "api('/feedback'" in app
    assert "function renderAdmin(" in app and "function drawAdminLogin(" in app
    assert "function drawAdminStats(" in app and "function renderUsersList(" in app
    assert "function renderFeedbackList(" in app and "function adminLoadMore(" in app
    assert "function pingActivity(" in app and "api('/me/ping'" in app
    assert "headers: extraHeaders" in app and "{ 'X-Admin-Token': adminToken() }" in app
    assert "sessionStorage.setItem(ADMIN_TOKEN_KEY" in app
    assert "adminApi('/admin/login'" not in app and "api('/admin/login'" in app
    assert "else if (path === '/admin')" in app
    # 反馈与后台入口统一收进「我的 → 设置」二级页
    assert app.count("${feedbackRow()}") == 1 and app.count("${adminEntryRow()}") == 1
    assert "function renderMeSettings(" in app

    for sel in (".admin-stats{", ".ad-stat{", ".ad-list{", ".ad-user,", ".ad-fb-content{", ".fb-input{", ".admin-login{"):
        assert sel in styles, sel


def test_admin_docs_and_db_migration(tmp_path):
    """新表与列迁移幂等：旧库补 last_seen_at，建出 feedback / user_activity。"""
    from server.db import init_schema

    path = tmp_path / "legacy2.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE user (id TEXT PRIMARY KEY, nickname TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.commit()
    conn.close()

    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    init_schema(conn)
    init_schema(conn)
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(user)")}
    tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert "last_seen_at" in cols
    assert {"feedback", "user_activity"} <= tables
