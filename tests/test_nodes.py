"""v0.4.0 写路径测试：接力 / 删除 / 折叠 / 可见性切换。"""

from __future__ import annotations

from tests.helpers import create_tree, get_tree, login, post_node


def node_map(payload):
    return {node["id"]: node for node in payload["nodes"]}


def test_create_node_defaults_to_tree_root(client):
    user, headers = login(client, "阿岚")
    tree = create_tree(client, headers)

    response = post_node(client, headers, tree["id"], type="note", content="我也在看月亮")
    assert response.status_code == 201, response.text
    body = response.json()
    node = body["node"]
    assert node["id"].startswith("nod_")
    assert node["parent_id"] is None
    assert node["depth"] == 1
    assert node["type"] == "note"
    assert node["content"] == "我也在看月亮"
    assert node["anchor"]["verse_id"] == "v_test_1"
    assert node["via_hidden"] is False
    assert node["author"] == user
    assert body["tree"]["stats"]["public_nodes"] == 1
    assert body["tree"]["stats"]["in_rank"] is True


def test_note_requires_content(client):
    _, headers = login(client, "阿岚")
    tree = create_tree(client, headers)
    response = post_node(client, headers, tree["id"], type="note", content="   ")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_parent_must_belong_to_tree(client):
    _, headers = login(client, "阿岚")
    tree_a = create_tree(client, headers)
    tree_b = create_tree(client, headers)
    node = post_node(
        client, headers, tree_a["id"], type="note", content="第一层"
    ).json()["node"]

    response = post_node(
        client,
        headers,
        tree_b["id"],
        type="note",
        content="错误挂载",
        parent_id=node["id"],
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_anchor_inheritance_and_override(client):
    _, headers = login(client, "阿岚")
    tree = create_tree(client, headers)

    parent = post_node(
        client,
        headers,
        tree["id"],
        type="reference",
        content="",
        anchor_verse_id="v_test_2",
    ).json()["node"]
    assert parent["anchor"]["verse_id"] == "v_test_2"

    inherited = post_node(
        client,
        headers,
        tree["id"],
        type="note",
        content="继承锚点",
        parent_id=parent["id"],
    ).json()["node"]
    assert inherited["anchor"]["verse_id"] == "v_test_2"

    overridden = post_node(
        client,
        headers,
        tree["id"],
        type="note",
        content="换一首",
        parent_id=parent["id"],
        anchor_verse_id="v_test_1",
    ).json()["node"]
    assert overridden["anchor"]["verse_id"] == "v_test_1"

    missing = post_node(
        client,
        headers,
        tree["id"],
        type="note",
        content="锚点不存在",
        anchor_verse_id="v_missing",
    )
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "VALIDATION_ERROR"


def test_reference_allows_empty_content(client):
    _, headers = login(client, "阿岚")
    tree = create_tree(client, headers)
    response = post_node(client, headers, tree["id"], type="reference", content="")
    assert response.status_code == 201
    node = response.json()["node"]
    assert node["type"] == "reference"
    assert node["anchor"]["verse_id"] == "v_test_1"


def test_client_token_is_idempotent(client):
    _, headers = login(client, "阿岚")
    tree = create_tree(client, headers)

    first = post_node(
        client,
        headers,
        tree["id"],
        type="note",
        content="只应创建一次",
        client_token="c_8f1a",
    )
    assert first.status_code == 201

    second = post_node(
        client,
        headers,
        tree["id"],
        type="note",
        content="重复提交",
        client_token="c_8f1a",
    )
    assert second.status_code == 200
    assert second.json()["node"]["id"] == first.json()["node"]["id"]
    assert second.json()["tree"]["stats"]["public_nodes"] == 1


def test_private_tree_rejects_external_reply(client):
    _, owner_headers = login(client, "阿岚")
    _, other_headers = login(client, "小舟")
    tree = create_tree(client, owner_headers, visibility="private")

    response = post_node(
        client, other_headers, tree["id"], type="note", content="外部接力"
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"

    owner_reply = post_node(
        client, owner_headers, tree["id"], type="note", content="树主自己接力"
    )
    assert owner_reply.status_code == 201

    anonymous = post_node(
        client, {}, tree["id"], type="note", content="匿名接力"
    )
    assert anonymous.status_code == 401


def test_edit_own_node_content_and_verse_links(client):
    """v0.22.0：作者可编辑接力正文与文字内诗句关联，类型/锚点不变。"""
    _, headers = login(client, "阿岚")
    tree = create_tree(client, headers)

    created = post_node(
        client, headers, tree["id"], type="note", content="原始内容"
    ).json()["node"]
    node_id = created["id"]

    patch = client.patch(
        f"/api/v1/nodes/{node_id}",
        json={
            "content": "改写后天生我材必有用",
            "verse_links": [
                {
                    "start": 3,
                    "end": 10,
                    "text": "天生我材必有用",
                    "verse_id": "v_test_1",
                    "author": "李白",
                    "title": "将进酒",
                    "content": "天生我材必有用，",
                }
            ],
        },
        headers=headers,
    )
    assert patch.status_code == 200, patch.text
    body = patch.json()
    node = body["node"]
    assert node["id"] == node_id
    assert node["type"] == "note"
    assert node["content"] == "改写后天生我材必有用"
    assert node["anchor"]["verse_id"] == "v_test_1"  # 锚点不变
    assert node["verse_links"][0]["verse_id"] == "v_test_1"
    assert node["verse_links"][0]["start"] == 3
    assert node["permissions"]["can_edit"] is True
    assert body["tree"]["stats"]["public_nodes"] == 1

    # 重新读取确认已落库
    public = get_tree(client, tree["id"], headers=headers, view="owner").json()
    assert node_map(public)[node_id]["content"] == "改写后天生我材必有用"


def test_edit_rejects_non_author_and_invalid(client):
    _, owner_headers = login(client, "阿岚")
    _, other_headers = login(client, "小舟")
    tree = create_tree(client, owner_headers)
    node = post_node(
        client, owner_headers, tree["id"], type="note", content="树主的接力"
    ).json()["node"]
    node_id = node["id"]

    forbidden = client.patch(
        f"/api/v1/nodes/{node_id}", json={"content": "他人改写"}, headers=other_headers
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"

    anonymous = client.patch(
        f"/api/v1/nodes/{node_id}", json={"content": "匿名改写"}
    )
    assert anonymous.status_code == 401

    empty = client.patch(
        f"/api/v1/nodes/{node_id}", json={"content": "   "}, headers=owner_headers
    )
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "VALIDATION_ERROR"

    missing = client.patch(
        "/api/v1/nodes/nod_missing", json={"content": "改写"}, headers=owner_headers
    )
    assert missing.status_code == 404

    # 删除后不可再编辑
    assert client.delete(f"/api/v1/nodes/{node_id}", headers=owner_headers).status_code == 204
    deleted = client.patch(
        f"/api/v1/nodes/{node_id}", json={"content": "改写已删"}, headers=owner_headers
    )
    assert deleted.status_code == 409
    assert deleted.json()["error"]["code"] == "CONFLICT"


def test_edit_filters_invalid_verse_links(client):
    """编辑时 verse_links 同样走字段白名单与位置合法性校验。"""
    _, headers = login(client, "阿岚")
    tree = create_tree(client, headers)
    node = post_node(
        client, headers, tree["id"], type="note", content="abcdefghij"
    ).json()["node"]

    patch = client.patch(
        f"/api/v1/nodes/{node['id']}",
        json={
            "content": "abcdefghij",
            "verse_links": [
                {"start": 0, "end": 5, "verse_id": "v_test_1"},  # 合法
                {"start": 8, "end": 3, "verse_id": "v_test_1"},  # 位置非法
                {"start": 0, "end": 3, "verse_id": "v_missing"},  # 句不存在
            ],
        },
        headers=headers,
    )
    assert patch.status_code == 200
    links = patch.json()["node"]["verse_links"]
    assert len(links) == 1
    assert links[0]["start"] == 0 and links[0]["end"] == 5


def test_delete_own_node_lifts_children(client):
    owner, owner_headers = login(client, "阿岚")
    _, replier_headers = login(client, "小舟")
    tree = create_tree(client, owner_headers)

    first = post_node(
        client, owner_headers, tree["id"], type="note", content="第一层"
    ).json()["node"]
    second = post_node(
        client,
        replier_headers,
        tree["id"],
        type="note",
        content="第二层",
        parent_id=first["id"],
    ).json()["node"]

    forbidden = client.delete(
        f"/api/v1/nodes/{first['id']}", headers=replier_headers
    )
    assert forbidden.status_code == 403

    deleted = client.delete(f"/api/v1/nodes/{first['id']}", headers=owner_headers)
    assert deleted.status_code == 204
    assert deleted.content == b""

    public = get_tree(client, tree["id"]).json()
    nodes = node_map(public)
    assert set(nodes) == {second["id"]}
    assert nodes[second["id"]]["depth"] == 1
    assert nodes[second["id"]]["parent_id"] is None
    assert nodes[second["id"]]["via_hidden"] is True
    assert public["stats"]["public_nodes"] == 1

    again = client.delete(f"/api/v1/nodes/{first['id']}", headers=owner_headers)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "CONFLICT"


def test_hide_and_unhide_node(client):
    owner, owner_headers = login(client, "阿岚")
    _, replier_headers = login(client, "小舟")
    tree = create_tree(client, owner_headers)

    own_node = post_node(
        client, owner_headers, tree["id"], type="note", content="树主自己的笔记"
    ).json()["node"]
    hidden = post_node(
        client, replier_headers, tree["id"], type="note", content="他人的笔记"
    ).json()["node"]
    child = post_node(
        client,
        replier_headers,
        tree["id"],
        type="note",
        content="他人笔记的回复",
        parent_id=hidden["id"],
    ).json()["node"]

    hide_own = client.post(
        f"/api/v1/nodes/{own_node['id']}/hide", headers=owner_headers
    )
    assert hide_own.status_code == 400

    not_owner = client.post(
        f"/api/v1/nodes/{hidden['id']}/hide", headers=replier_headers
    )
    assert not_owner.status_code == 403

    response = client.post(
        f"/api/v1/nodes/{hidden['id']}/hide", headers=owner_headers
    )
    assert response.status_code == 200
    folded = response.json()
    assert folded["id"] == hidden["id"]
    assert folded["status"] == "hidden_by_owner"
    assert folded["folded"] is True
    assert folded["has_lifted_descendants"] is True

    public = get_tree(client, tree["id"]).json()
    nodes = node_map(public)
    assert hidden["id"] not in nodes
    assert nodes[child["id"]]["depth"] == 1
    assert nodes[child["id"]]["parent_id"] is None
    assert nodes[child["id"]]["via_hidden"] is True
    assert public["stats"]["public_nodes"] == 2

    owner_view = get_tree(client, tree["id"], headers=owner_headers, view="owner").json()
    owner_nodes = node_map(owner_view)
    assert owner_nodes[hidden["id"]]["folded"] is True
    assert owner_nodes[child["id"]]["depth"] == 1
    assert owner_nodes[child["id"]]["via_hidden"] is True

    restored = client.post(
        f"/api/v1/nodes/{hidden['id']}/unhide", headers=owner_headers
    )
    assert restored.status_code == 200
    assert restored.json()["folded"] is False
    assert restored.json()["has_lifted_descendants"] is False

    public = get_tree(client, tree["id"]).json()
    nodes = node_map(public)
    assert nodes[hidden["id"]]["depth"] == 1
    assert nodes[child["id"]]["depth"] == 2
    assert nodes[child["id"]]["via_hidden"] is False


def test_patch_visibility(client):
    owner, owner_headers = login(client, "阿岚")
    _, other_headers = login(client, "小舟")
    tree = create_tree(client, owner_headers)
    post_node(client, owner_headers, tree["id"], type="note", content="树主笔记")

    not_owner = client.patch(
        f"/api/v1/trees/{tree['id']}",
        json={"visibility": "private"},
        headers=other_headers,
    )
    assert not_owner.status_code == 403

    anonymous = client.patch(
        f"/api/v1/trees/{tree['id']}", json={"visibility": "private"}
    )
    assert anonymous.status_code == 401

    response = client.patch(
        f"/api/v1/trees/{tree['id']}",
        json={"visibility": "private"},
        headers=owner_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["visibility"] == "private"
    assert body["owner"]["id"] == owner["id"]
    assert "nodes" not in body

    public = get_tree(client, tree["id"]).json()
    assert public["visibility"] == "private"
    assert public["nodes"] == []
    assert public["permissions"]["can_reply"] is False
    assert public["stats"]["public_nodes"] == 0
    assert public["stats"]["in_rank"] is False
