"""v0.104.0 讨论广场：树 = 帖、节点 = 楼；纯文字帖公开；我参与的。"""

from __future__ import annotations

from tests.helpers import create_tree, login, post_node


def test_feed_posts_group_poem_tree_and_text_post(client):
    owner, oh = login(client, "发帖人")
    other, th = login(client, "回帖人")
    # 挂诗帖：树主首条是主帖，其他节点是楼层回复
    tree = create_tree(client, oh, verse="v_test_1")
    post_node(client, oh, tree["id"], type="note", content="今晚加班回家，忽然想起这句。")
    post_node(client, th, tree["id"], type="note", content="这句我也喜欢。")
    # 纯文字帖：空根公开树（每帖一棵）
    text_tree = client.post(
        "/api/v1/trees", json={"root_verse_id": "", "visibility": "public"}, headers=oh
    )
    assert text_tree.status_code == 201, text_tree.text
    tid = text_tree.json()["id"]
    assert text_tree.json()["root"]["verse_id"] == ""
    post_node(
        client, oh, tid, type="note",
        content="想问问大家：读诗会先看注释吗？\n我发现自己一旦先看了，就读不进去了。",
    )

    posts = client.get("/api/v1/discover/feed").json()["posts"]
    by_id = {p["tree_id"]: p for p in posts}
    poem = by_id[tree["id"]]
    assert poem["kind"] == "poem"
    assert poem["reply_count"] == 1
    assert poem["main"]["content"] == "今晚加班回家，忽然想起这句。"
    assert poem["last_reply"]["author"] == "回帖人"
    assert poem["root"]["title"] == "静夜思"
    text_post = by_id[tid]
    assert text_post["kind"] == "text" and text_post["reply_count"] == 0
    assert text_post["title"] == "想问问大家：读诗会先看注释吗？"
    assert text_post["body"].startswith("我发现自己")


def test_text_post_can_be_replied_like_floor(client):
    owner, oh = login(client, "楼主")
    other, th = login(client, "回帖人")
    tid = client.post(
        "/api/v1/trees", json={"root_verse_id": "", "visibility": "public"}, headers=oh
    ).json()["id"]
    main = post_node(client, oh, tid, type="note", content="一条纯文字帖，够长够清楚。").json()["node"]
    reply = post_node(
        client, th, tid, type="note", content="回复这条纯文字帖。", parent_id=main["id"]
    )
    assert reply.status_code == 201, reply.text
    assert reply.json()["node"]["anchor"]["verse_id"] == ""
    post = client.get("/api/v1/discover/feed").json()["posts"][0]
    assert post["tree_id"] == tid and post["reply_count"] == 1
    assert post["last_reply"]["content"] == "回复这条纯文字帖。"


def test_private_free_thought_tree_not_in_plaza_posts(client):
    _, oh = login(client, "私密的人")
    free = client.post("/api/v1/trees/free", headers=oh).json()
    post_node(client, oh, free["id"], type="note", content="只给自己看的想法", anchor_verse_id="")
    posts = client.get("/api/v1/discover/feed").json()["posts"]
    assert all(p["tree_id"] != free["id"] for p in posts)


def test_me_discussions_lists_my_posts_and_replies(client):
    owner, oh = login(client, "楼主")
    other, th = login(client, "路人")
    tree = create_tree(client, oh, verse="v_test_1")
    post_node(client, oh, tree["id"], type="note", content="主帖正文，写在前面。")
    reply_other = post_node(client, th, tree["id"], type="note", content="路人的一层回复。").json()["node"]
    reply_me = post_node(client, oh, tree["id"], type="note", content="楼主的一层回复。").json()["node"]
    text_tree = client.post(
        "/api/v1/trees", json={"root_verse_id": "", "visibility": "public"}, headers=oh
    ).json()
    post_node(client, oh, text_tree["id"], type="note", content="纯文字帖正文，也够长。")
    free = client.post("/api/v1/trees/free", headers=oh).json()
    post_node(client, oh, free["id"], type="note", content="悄悄话一条", anchor_verse_id="")

    mine = client.get("/api/v1/me/discussions", headers=oh).json()
    post_ids = {p["tree_id"] for p in mine["posts"]}
    assert tree["id"] in post_ids and text_tree["id"] in post_ids and free["id"] in post_ids
    free_post = next(p for p in mine["posts"] if p["tree_id"] == free["id"])
    assert free_post["visibility"] == "private" and free_post["reply_count"] == 0
    reply_ids = {r["node_id"] for r in mine["replies"]}
    assert reply_me["id"] in reply_ids
    assert reply_other["id"] not in reply_ids
    # 主帖节点不算「我的回复」，私密树里的想法也不算
    nodes = client.get(f"/api/v1/trees/{tree['id']}").json()["nodes"]
    main_id = next(n["id"] for n in nodes if n["content"].startswith("主帖正文"))
    assert main_id not in reply_ids
    assert all(r["tree_id"] != free["id"] for r in mine["replies"])
    item = next(r for r in mine["replies"] if r["node_id"] == reply_me["id"])
    assert item["post"]["kind"] == "poem" and item["post"]["root"]["title"] == "静夜思"


def test_me_discussions_requires_login(client):
    assert client.get("/api/v1/me/discussions").status_code == 401
