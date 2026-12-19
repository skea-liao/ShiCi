"""鉴权兼容发布网关：网关会覆盖 Authorization 头，需支持 query / cookie token。"""

from __future__ import annotations

from tests.helpers import login


def test_query_token_works_when_header_is_overridden(client):
    """模拟反向代理用平台 token 覆盖客户端 Authorization 头。"""
    user, headers = login(client, "网关心")
    token = headers["Authorization"].split(" ", 1)[1]

    # 头被网关替换为非 dev_ token，但 query 带正确 token
    response = client.post(
        "/api/v1/trees",
        json={"root_verse_id": "v_test_1", "visibility": "public"},
        headers={"Authorization": "Bearer sit_platform_token"},
        params={"token": token},
    )
    assert response.status_code == 201, response.text
    assert response.json()["owner"]["id"] == user["id"]


def test_cookie_token_works(client):
    """Cookie 中的 token 也能鉴权。"""
    user, headers = login(client, "Cookie心")
    token = headers["Authorization"].split(" ", 1)[1]

    response = client.post(
        "/api/v1/trees",
        json={"root_verse_id": "v_test_1", "visibility": "public"},
        cookies={"shici_token": token},
    )
    assert response.status_code == 201, response.text
    assert response.json()["owner"]["id"] == user["id"]


def test_bad_header_without_fallback_still_rejected(client):
    """没有合法 token 来源时，非 dev_ 头在需登录端点仍应 401。"""
    response = client.get(
        "/api/v1/me/trees",
        headers={"Authorization": "Bearer sit_platform_token"},
    )
    assert response.status_code == 401


def test_bad_header_degrades_to_anonymous_on_open_endpoints(client):
    """网关注入的非 dev_ 头不应让匿名端点 401：降级为访客即可。"""
    # discover 是匿名可用的首页流
    r = client.get("/api/v1/discover", headers={"Authorization": "Bearer sit_platform_token"})
    assert r.status_code == 200, r.text
    assert r.json()["items"]
    # 公开树读取同理
    r2 = client.get("/api/v1/trees/t_missing", headers={"Authorization": "Bearer sit_platform_token"})
    assert r2.status_code == 404  # 降级为匿名后按“树不存在”处理，而非 401
