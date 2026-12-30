"""v0.3.0 验收测试：health / 检索 / 建树 / 可见祖先链 / 私密树。"""

from __future__ import annotations

from pathlib import Path

from tests.helpers import create_tree, login

VERSION = (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()


def node_map(tree_payload):
    return {node["id"]: node for node in tree_payload["nodes"]}


def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert "no-store" in response.headers.get("cache-control", "")  # 版本状态禁缓存
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == VERSION
    assert body["db"] == {"poems": 41, "verses": 82}
    assert body["settled_date"] is None


def test_search_hits_jingyesi(client):
    response = client.get("/api/v1/verses/search", params={"q": "床前明月光"})
    assert response.status_code == 200
    body = response.json()
    assert body["next_cursor"] is None
    assert body["items"], "应命中静夜思"
    first = body["items"][0]
    assert first["verse_id"] == "v_test_1"
    assert first["poem_id"] == "p_test_jingyesi"
    assert first["author"] == "李白"
    assert first["title"] == "静夜思"
    assert first["content_simple"]
    assert first["match"] in {"exact", "prefix", "contains"}

    with_poem = client.get(
        "/api/v1/verses/search", params={"q": "床前明月光", "include": "poem"}
    ).json()["items"][0]
    assert with_poem["poem"]["poem_id"] == "p_test_jingyesi"
    assert with_poem["poem"]["paragraphs"] == [
        "床前明月光，疑是地上霜。",
        "举头望明月，低头思故乡。",
    ]


def test_search_post_accepts_json(client):
    response = client.post(
        "/api/v1/verses/search",
        json={"q": "床前明月光", "limit": 3, "include": "poem"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["items"]
    assert body["items"][0]["verse_id"] == "v_test_1"
    assert body["items"][0]["poem"]["poem_id"] == "p_test_jingyesi"


def test_search_requires_q(client):
    response = client.get("/api/v1/verses/search")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_search_index_and_alias(db_file):
    """v0.19.0：扩容后名句异文别名生效，前缀查询仍能命中索引对应的结果。"""
    from scripts.poetry_search import VERSE_ALIASES, VerseIndex

    index = VerseIndex(db_file)
    try:
        # 异文别名：通行写法映射到刻本写法（整句改写，不误伤普通词）
        assert VERSE_ALIASES["举头望明月"] == "举头望山月"
        assert index._prepare("举头望明月") == "举头望山月"
        assert index._prepare("明月") == "明月"
        # 前缀查询仍命中（大小写敏感 pragma 不影响中文前缀匹配）
        hits = index.search("床前明月", limit=3)
        assert hits and hits[0]["verse_id"] == "v_test_1"
        assert hits[0]["match"] in ("exact", "prefix", "contains")
    finally:
        index.close()


def test_login_requires_dev_auth(client, monkeypatch):
    monkeypatch.setenv("DEV_AUTH", "0")
    response = client.post("/api/v1/auth/login", json={"nickname": "阿岚"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_create_tree_requires_auth(client):
    response = client.post("/api/v1/trees", json={"root_verse_id": "v_test_1"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_create_tree_rejects_unknown_verse(client):
    _, headers = login(client, "阿岚")
    response = client.post(
        "/api/v1/trees", json={"root_verse_id": "v_missing"}, headers=headers
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"]["root_verse_id"] == "v_missing"


def test_create_tree_returns_tree_with_empty_nodes(client):
    user, headers = login(client, "阿岚")
    tree = create_tree(client, headers)
    assert tree["id"].startswith("tre_")
    assert tree["owner"] == user
    assert tree["visibility"] == "public"
    assert tree["root"]["author"] == "李白"
    assert tree["root"]["title"] == "静夜思"
    assert tree["root"]["content"] == "床前明月光，疑是地上霜。"
    assert len(tree["root"]["paragraphs"]) == 2
    assert tree["nodes"] == []
    assert tree["stats"]["in_rank"] is False
    assert tree["stats"]["public_nodes"] == 0
    assert tree["permissions"] == {"can_set_visibility": True, "can_reply": True}


def test_tree_depth_and_hidden_lifting(client, insert_node, set_node_status):
    owner, headers = login(client, "阿岚")
    tree = create_tree(client, headers)
    tree_id = tree["id"]

    insert_node("nod_1", tree_id, owner["id"], None,
                "2026-12-13T00:00:00.000001Z", content="第一层")
    insert_node("nod_2", tree_id, owner["id"], "nod_1",
                "2026-12-13T00:00:00.000002Z", content="第二层")
    insert_node("nod_3", tree_id, owner["id"], "nod_2",
                "2026-12-13T00:00:00.000003Z", content="第三层")

    public = client.get(f"/api/v1/trees/{tree_id}").json()
    nodes = node_map(public)
    assert list(nodes) == ["nod_1", "nod_2", "nod_3"]
    assert [node["depth"] for node in public["nodes"]] == [1, 2, 3]
    assert [node["parent_id"] for node in public["nodes"]] == [None, "nod_1", "nod_2"]
    assert not any(node["via_hidden"] for node in public["nodes"])
    assert public["stats"]["public_nodes"] == 3
    assert public["stats"]["participants"] == 1
    assert public["stats"]["in_rank"] is True

    set_node_status("nod_2", "hidden_by_owner")

    public = client.get(f"/api/v1/trees/{tree_id}").json()
    nodes = node_map(public)
    assert set(nodes) == {"nod_1", "nod_3"}
    assert nodes["nod_1"]["depth"] == 1
    assert nodes["nod_3"]["depth"] == 2
    assert nodes["nod_3"]["parent_id"] == "nod_1"
    assert nodes["nod_3"]["via_hidden"] is True
    assert public["stats"]["public_nodes"] == 2

    owner_view = client.get(
        f"/api/v1/trees/{tree_id}", params={"view": "owner"}, headers=headers
    ).json()
    nodes = node_map(owner_view)
    assert list(nodes) == ["nod_1", "nod_2", "nod_3"]
    assert nodes["nod_1"]["depth"] == 1
    assert nodes["nod_2"]["depth"] == 2
    assert nodes["nod_2"]["folded"] is True
    assert nodes["nod_2"]["status"] == "hidden_by_owner"
    assert nodes["nod_2"]["has_lifted_descendants"] is True
    assert nodes["nod_3"]["depth"] == 2
    assert nodes["nod_3"]["via_hidden"] is True

    _, other_headers = login(client, "路人")
    forbidden = client.get(
        f"/api/v1/trees/{tree_id}", params={"view": "owner"}, headers=other_headers
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"

    anonymous = client.get(f"/api/v1/trees/{tree_id}", params={"view": "owner"})
    assert anonymous.status_code == 403


def test_private_tree_hides_only_owner_nodes(client, insert_node):
    owner, owner_headers = login(client, "阿岚")
    replier, replier_headers = login(client, "小舟")
    tree = create_tree(client, owner_headers, visibility="private")
    tree_id = tree["id"]

    insert_node("nod_owner", tree_id, owner["id"], None,
                "2026-12-13T00:00:00.000001Z", content="树主的私密笔记")
    insert_node("nod_replier", tree_id, replier["id"], "nod_owner",
                "2026-12-13T00:00:00.000002Z", content="他人的公开回复")

    public = client.get(f"/api/v1/trees/{tree_id}").json()
    nodes = node_map(public)
    assert set(nodes) == {"nod_replier"}
    assert nodes["nod_replier"]["depth"] == 1
    assert nodes["nod_replier"]["parent_id"] is None
    assert nodes["nod_replier"]["via_hidden"] is True
    assert public["permissions"]["can_reply"] is False
    assert public["permissions"]["can_set_visibility"] is False
    assert public["stats"]["public_nodes"] == 1
    assert public["stats"]["participants"] == 1
    assert public["stats"]["in_rank"] is True

    as_replier = client.get(
        f"/api/v1/trees/{tree_id}", headers=replier_headers
    ).json()
    assert set(node_map(as_replier)) == {"nod_replier"}
    assert node_map(as_replier)["nod_replier"]["status"] == "visible"
    assert as_replier["permissions"]["can_reply"] is False

    owner_view = client.get(
        f"/api/v1/trees/{tree_id}", params={"view": "owner"}, headers=owner_headers
    ).json()
    nodes = node_map(owner_view)
    assert set(nodes) == {"nod_owner", "nod_replier"}
    assert nodes["nod_owner"]["depth"] == 1
    assert nodes["nod_replier"]["depth"] == 2
    assert owner_view["permissions"]["can_set_visibility"] is True
    assert owner_view["permissions"]["can_reply"] is True


def test_tree_not_found(client):
    response = client.get("/api/v1/trees/tre_missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
