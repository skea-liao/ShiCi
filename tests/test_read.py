"""v0.5.0 只读补齐测试：单句 / 单首 / 推荐 / 手账分页。"""

from __future__ import annotations

import sqlite3
import time

from tests.helpers import create_tree, login, post_node


def test_get_verse_detail(client):
    response = client.get("/api/v1/verses/v_test_1")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verse_id"] == "v_test_1"
    assert body["poem_id"] == "p_test_jingyesi"
    assert body["dynasty"] == "唐"
    assert body["author"] == "李白"
    assert body["title"] == "静夜思"
    assert body["line_no"] == 0
    assert body["content"] == "床前明月光，疑是地上霜。"
    assert body["content_simple"]
    assert body["fame"] == 0.93
    assert body["poem"] == {
        "poem_id": "p_test_jingyesi",
        "paragraphs": ["床前明月光，疑是地上霜。", "举头望明月，低头思故乡。"],
        "stanzas": None,  # 非组诗不切分；字段为读取层新增
    }
    assert "match" not in body


def test_get_verse_not_found(client):
    response = client.get("/api/v1/verses/v_missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_get_poem_detail(client):
    response = client.get("/api/v1/poems/p_test_jingyesi")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["poem_id"] == "p_test_jingyesi"
    assert body["dynasty"] == "唐"
    assert body["kind"] == "shi"
    assert body["author"] == "李白"
    assert body["title"] == "静夜思"
    assert len(body["paragraphs"]) == 2
    assert [verse["line_no"] for verse in body["verses"]] == [0, 1]
    assert body["verses"][0] == {
        "verse_id": "v_test_1",
        "line_no": 0,
        "content": "床前明月光，疑是地上霜。",
    }


def test_get_poem_not_found(client):
    response = client.get("/api/v1/poems/p_missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_verse_and_poem_title_cleaned_on_read(client, db_file):
    """读取出口应剥去 title 中混入的小序/校记，不改库里原始数据。"""
    dirty = "桂枝香 寄扬州马观复。时新旧侯交恶，甚思去年中秋泛月，感恨难言"
    conn = sqlite3.connect(db_file)
    conn.execute("UPDATE verse SET title = ? WHERE poem_id = ?", (dirty, "p_test_jingyesi"))
    conn.execute("UPDATE poem SET title = ? WHERE id = ?", (dirty, "p_test_jingyesi"))
    conn.commit()
    # 库里仍是原始脏数据
    assert conn.execute(
        "SELECT title FROM poem WHERE id = ?", ("p_test_jingyesi",)
    ).fetchone()[0] == dirty
    conn.close()

    expected = "桂枝香 寄扬州马观复"
    verse = client.get("/api/v1/verses/v_test_1").json()
    assert verse["title"] == expected
    assert "prologue" in verse
    poem = client.get("/api/v1/poems/p_test_jingyesi").json()
    assert poem["title"] == expected
    assert "prologue" in poem


def test_suggestions_by_keyword(client):
    response = client.post(
        "/api/v1/trees/suggestions", json={"text": "明月", "limit": 1}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["terms"] == ["明月"]
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert set(item) == {"verse_id", "author", "title", "content", "match", "fame"}
    assert item["verse_id"] == "v_test_1"
    assert item["match"] == "contains"
    assert item["author"] == "李白"
    assert item["fame"] == 0.93


def test_suggestions_fallback_when_no_hit(client):
    response = client.post(
        "/api/v1/trees/suggestions", json={"text": "春眠不觉晓"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["terms"] == []
    assert body["items"], "兜底应返回热门句"
    assert all(item["match"] == "fallback" for item in body["items"])
    assert len(body["items"]) <= 3


def test_suggestions_validation(client):
    missing = client.post("/api/v1/trees/suggestions", json={})
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "VALIDATION_ERROR"

    blank = client.post("/api/v1/trees/suggestions", json={"text": "   "})
    assert blank.status_code == 400
    assert blank.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_limit = client.post(
        "/api/v1/trees/suggestions", json={"text": "明月", "limit": 0}
    )
    assert bad_limit.status_code == 400
    assert bad_limit.json()["error"]["code"] == "VALIDATION_ERROR"


def test_me_trees_requires_auth(client):
    response = client.get("/api/v1/me/trees")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_me_trees_sort_and_visibility_filter(client):
    user, headers = login(client, "阿岚")
    first = create_tree(client, headers)
    time.sleep(0.01)
    second = create_tree(client, headers, visibility="private")
    time.sleep(0.01)
    post_node(client, headers, first["id"], type="note", content="最近活跃")

    _, other_headers = login(client, "小舟")
    create_tree(client, other_headers)

    active = client.get("/api/v1/me/trees", headers=headers).json()
    assert [tree["id"] for tree in active["items"]] == [first["id"], second["id"]]
    assert active["next_cursor"] is None
    assert active["items"][0]["owner"]["id"] == user["id"]
    assert active["items"][0]["stats"]["in_rank"] is True

    created = client.get(
        "/api/v1/me/trees", params={"sort": "created"}, headers=headers
    ).json()
    assert [tree["id"] for tree in created["items"]] == [second["id"], first["id"]]

    public_only = client.get(
        "/api/v1/me/trees", params={"visibility": "public"}, headers=headers
    ).json()
    assert [tree["id"] for tree in public_only["items"]] == [first["id"]]

    private_only = client.get(
        "/api/v1/me/trees", params={"visibility": "private"}, headers=headers
    ).json()
    assert [tree["id"] for tree in private_only["items"]] == [second["id"]]


def test_me_trees_cursor_pagination(client):
    _, headers = login(client, "阿岚")
    tree_ids = {create_tree(client, headers)["id"] for _ in range(5)}

    seen: list[str] = []
    cursor = None
    while True:
        params = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        response = client.get("/api/v1/me/trees", params=params, headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        seen.extend(tree["id"] for tree in body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert len(seen) == 5
    assert set(seen) == tree_ids


def test_me_trees_invalid_cursor(client):
    _, headers = login(client, "阿岚")
    response = client.get(
        "/api/v1/me/trees", params={"cursor": "!!!"}, headers=headers
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_sort = client.get(
        "/api/v1/me/trees", params={"sort": "hot"}, headers=headers
    )
    assert bad_sort.status_code == 400
    assert bad_sort.json()["error"]["code"] == "VALIDATION_ERROR"


def test_me_trees_include_owner_note(client):
    """v0.92.0：/me/trees 附带本人在该树下写的评论正文，供隐私页展示。"""
    from tests.helpers import create_tree, login, post_node

    _, headers = login(client, "阿岚")
    tree = create_tree(client, headers)
    post_node(client, headers, tree["id"], type="note", content="月落乌啼，是我喜欢的一句。")
    mine = client.get("/api/v1/me/trees", headers=headers).json()
    assert mine["items"][0]["note"] == "月落乌啼，是我喜欢的一句。"
    # 切换为仅自己可见后列表同步
    patched = client.patch(
        f"/api/v1/trees/{tree['id']}",
        json={"visibility": "private"},
        headers=headers,
    )
    assert patched.status_code == 200 and patched.json()["visibility"] == "private"
    mine = client.get("/api/v1/me/trees", headers=headers).json()
    assert mine["items"][0]["visibility"] == "private"
