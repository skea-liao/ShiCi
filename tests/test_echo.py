"""「回响」S2：待续主轴、三块辅线与新用户第一跳的契约测试。"""

from __future__ import annotations

import json
import sqlite3

from server import echo as echo_mod
from server import echo_data
from tests.helpers import create_tree, login, post_node


def _insert_verse(conn, vid, content, author="李白", title="静夜思"):
    conn.execute(
        """
        INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no,
                           content, normalized, char_len, content_simple,
                           normalized_simple, fame)
        VALUES (?, ?, '唐', 'shi', ?, ?, 0, ?, ?, ?, ?, ?, 0.9)
        """,
        (vid, "p_" + vid, author, title, content, content, len(content), content, content),
    )


def _insert_pending(conn, node_id, tree_id, owner_id, answer_ids, note="替你找到的话"):
    conn.execute(
        """
        INSERT INTO my_pending (id, owner_id, question_node_id, tree_id, question,
                                note, answer_verse_ids, status, created_at)
        VALUES (?, ?, ?, ?, '你问过的话', ?, ?, 'open', '2026-12-20T00:00:00Z')
        """,
        ("pend_" + node_id, owner_id, node_id, tree_id, note, json.dumps(answer_ids)),
    )


def test_seed_is_idempotent_and_skips_orphans(db_file):
    """种子必须按真实 node/verse 存在性校验，重复导入不产生重复行。"""
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    echo_mod.init_echo_seed(conn)
    assert conn.execute("SELECT COUNT(*) FROM my_pending").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM my_link").fetchone()[0] == 0

    conn.execute(
        "INSERT INTO user (id, nickname, created_at) VALUES ('u_seed', '种子用户', '2026-12-01')"
    )
    conn.execute(
        "INSERT INTO tree (id, owner_id, root_verse_id, created_at, updated_at) "
        "VALUES ('t_seed', 'u_seed', 'v_test_1', '2026-12-01', '2026-12-01')"
    )
    first = echo_data.PENDING_SEEDS[0]
    conn.execute(
        "INSERT INTO node (id, tree_id, author_id, anchor_verse_id, content, created_at) "
        "VALUES (?, 't_seed', 'u_seed', 'v_test_1', '还有其他写劳动人民的诗吗？', '2026-12-18')",
        (first["question_node_id"],),
    )
    conn.commit()
    echo_mod.init_echo_seed(conn)
    echo_mod.init_echo_seed(conn)
    assert conn.execute("SELECT COUNT(*) FROM my_pending").fetchone()[0] == 1
    row = conn.execute("SELECT * FROM my_pending").fetchone()
    assert row["owner_id"] == "u_seed"
    assert row["note"] == first["note"]
    assert json.loads(row["answer_verse_ids"]) == []  # 测试库无这些 verse，不写孤儿
    conn.close()


def test_pending_main_axis_and_real_reply(db_file, client):
    """待续答案按 verse_id 回查；补一句是真实 node，回帖后 answered 与 replies 同步。"""
    lao, h_lao = login(client, "老廖")
    guest, h_guest = login(client, "新来的")
    tree = create_tree(client, h_lao)
    q = post_node(
        client, h_lao, tree["id"],
        type="note", content="还有其他写劳动人民的诗吗？", anchor_verse_id="v_test_1",
    ).json()["node"]

    conn = sqlite3.connect(db_file)
    _insert_verse(conn, "v_echo_a", "陶尽门前土，屋上无片瓦。", "梅尧臣", "陶者")
    _insert_verse(conn, "v_echo_b", "可怜身上衣正单，心忧炭贱愿天寒。", "白居易", "卖炭翁")
    _insert_pending(conn, q["id"], tree["id"], lao["id"], ["v_echo_a", "v_echo_b"])
    conn.execute(
        "INSERT INTO my_link (id, user_id, source_node_id, verse_id, quote, created_at) "
        "VALUES ('lnk_1', ?, ?, 'v_echo_a', '陶尽门前土', '2026-12-20')",
        (lao["id"], q["id"]),
    )
    conn.commit()
    conn.close()

    r = client.get("/api/v1/me/pending", headers=h_lao)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1 and data["answered"] == 0
    p = data["items"][0]
    assert p["mine"] is True and p["can_answer"] is True and p["private_tree"] is False
    assert [a["quote"] for a in p["answers"]] == [
        "陶尽门前土，屋上无片瓦。", "可怜身上衣正单，心忧炭贱愿天寒。",
    ]
    assert p["answers"][0]["author"] == "梅尧臣"

    client.cookies.clear()
    anon = client.get("/api/v1/echo/pending").json()
    assert anon["total"] == 1 and anon["items"][0]["can_answer"] is False

    # 新用户补一句 = 在问题节点下真实回帖，不自动挂诗
    added = post_node(
        client, h_guest, tree["id"],
        type="note", content="还有《蚕妇》的「遍身罗绮者，不是养蚕人」",
        parent_id=q["id"], anchor_verse_id="",
    )
    assert added.status_code == 201

    after = client.get("/api/v1/me/pending", headers=h_lao).json()
    assert after["answered"] == 1
    assert len(after["items"][0]["replies"]) == 1
    assert after["items"][0]["replies"][0]["content"].startswith("还有《蚕妇》")
    assert after["items"][0]["replies"][0]["mine"] is False

    # 三块压缩辅线
    echo = client.get("/api/v1/me/echo", headers=h_lao)
    assert echo.status_code == 200 and echo.json()["item"]["content"]
    assert echo.json()["pool"]
    links = client.get("/api/v1/me/links", headers=h_lao)
    assert links.status_code == 200
    assert links.json()["items"][0]["links"][0]["quote"] == "陶尽门前土，屋上无片瓦。"
    taste = client.get("/api/v1/me/taste", headers=h_lao)
    assert taste.status_code == 200 and "poets" in taste.json() and "themes" in taste.json()


