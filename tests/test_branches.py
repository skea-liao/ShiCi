"""v0.50.0 分枝测试：选句写评论既起新树、又挂回原树，双向可链接。"""

from __future__ import annotations

from tests.helpers import create_tree, get_tree, login, post_node


def _branch(client, headers, tree_id, **payload):
    return client.post(
        f"/api/v1/trees/{tree_id}/branches", json=payload, headers=headers
    )


def test_branch_creates_new_tree_and_link_on_old_tree(client):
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
    new_tree = data["tree"]
    link_node = data["node"]

    # 新树以选中句为根，并记住来源树
    assert new_tree["id"] != tree["id"]
    assert new_tree["visibility"] == "public"
    assert new_tree["root"]["verse_id"] == "v_test_2"
    assert new_tree["source"]["tree_id"] == tree["id"]
    assert new_tree["source"]["title"] == "静夜思"

    # 原树上多了一个挂接节点：挂在被点节点下、直接显示评论正文、可点进新树
    assert link_node["parent_id"] == old_node["id"]
    assert link_node["type"] == "note"
    assert "异乡看月亮" in link_node["content"]
    assert link_node["linked_tree"]["tree_id"] == new_tree["id"]
    assert link_node["linked_tree"]["content"] == "举头望明月，低头思故乡。"

    # 新树独立显示，首节点即用户的评论
    new_detail = get_tree(client, new_tree["id"], headers=visitor_h, view="owner").json()
    assert len(new_detail["nodes"]) == 1
    assert "异乡看月亮" in new_detail["nodes"][0]["content"]
    assert new_detail["source"]["tree_id"] == tree["id"]

    # 原树公共视图可见这个分支入口
    old_detail = get_tree(client, tree["id"]).json()
    links = [n for n in old_detail["nodes"] if n.get("linked_tree")]
    assert len(links) == 1
    assert links[0]["linked_tree"]["tree_id"] == new_tree["id"]

    # 树主收到提醒
    notifs = client.get("/api/v1/notifications", headers=owner_h).json()
    assert notifs["unread_count"] == 1
    assert notifs["items"][0]["node_id"] == link_node["id"]

    # 幂等：同一 client_token 不重复建树/挂接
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
    assert again.json()["tree"]["id"] == new_tree["id"]
    assert again.json()["node"]["id"] == link_node["id"]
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
