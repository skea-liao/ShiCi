"""讨论页三栏：待续 / 最近（全站节点混排）/ 我的（按对话去重）。"""

from __future__ import annotations

from tests.helpers import create_tree, login, post_node


def test_discover_stream_mixes_starts_and_replies(client):
    owner, oh = login(client, "发帖人")
    other, th = login(client, "接话人")
    tree = create_tree(client, oh, verse="v_test_1")
    main = post_node(client, oh, tree["id"], type="note", content="起头的一句话。").json()["node"]
    reply = post_node(
        client, th, tree["id"], type="note", content="接在后面的一句。", parent_id=main["id"]
    ).json()["node"]
    free = client.post("/api/v1/trees/free", headers=oh).json()
    post_node(client, oh, free["id"], type="note", content="只给自己看的想法", anchor_verse_id="")

    items = client.get("/api/v1/discover/stream").json()["items"]
    by_node = {i["node_id"]: i for i in items}
    assert main["id"] in by_node and by_node[main["id"]]["kind"] == "start"
    assert reply["id"] in by_node and by_node[reply["id"]]["kind"] == "reply"
    assert by_node[reply["id"]]["reply_to"] == "发帖人"
    assert by_node[main["id"]]["verse_title"] == "静夜思"
    assert by_node[main["id"]]["node_count"] == 2
    assert by_node[main["id"]]["thread_title"] == "静夜思"
    times = [i["created_at"] for i in items]
    assert times == sorted(times, reverse=True)
    assert all(i["tree_id"] != free["id"] for i in items)


def test_me_conversations_dedup_by_conversation(client):
    owner, oh = login(client, "楼主")
    other, th = login(client, "路人")
    tree = create_tree(client, oh, verse="v_test_1")
    main = post_node(client, oh, tree["id"], type="note", content="起头正文。").json()["node"]
    post_node(client, th, tree["id"], type="note", content="路人的一层回复。", parent_id=main["id"])
    mine1 = post_node(
        client, oh, tree["id"], type="note", content="我接的第一句。", parent_id=main["id"]
    ).json()["node"]
    post_node(
        client, oh, tree["id"], type="note", content="我接的第二句。", parent_id=mine1["id"]
    )

    other_tree = create_tree(client, th, verse="v_extra_1_1")
    other_main = post_node(client, th, other_tree["id"], type="note", content="别人的起头。").json()["node"]
    post_node(
        client, oh, other_tree["id"], type="note", content="我路过接一句。", parent_id=other_main["id"]
    )
    free = client.post("/api/v1/trees/free", headers=oh).json()
    post_node(client, oh, free["id"], type="note", content="悄悄话一条", anchor_verse_id="")

    items = client.get("/api/v1/me/conversations", headers=oh).json()["items"]
    by_tree = {i["tree_id"]: i for i in items}
    assert len(items) == len(by_tree) == 3
    own = by_tree[tree["id"]]
    assert own["started"] and own["my_count"] == 2 and own["node_count"] == 4
    assert own["verse_title"] == "静夜思" and own["title"] == "静夜思"
    assert own["my_last"] in {"起头正文。", "我接的第一句。", "我接的第二句。"}
    assert not own["private"]

    joined = by_tree[other_tree["id"]]
    assert not joined["started"] and joined["my_count"] == 1 and joined["my_last"] == "我路过接一句。"
    assert joined["verse_title"]

    private = by_tree[free["id"]]
    assert private["started"] and private["private"] and private["is_text"]
    assert client.get("/api/v1/me/conversations").status_code == 401
