"""测试用 API 快捷函数。"""

from __future__ import annotations


def login(client, nickname: str):
    response = client.post("/api/v1/auth/login", json={"nickname": nickname})
    assert response.status_code == 200, response.text
    payload = response.json()
    return payload["user"], {"Authorization": f"Bearer {payload['token']}"}


# v0.87.0：一首诗只对应一棵公开树。未显式指定诗句时按诗池顺序分配，
# 让同一测试里多次 create_tree 各得独立树，同时保持首棵仍是《静夜思》。
_VERSE_POOL = ["v_test_1"] + [f"v_extra_{i}_1" for i in range(1, 41)]
_VERSE_SEQ = 0


def reset_verse_pool():
    global _VERSE_SEQ
    _VERSE_SEQ = 0


def create_tree(client, headers, visibility: str = "public", verse: str | None = None):
    global _VERSE_SEQ
    if verse is None:
        verse = _VERSE_POOL[_VERSE_SEQ % len(_VERSE_POOL)]
        _VERSE_SEQ += 1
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
