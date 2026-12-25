"""v0.87.0：一首诗 = 一棵树，身份归一、公开唯一、私密独立与存量合并。"""

from __future__ import annotations

import json
import sqlite3

from tests.helpers import create_tree, login

TS = "2026-01-01T00:00:00Z"


def test_same_poem_different_verses_reuse_one_tree(client):
    u1, h1 = login(client, "甲")
    u2, h2 = login(client, "乙")
    first = create_tree(client, h1, verse="v_test_1")
    again = client.post(
        "/api/v1/trees",
        json={"root_verse_id": "v_test_2", "visibility": "public"},
        headers=h2,
    )
    assert again.status_code == 200, again.text
    assert again.json()["id"] == first["id"]
    assert again.json()["owner"]["id"] == u1["id"]
    assert client.get("/api/v1/public/trees").json()["total"] == 1


def test_same_poem_duplicate_poem_ids_reuse_one_tree(client, db_file):
    """繁简/异文双版本 poem_id 不同，按诗文归一指纹仍归同一棵树。"""
    from tests.conftest import PARAGRAPHS

    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
        "VALUES ('p_dup', '唐', 'shi', '李白', '静夜思', ?, '李白', '静夜思', 0.9)",
        (json.dumps(PARAGRAPHS, ensure_ascii=False),),
    )
    conn.execute(
        "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, "
        "content, normalized, char_len, content_simple, normalized_simple, fame) "
        "VALUES ('v_dup', 'p_dup', '唐', 'shi', '李白', '静夜思', 0, "
        "'床前明月光，疑是地上霜。', '床前明月光疑是地上霜', 9, "
        "'床前明月光，疑是地上霜。', '床前明月光疑是地上霜', 0.9)",
    )
    conn.commit()
    conn.close()

    _, h1 = login(client, "甲")
    _, h2 = login(client, "乙")
    first = create_tree(client, h1, verse="v_test_1")
    again = client.post(
        "/api/v1/trees",
        json={"root_verse_id": "v_dup", "visibility": "public"},
        headers=h2,
    )
    assert again.status_code == 200, again.text
    assert again.json()["id"] == first["id"]


def test_private_tree_can_coexist_with_public_tree(client):
    pub = create_tree(client, login(client, "甲")[1], verse="v_test_1")
    priv = create_tree(client, login(client, "乙")[1], visibility="private", verse="v_test_1")
    assert priv["id"] != pub["id"]
    assert client.get("/api/v1/public/trees").json()["total"] == 1


def test_existing_duplicate_poem_trees_are_merged_on_startup(db_file):
    """存量同诗多树在 init_schema 时幂等合并：节点、通知与主题关联一并迁移。"""
    from server.db import init_schema

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    init_schema(conn)  # 先建业务表，再灌入迁移前的存量数据
    conn.executescript(
        f"""
        INSERT INTO tree (id, owner_id, root_verse_id, visibility, created_at, updated_at)
        VALUES ('t_old', 'u1', 'v_test_1', 'public', '2025-01-01T00:00:00Z', '2025-01-01T00:00:00Z');
        INSERT INTO tree (id, owner_id, root_verse_id, visibility, created_at, updated_at)
        VALUES ('t_new', 'u2', 'v_test_2', 'public', '{TS}', '{TS}');
        INSERT INTO node (id, tree_id, parent_id, author_id, anchor_verse_id, type, content, created_at)
        VALUES ('n_old', 't_old', NULL, 'u1', 'v_test_1', 'note', '甲', '{TS}');
        INSERT INTO node (id, tree_id, parent_id, author_id, anchor_verse_id, type, content, created_at)
        VALUES ('n_new', 't_new', NULL, 'u2', 'v_test_2', 'note', '乙', '{TS}');
        INSERT INTO notification (id, recipient_id, actor_id, tree_id, node_id, view, kind, content, created_at)
        VALUES ('nt_1', 'u1', 'u2', 't_new', 'n_new', 'public', 'reply', '乙', '{TS}');
        INSERT INTO theme (id, name, imagery_tags, date, status)
        VALUES ('th_1', '月下', '[]', '2026-01-01', 'published');
        INSERT INTO theme_tree (theme_id, tree_id, weight) VALUES ('th_1', 't_new', 1.0);
        """
    )
    conn.commit()
    conn.close()

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    init_schema(conn)
    assert conn.execute("SELECT count(*) FROM tree WHERE visibility='public'").fetchone()[0] == 1
    assert conn.execute("SELECT id FROM tree WHERE visibility='public'").fetchone()[0] == "t_old"
    assert conn.execute("SELECT tree_id FROM node WHERE id='n_new'").fetchone()[0] == "t_old"
    assert conn.execute("SELECT tree_id FROM notification WHERE id='nt_1'").fetchone()[0] == "t_old"
    assert conn.execute("SELECT tree_id FROM theme_tree WHERE theme_id='th_1'").fetchone()[0] == "t_old"
    # 幂等：再跑一次不报错、数据不变
    init_schema(conn)
    assert conn.execute("SELECT count(*) FROM node").fetchone()[0] == 2
    conn.close()
