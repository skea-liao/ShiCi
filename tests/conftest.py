"""pytest 共享夹具：临时诗库 + 可直插节点的辅助函数。"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

POEM_SCHEMA = """
CREATE TABLE poem (
    id            TEXT PRIMARY KEY,
    dynasty       TEXT NOT NULL,
    kind          TEXT NOT NULL,
    author        TEXT NOT NULL,
    title         TEXT NOT NULL,
    rhythmic      TEXT NOT NULL DEFAULT '',
    paragraphs    TEXT NOT NULL,
    source_id     TEXT NOT NULL DEFAULT '',
    author_simple TEXT NOT NULL DEFAULT '',
    title_simple  TEXT NOT NULL DEFAULT '',
    fame          REAL NOT NULL DEFAULT 0
);
CREATE TABLE verse (
    id                TEXT PRIMARY KEY,
    poem_id           TEXT NOT NULL,
    dynasty           TEXT NOT NULL,
    kind              TEXT NOT NULL,
    author            TEXT NOT NULL,
    title             TEXT NOT NULL,
    line_no           INTEGER NOT NULL,
    content           TEXT NOT NULL,
    normalized        TEXT NOT NULL,
    char_len          INTEGER NOT NULL,
    content_simple    TEXT NOT NULL DEFAULT '',
    normalized_simple TEXT NOT NULL DEFAULT '',
    fame              REAL NOT NULL DEFAULT 0
);
"""

PARAGRAPHS = ["床前明月光，疑是地上霜。", "举头望明月，低头思故乡。"]

VERSES = [
    (
        "v_test_1",
        "p_test_jingyesi",
        "唐",
        "shi",
        "李白",
        "静夜思",
        0,
        PARAGRAPHS[0],
        "床前明月光疑是地上霜",
        9,
        PARAGRAPHS[0],
        "床前明月光疑是地上霜",
        0.93,
    ),
    (
        "v_test_2",
        "p_test_jingyesi",
        "唐",
        "shi",
        "李白",
        "静夜思",
        1,
        PARAGRAPHS[1],
        "举头望明月低头思故乡",
        9,
        PARAGRAPHS[1],
        "举头望明月低头思故乡",
        0.9,
    ),
]


# v0.87.0「一首诗 = 一棵树」后，测试里需要多首互不相同的诗来各自建树。
# 生成 40 首低热度测试诗，保留《静夜思》作为默认首树，不影响检索/识别断言。
EXTRA_POEMS = []
EXTRA_VERSES = []
for _i in range(1, 41):
    _pid = f"p_extra_{_i}"
    _author = f"测试作者{_i}"
    _title = f"测试诗{_i}"
    _lines = [f"测试诗句{_i}之一，明月照窗前。", f"测试诗句{_i}之二，清风拂案头。"]
    EXTRA_POEMS.append((
        _pid, "唐", "shi", _author, _title,
        json.dumps(_lines, ensure_ascii=False), _author, _title, 0.01,
    ))
    for _n, _line in enumerate(_lines):
        _norm = re.sub(r"[，。！？、；：\s]", "", _line)
        EXTRA_VERSES.append((
            f"v_extra_{_i}_{_n + 1}", _pid, "唐", "shi", _author, _title,
            _n, _line, _norm, len(_norm), _line, _norm, 0.01,
        ))


@pytest.fixture(scope="session")
def db_template(tmp_path_factory):
    """会话级完整模板库：只建一次表/索引/夹具诗，用例直接复制，省去逐例 0.4s DDL。"""
    path = tmp_path_factory.mktemp("shici-template") / "poetry.db"
    conn = sqlite3.connect(path)
    conn.executescript(POEM_SCHEMA)
    conn.execute(
        """
        INSERT INTO poem (id, dynasty, kind, author, title, paragraphs,
                          author_simple, title_simple, fame)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "p_test_jingyesi",
            "唐",
            "shi",
            "李白",
            "静夜思",
            json.dumps(PARAGRAPHS, ensure_ascii=False),
            "李白",
            "静夜思",
            0.93,
        ),
    )
    conn.executemany(
        """
        INSERT INTO poem (id, dynasty, kind, author, title, paragraphs,
                          author_simple, title_simple, fame)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        EXTRA_POEMS,
    )
    conn.executemany(
        """
        INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no,
                           content, normalized, char_len, content_simple,
                           normalized_simple, fame)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        VERSES + EXTRA_VERSES,
    )
    conn.commit()
    conn.close()

    from server.db import init_schema

    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    init_schema(conn)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    for suffix in ("-wal", "-shm"):
        side = path.with_name(path.name + suffix)
        if side.exists():
            side.unlink()
    return path


@pytest.fixture()
def db_file(db_template, tmp_path, monkeypatch):
    path = tmp_path / "poetry.db"
    shutil.copyfile(db_template, path)
    from tests.helpers import reset_verse_pool

    reset_verse_pool()
    monkeypatch.setenv("SHICI_DB", str(path))
    monkeypatch.setenv("DEV_AUTH", "1")
    monkeypatch.setenv("SHICI_FAST_TEST", "1")
    return path


@pytest.fixture()
def client(db_file):
    from server.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def insert_node(db_file):
    def _insert(
        node_id: str,
        tree_id: str,
        author_id: str,
        parent_id: str | None = None,
        created_at: str = "2026-12-13T00:00:00.000000Z",
        status: str = "visible",
        anchor_verse_id: str = "v_test_1",
        node_type: str = "note",
        content: str = "",
        linked_tree_id: str | None = None,
    ) -> None:
        conn = sqlite3.connect(db_file)
        conn.execute(
            """
            INSERT INTO node (id, tree_id, parent_id, author_id,
                              anchor_verse_id, type, content, status, created_at, linked_tree_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                node_id,
                tree_id,
                parent_id,
                author_id,
                anchor_verse_id,
                node_type,
                content,
                status,
                created_at,
                linked_tree_id,
            ),
        )
        conn.commit()
        conn.close()

    return _insert


@pytest.fixture()
def set_node_status(db_file):
    def _set(node_id: str, status: str) -> None:
        conn = sqlite3.connect(db_file)
        conn.execute("UPDATE node SET status = ? WHERE id = ?", (status, node_id))
        conn.commit()
        conn.close()

    return _set
