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
    assert featured["root"]["paragraphs"]

    # v0.103.0：唯一有分量的评论先进入「最新评论」，今天写的马上能看到；
    # 树卡预览与动人评价都不再重复同一条（树卡只显诗句）。
    assert [i["author"] for i in body["latest"]] == ["评诗客"]
    assert featured["last_note"] is None
    assert body["trees"] == []
    assert body["highlights"] == []

    assert body["themes"], "结算后应给出意象入口"
    assert body["themes"][0]["representative"]


def test_discover_feed_highlights_filter_and_author_diversity(client):
    owner, oh = login(client, "起树者")
    a, ah = login(client, "甲")
    b, bh = login(client, "乙")
    tree = create_tree(client, oh)

    # 更早的两条有分量评论（留作「动人评价」候选；最新几条会被「最新评论」区块先取走）
    post_node(client, ah, tree["id"], type="note", content="春眠不觉晓，处处闻啼鸟。夜来风雨声，花落知多少。这诗里的春意，读来让人心里一软。")
    post_node(client, bh, tree["id"], type="note", content="空山新雨后，天气晚来秋。明月松间照，清泉石上流。山中的清静，真让人舍不得走。")

    # 过短、无句读的应付内容不入选
    post_node(client, ah, tree["id"], type="note", content="好")
    post_node(client, ah, tree["id"], type="note", content="边塞诗人有哪些呢？")
    # 有分量的长评入选
    good = "床前明月光，疑是地上霜。举头望明月，低头思故乡。这样写来，月色与乡愁便分不开了。"
    post_node(client, ah, tree["id"], type="note", content=good)
    post_node(client, bh, tree["id"], type="note", content=good + "读来令人动容。")
    # 再补两条不同的长评，保证排除预览评论后仍有甲乙各一条入选
    post_node(client, ah, tree["id"], type="note", content="月上柳梢头，人约黄昏后。这样的月夜总让人想起旧时相约的光景，久了便成了心口一点温热。")
    post_node(client, bh, tree["id"], type="note", content="举杯邀明月，对影成三人。一个人也好，至少还有月与影相伴，不算是真的孤单。")

    r = client.get("/api/v1/discover/feed")
    assert r.status_code == 200
    body = r.json()
    highlights = body["highlights"]
    assert highlights
    assert all(len(h["content"]) >= 30 for h in highlights)
    assert all(h["root"]["title"] == "静夜思" for h in highlights)
    assert {h["author"] for h in highlights} == {"甲", "乙"}
    # 今日一树预览已展示的评论（最新一条）不再出现在动人一评
    featured_note = body["featured"]["last_note"]["content"]
    assert all(h["content"] != featured_note for h in highlights)


def test_discover_feed_merges_duplicate_poem_trees(client, db_file):
    """v0.87.0：同一句诗因繁简/异文重复收录，建树直接复用，发现页只显示一棵。"""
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
    dup = client.post(
        "/api/v1/trees",
        json={"root_verse_id": "v_test_dup", "visibility": "public"},
        headers=ah,
    )
    assert dup.status_code == 200, dup.text
    assert dup.json()["id"] == t1["id"]

    post_node(client, ah, t1["id"], type="note", content="好")
    good = "床前明月光，疑是地上霜。举头望明月，低头思故乡。月色照进窗来，忽然就想起远方的家。"
    post_node(client, bh, t1["id"], type="note", content=good)

    body = client.get("/api/v1/discover/feed").json()
    # 只有一棵树，且在「今日一树」展示，不再重复列进「公共树」
    assert body["trees"] == []
    assert body["featured"]["tree_id"] == t1["id"]


def test_discover_feed_dedup_shared_preview_across_trees(client):
    """v0.87.0：同一首诗不再拆双树，不同诗各自保留，重复评论预览只出现一次。"""
    owner, oh = login(client, "种树人")
    a, ah = login(client, "甲")
    b, bh = login(client, "乙")
    t1 = create_tree(client, oh, verse="v_test_1")
    t2 = create_tree(client, ah, verse="v_extra_1_1")  # 另一首诗
    other = "月上柳梢头，人约黄昏后。这样的月夜总让人想起旧时相约的光景，久了便成了心口一点温热。"
    shared = "床前明月光，疑是地上霜。举头望明月，低头思故乡。月色照进窗来，忽然就想起远方的家。"
    post_node(client, ah, t1["id"], type="note", content=other)
    post_node(client, bh, t1["id"], type="note", content=shared)
    post_node(client, bh, t2["id"], type="note", content=shared)

    body = client.get("/api/v1/discover/feed").json()
    shown_ids = {t["tree_id"] for t in body["trees"]}
    if body["featured"]:
        shown_ids.add(body["featured"]["tree_id"])
    assert shown_ids == {t1["id"], t2["id"]}  # 两棵树都保留
    notes = [((body["featured"] or {}).get("last_note") or {}).get("content", "")]
    notes += [(t.get("last_note") or {}).get("content", "") for t in body["trees"]]
    notes += [h["content"] for h in body["highlights"]]
    notes += [i["content"] for i in body["latest"]]
    notes = [n for n in notes if n]
    assert sum("月色照进窗来" in n for n in notes) == 1
    assert sum("月上柳梢头" in n for n in notes) == 1


def test_discover_feed_hides_private_trees(client):
    _, h = login(client, "私密者")
    create_tree(client, h, visibility="private")
    r = client.get("/api/v1/discover/feed")
    body = r.json()
    assert body["featured"] is None and body["trees"] == [] and body["highlights"] == []


def test_discover_feed_latest_shows_newest_public_comments(client, db_file):
    """v0.103.0：评论页新增「最新评论」——最新公开评论按时间排在最前，隐私密树与重复/过短内容。"""
    owner, oh = login(client, "起树者")
    a, ah = login(client, "先写的人")
    b, bh = login(client, "后写的人")
    tree = create_tree(client, oh, visibility="public")
    old = "床前明月光，疑是地上霜。举头望明月，低头思故乡。这是早先写的一条有分量的评论。"
    post_node(client, ah, tree["id"], type="note", content=old)
    post_node(client, bh, tree["id"], type="note", content="好")  # 过短不占最新位
    # 另一棵公共树上的更新评论：不应被首页一树预览占用，要出现在最新评论之首
    other_tree = create_tree(client, bh, visibility="public")
    newest = "人生不满百，常怀千岁忧。刚写下的这条评论应该最先出现在最新评论里。"
    post_node(client, bh, other_tree["id"], type="note", content=newest)
    # 私密树上的新评论不能出现在公共广场
    private_tree = create_tree(client, oh, visibility="private")
    post_node(client, bh, private_tree["id"], type="note", content="这是私密树里的最新评论，不应公开显示。")

    body = client.get("/api/v1/discover/feed").json()
    latest = body["latest"]
    assert latest, body
    assert latest[0]["content"] == newest
    assert latest[0]["author"] == "后写的人"
    assert all(len(item["content"]) >= 6 for item in latest)
    assert all("私密树" not in item["content"] for item in latest)
    # 最新评论与热门/动人评价/树预览不重复同一条
    featured_note = ((body.get("featured") or {}).get("last_note") or {}).get("content", "")
    shown = {featured_note} | {h["content"] for h in body["highlights"]}
    shown |= {(t.get("last_note") or {}).get("content", "") for t in body["trees"]}
    assert all(item["content"] not in shown for item in latest)
