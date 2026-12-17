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
    """没有合法 token 来源时，非 dev_ 头仍应 401。"""
    response = client.get(
        "/api/v1/me/trees",
        headers={"Authorization": "Bearer sit_platform_token"},
    )
    assert response.status_code == 401
