"""v0.48.0 发现页聚合：今日一树、动人一评、公共树预览、按意象逛，以及结算修活。"""

from __future__ import annotations

import sqlite3

from server.themes import latest_settled_date, utc_today
from tests.helpers import create_tree, login, post_node


def test_discover_feed_empty(client):
    r = client.get("/api/v1/discover/feed")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["featured"] is None
    assert body["highlights"] == []
    assert body["trees"] == []
    assert body["themes"] == []


def test_discover_feed_settles_today_and_returns_sections(client, db_file):
    owner, oh = login(client, "种树人")
    other, th = login(client, "评诗客")
    tree = create_tree(client, oh)
    # 一条够分量的公开接力（含标红诗句）
    post_node(
        client,
        th,
        tree["id"],
        type="note",
        content="床前明月光，疑是地上霜。举头望明月，低头思故乡。月色照进窗来，忽然就想起远方的家。",
    )

    r = client.get("/api/v1/discover/feed")
    assert r.status_code == 200, r.text
    body = r.json()

    # 当天已自动结算，不必再手调 settle_daily
    check = sqlite3.connect(db_file)
    check.row_factory = sqlite3.Row
    assert latest_settled_date(check) == utc_today()
    check.close()

    featured = body["featured"]
    assert featured and featured["tree_id"] == tree["id"]
    assert featured["public_nodes"] == 1
    assert featured["last_note"] and featured["last_note"]["author"] == "评诗客"
    assert featured["root"]["paragraphs"]

    assert len(body["trees"]) == 1
    assert body["trees"][0]["last_note"]["content"].startswith("床前明月光")

    assert len(body["highlights"]) == 1
    hl = body["highlights"][0]
    assert hl["author"] == "评诗客" and hl["tree_id"] == tree["id"]
    assert hl["content"].startswith("床前明月光") and hl["root"]["title"] == "静夜思"

    assert body["themes"], "结算后应给出意象入口"
    assert body["themes"][0]["representative"]


def test_discover_feed_highlights_filter_and_author_diversity(client):
    owner, oh = login(client, "起树者")
    a, ah = login(client, "甲")
    b, bh = login(client, "乙")
    tree = create_tree(client, oh)

    # 过短、无句读的应付内容不入选
    post_node(client, ah, tree["id"], type="note", content="好")
    post_node(client, ah, tree["id"], type="note", content="边塞诗人有哪些呢？")
    # 有分量的长评入选
    good = "床前明月光，疑是地上霜。举头望明月，低头思故乡。这样写来，月色与乡愁便分不开了。"
    post_node(client, ah, tree["id"], type="note", content=good)
    post_node(client, bh, tree["id"], type="note", content=good + "读来令人动容。")

    r = client.get("/api/v1/discover/feed")
    assert r.status_code == 200
    highlights = r.json()["highlights"]
    assert highlights
    assert all(len(h["content"]) >= 30 for h in highlights)
    assert all(h["root"]["title"] == "静夜思" for h in highlights)
    assert {h["author"] for h in highlights} == {"甲", "乙"}


def test_discover_feed_merges_duplicate_poem_trees(client, db_file):
    """v0.48.1 同一句诗因繁简/异文重复收录被起两棵树，发现页只显示一棵。"""
    owner, oh = login(client, "种树人")
    a, ah = login(client, "甲")
    b, bh = login(client, "乙")
    t1 = create_tree(client, oh, verse="v_test_1")

    # 模拟同一首诗的另一条重复收录（不同 verse_id、同一 poem/段落）
    check = sqlite3.connect(db_file)
    check.execute(
        """
        INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no,
                           content, normalized, char_len, content_simple,
                           normalized_simple, fame)
        SELECT 'v_test_dup', poem_id, dynasty, kind, author, title, line_no,
               content, normalized, char_len, content_simple,
               normalized_simple, fame
        FROM verse WHERE id = 'v_test_1'
        """
    )
    check.commit()
    check.close()
    t2 = create_tree(client, ah, verse="v_test_dup")

    post_node(client, ah, t1["id"], type="note", content="好")
    good = "床前明月光，疑是地上霜。举头望明月，低头思故乡。月色照进窗来，忽然就想起远方的家。"
    post_node(client, bh, t2["id"], type="note", content=good)

    body = client.get("/api/v1/discover/feed").json()
    assert len(body["trees"]) == 1
    assert body["trees"][0]["tree_id"] == t2["id"]
    assert body["featured"]["tree_id"] == t2["id"]
    assert body["trees"][0]["last_note"]["content"].startswith("床前明月光")


def test_discover_feed_hides_private_trees(client):
    _, h = login(client, "私密者")
    create_tree(client, h, visibility="private")
    r = client.get("/api/v1/discover/feed")
    body = r.json()
    assert body["featured"] is None and body["trees"] == [] and body["highlights"] == []
