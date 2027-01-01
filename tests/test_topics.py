"""T1：讨论广场「待续话题」归位契约（公开话题、排序、真实接话与识别关联）。"""

from __future__ import annotations

import json
import sqlite3

from tests.helpers import create_tree, login, post_node


def _seed_topics(conn, pairs):
    for node_id, tree_id, owner_id, verse_ids in pairs:
        conn.execute(
            """
            INSERT INTO my_pending (id, owner_id, question_node_id, tree_id, question,
                                    note, answer_verse_ids, status, created_at)
            VALUES (?, ?, ?, ?, '你问过的话', '替你找到的话', ?, 'open', '2026-12-20T00:00:00Z')
            """,
            ("pend_" + node_id, owner_id, node_id, tree_id, json.dumps(verse_ids)),
        )


def test_discover_topics_public_only_and_sorted(client, db_file):
    """公开话题按接话数优先排序，私密树不进广场，匿名可读。"""
    lao, h_lao = login(client, "老廖")
    pub = create_tree(client, h_lao)
    priv = create_tree(client, h_lao, visibility="private")
    q1 = post_node(client, h_lao, pub["id"], type="note",
                   content="夫妻之间，该如何相处？", anchor_verse_id="v_test_1").json()["node"]
    q2 = post_node(client, h_lao, pub["id"], type="note",
                   content="边塞诗人有哪些呢？", anchor_verse_id="v_test_1").json()["node"]
    q3 = post_node(client, h_lao, priv["id"], type="note",
                   content="上苍压境，该如何抵挡？", anchor_verse_id="v_test_1").json()["node"]
    # 只有 q1 有人接话
    post_node(client, h_lao, pub["id"], type="note",
              content="愿得一心人，白头不相离。", parent_id=q1["id"], anchor_verse_id="",
              verse_links=[{"verse_id": "v_test_1", "content": "愿得一心人，白头不相离。"}])

    conn = sqlite3.connect(db_file)
    _seed_topics(conn, [
        (q1["id"], pub["id"], lao["id"], ["v_test_1"]),
        (q2["id"], pub["id"], lao["id"], ["v_test_1"]),
        (q3["id"], priv["id"], lao["id"], ["v_test_1"]),
    ])
    conn.commit()
    conn.close()

    anon = client.get("/api/v1/discover/topics").json()
    assert anon["total"] == 2
    assert anon["answered"] == 1
    assert [p["question_node_id"] for p in anon["items"]] == [q1["id"], q2["id"]]
    assert anon["items"][0]["short"] == "夫妻之间，该如何相处？"
    assert anon["items"][0]["asker"] == "老廖"
    assert anon["items"][0]["replies"][0]["content"] == "愿得一心人，白头不相离。"
    assert anon["items"][0]["answers"][0]["verse_id"] == "v_test_1"
    assert anon["items"][0]["can_answer"] is False  # 匿名只读

    mine = client.get("/api/v1/discover/topics", headers=h_lao).json()
    assert mine["total"] == 2
    assert mine["items"][0]["can_answer"] is True


def test_topic_answer_persists_verse_links(client, db_file):
    """话题「接一句」落为问题节点下的真实回复，并保留停笔识别出的诗句关联。"""
    lao, h_lao = login(client, "老廖")
    pub = create_tree(client, h_lao)
    q = post_node(client, h_lao, pub["id"], type="note",
                  content="还有其他写劳动人民的诗吗？", anchor_verse_id="v_test_1").json()["node"]
    conn = sqlite3.connect(db_file)
    _seed_topics(conn, [(q["id"], pub["id"], lao["id"], [])])
    conn.commit()
    conn.close()

    text = "「陶尽门前土，屋上无片瓦。」"
    links = [{"verse_id": "v_test_1", "content": "陶尽门前土，屋上无片瓦。",
              "author": "梅尧臣", "title": "陶者", "start": 1, "end": 1 + len("陶尽门前土，屋上无片瓦。")}]
    res = post_node(client, h_lao, pub["id"], type="note", parent_id=q["id"],
                    content=text, anchor_verse_id="", verse_links=links)
    assert res.status_code == 201, res.text
    topics = client.get("/api/v1/discover/topics", headers=h_lao).json()
    assert len(topics["items"][0]["replies"]) == 1
    assert topics["items"][0]["replies"][0]["content"] == "「陶尽门前土，屋上无片瓦。」"

    conn = sqlite3.connect(db_file)
    row = conn.execute("SELECT verse_links FROM node WHERE parent_id = ?", (q["id"],)).fetchone()
    assert "陶尽门前土" in row[0]
    conn.close()


def test_topic_verse_sheet_single_button(client):
    """点诗句弹层只留「用这句接上」一个按钮，避免双按钮挤压成竖排。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    sheet = app[app.index("function tpOpenVerseSheet("):app.index("async function tpLoad(")]
    assert sheet.count("<button") == 2  # 头部关闭 × + 用这句接上
    assert "data-tp-use" in sheet and "data-close>关闭" not in sheet
    assert ".tp-sheet .sheet-acts .btn{flex:1 1 0;width:0;min-width:0;white-space:nowrap;letter-spacing:0;margin-top:0}" in styles