def test_private_pending_hidden_from_anonymous(db_file, client):
    lao, h_lao = login(client, "老廖")
    tree = create_tree(client, h_lao, visibility="private")
    q = post_node(
        client, h_lao, tree["id"],
        type="note", content="上苍压境，该如何抵挡", anchor_verse_id="",
    ).json()["node"]
    conn = sqlite3.connect(db_file)
    _insert_pending(conn, q["id"], tree["id"], lao["id"], [])
    conn.commit()
    conn.close()

    mine = client.get("/api/v1/me/pending", headers=h_lao).json()
    assert mine["total"] == 1 and mine["items"][0]["private_tree"] is True
    assert mine["items"][0]["can_answer"] is True
    client.cookies.clear()
    assert client.get("/api/v1/echo/pending").json()["total"] == 0
    assert client.get("/api/v1/echo/pending", params={"tree_id": tree["id"]}).json()["total"] == 0


def test_first_echo_honest_empty_and_real_match(db_file, client):
    lao, h_lao = login(client, "老廖")
    tree = create_tree(client, h_lao)
    client.cookies.clear()
    low = client.get("/api/v1/echo/first", params={"q": "今天有点想家"}).json()
    assert low["empty"] is True and low["old"] is None
    assert low["empty_text"]

    post_node(
        client, h_lao, tree["id"],
        type="note", content="举头望明月低头思故乡，今天突然有点想家了",
        anchor_verse_id="v_test_1",
    )
    hit = client.get("/api/v1/echo/first", params={"q": "举头望明月低头思故乡，想家"}).json()
    assert hit["empty"] is False
    assert hit["old"]["author"] == "老廖"
    assert "想家" in hit["old"]["text"]
    assert hit["ancient"]["title"] == "静夜思"


def test_echo_switch_off(db_file, client, monkeypatch):
    monkeypatch.setenv("SHICI_ECHO", "0")
    assert client.get("/api/v1/echo/pending").status_code == 404
    assert client.get("/api/v1/me/pending").status_code == 401  # 需登录，开关在鉴权之后
    _, h = login(client, "老廖")
    assert client.get("/api/v1/me/pending", headers=h).status_code == 404


def test_verse_quote_is_complete_sentence(db_file, client):
    """主库 verse 按逗号分句存储时，待续答案必须拼成完整语义句，不显示半截。"""
    lao, h_lao = login(client, "老廖")
    tree = create_tree(client, h_lao)
    q = post_node(
        client, h_lao, tree["id"],
        type="note", content="还有其他写劳动人民的诗吗？", anchor_verse_id="v_test_1",
    ).json()["node"]
    paras = ["陶尽门前土，", "屋上无片瓦。", "十指不沾泥，", "鳞鳞居大厦。"]
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
        "VALUES ('p_taozhe', '宋', 'shi', '梅尧臣', '陶者', ?, '梅尧臣', '陶者', 0.5)",
        (json.dumps(paras, ensure_ascii=False),),
    )
    conn.execute(
        "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, "
        "content, normalized, char_len, content_simple, normalized_simple, fame) "
        "VALUES ('v_taozhe_1', 'p_taozhe', '宋', 'shi', '梅尧臣', '陶者', 0, "
        "'陶尽门前土，', '陶尽门前土', 5, '陶尽门前土，', '陶尽门前土', 0.5)"
    )
    _insert_pending(conn, q["id"], tree["id"], lao["id"], ["v_taozhe_1"])
    conn.commit()
    conn.close()

    ans = client.get("/api/v1/me/pending", headers=h_lao).json()["items"][0]["answers"][0]
    assert ans["quote"] == "陶尽门前土，屋上无片瓦。"
    assert ans["author"] == "梅尧臣"
