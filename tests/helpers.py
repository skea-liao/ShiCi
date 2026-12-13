"""测试用 API 快捷函数。"""

from __future__ import annotations


def login(client, nickname: str):
    response = client.post("/api/v1/auth/login", json={"nickname": nickname})
    assert response.status_code == 200, response.text
    payload = response.json()
    return payload["user"], {"Authorization": f"Bearer {payload['token']}"}


def create_tree(client, headers, visibility: str = "public", verse: str = "v_test_1"):
    response = client.post(
        "/api/v1/trees",
        json={"root_verse_id": verse, "visibility": visibility},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def post_node(client, headers, tree_id: str, **payload):
    return client.post(
        f"/api/v1/trees/{tree_id}/nodes", json=payload, headers=headers
    )


def get_tree(client, tree_id: str, headers=None, view: str | None = None):
    params = {"view": view} if view else None
    return client.get(f"/api/v1/trees/{tree_id}", params=params, headers=headers)
