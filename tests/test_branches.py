"""v0.87.0 分枝语义：选句写评论只在同一棵树内以所选句为锚点接力，不再另起新树。"""

from __future__ import annotations

from tests.helpers import create_tree, get_tree, login, post_node


def _branch(client, headers, tree_id, **payload):
    return client.post(
        f"/api/v1/trees/{tree_id}/branches", json=payload, headers=headers
    )


def test_branch_stays_in_same_tree_and_anchors_selected_verse(client):
    owner, owner_h = login(client, "树主")
    visitor, visitor_h = login(client, "访客")
    tree = create_tree(client, owner_h)
    old_node = post_node(
        client, owner_h, tree["id"], type="note", content="此诗最打动我的是床前明月光"
    ).json()["node"]

    resp = _branch(
        client,
        visitor_h,
        tree["id"],
        parent_id=old_node["id"],
        root_verse_id="v_test_2",
        type="note",
        content="举头望明月，低头思故乡。我也在异乡看月亮",
        client_token="c_branch_1",
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["tree"]["id"] == tree["id"]  # 一首诗一棵树，绝不另起新树
    node = data["node"]
    assert node["parent_id"] == old_node["id"]
    assert node["type"] == "note"
    assert "异乡看月亮" in node["content"]
    assert node["anchor"]["verse_id"] == "v_test_2"
    assert not node.get("linked_tree")

    # 原树公共视图直接多了这条接力，树总数仍为 1
    old_detail = get_tree(client, tree["id"]).json()
    assert len(old_detail["nodes"]) == 2
    assert {n["id"] for n in old_detail["nodes"]} == {old_node["id"], node["id"]}
    assert client.get("/api/v1/public/trees").json()["total"] == 1

    # 从同一首诗的另一句建树，也复用同一棵树
    again_tree = client.post(
        "/api/v1/trees",
        json={"root_verse_id": "v_test_2", "visibility": "public"},
        headers=visitor_h,
    )
    assert again_tree.status_code == 200, again_tree.text
    assert again_tree.json()["id"] == tree["id"]

    # 树主收到提醒
    notifs = client.get("/api/v1/notifications", headers=owner_h).json()
    assert notifs["unread_count"] == 1
    assert notifs["items"][0]["node_id"] == node["id"]

    # 幂等：同一 client_token 不重复接力
    again = _branch(
        client,
        visitor_h,
        tree["id"],
        parent_id=old_node["id"],
        root_verse_id="v_test_2",
        type="note",
        content="举头望明月，低头思故乡。我也在异乡看月亮",
        client_token="c_branch_1",
    )
    assert again.status_code == 200, again.text
    assert again.json()["node"]["id"] == node["id"]
    assert len(get_tree(client, tree["id"]).json()["nodes"]) == 2


def test_branch_validation_and_permissions(client):
    owner, owner_h = login(client, "树主")
    visitor, visitor_h = login(client, "访客")
    tree = create_tree(client, owner_h)

    # 未登录 401
    assert _branch(client, {}, tree["id"], root_verse_id="v_test_2", content="你好").status_code == 401

    # root_verse_id 不存在 400
    assert _branch(client, visitor_h, tree["id"], root_verse_id="v_nope", content="你好").status_code == 400

    # parent_id 不属于该树 400
    other = create_tree(client, owner_h)
    other_node = post_node(client, owner_h, other["id"], type="note", content="别树").json()["node"]
    assert _branch(
        client, visitor_h, tree["id"], parent_id=other_node["id"], root_verse_id="v_test_2", content="你好"
    ).status_code == 400

    # 私密树不接受外部接力 403
    priv = create_tree(client, owner_h, visibility="private")
    assert _branch(client, visitor_h, priv["id"], root_verse_id="v_test_2", content="你好").status_code == 403
