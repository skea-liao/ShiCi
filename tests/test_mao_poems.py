"""毛泽东诗词补录与名篇排序测试。"""

from __future__ import annotations

import json
import sqlite3

from scripts import import_poetry as base
from scripts.import_mao_poems import import_mao_poems
from scripts.mao_poems_data import MAO_POEMS
from scripts.poetry_search import VerseIndex


def _make_db(path):
    conn = sqlite3.connect(str(path))
    conn.executescript(base.SCHEMA)
    conn.commit()
    conn.close()
    return path


def _add_poem(db_path, pid: str, title: str, line: str) -> None:
    conn = sqlite3.connect(str(db_path))
    norm = base.normalize(line)
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,"
        "author_simple,title_simple,fame) VALUES (?,?,?,?,?,?,?,?,0)",
        (pid, "近现代", "shi", "毛泽东", title, json.dumps([line], ensure_ascii=False),
         "毛泽东", title),
    )
    conn.execute(
        """INSERT INTO verse (id, poem_id, dynasty, kind, author, title,
                              line_no, content, normalized, char_len,
                              content_simple, normalized_simple, fame)
           VALUES (?, ?, '近现代', 'shi', '毛泽东', ?, 0, ?, ?, ?, ?, ?, 0)""",
        (f"v_{pid}", pid, title, line, norm, len(norm), line, norm),
    )
    conn.commit()
    conn.close()


def test_mao_data_quality():
    assert len(MAO_POEMS) >= 45
    titles = [p["title"] for p in MAO_POEMS]
    assert len(titles) == len(set(titles))
    for item in MAO_POEMS:
        assert item["title"].strip()
        assert len(item["content"]) >= 8
        # 至少有一个句末标点，保证能切成句
        assert any(ch in item["content"] for ch in "。！？；")


def test_mao_famous_seeds_rank_before_cold_poems(tmp_path):
    db = _make_db(tmp_path / "mao.db")
    _add_poem(db, "p_xue", "沁园春·雪", "北国风光，")
    _add_poem(db, "p_changzheng", "长征", "红军不怕远征难，")
    _add_poem(db, "p_loushan", "忆秦娥·娄山关", "西风烈，")
    _add_poem(db, "p_hhr", "贺新郎·读史", "人猿相揖别。")
    _add_poem(db, "p_kanshan", "看山", "三上北高峰，")

    index = VerseIndex(db)
    try:
        data = index.author_poems("毛泽东", 0, 10)
        order = [it["title"] for it in data["items"]]
        assert data["total"] == 5
        assert order[:3] == ["沁园春·雪", "长征", "忆秦娥·娄山关"]
        assert order.index("贺新郎·读史") > 2
        assert order.index("看山") > 2
        # 种子已进名篇表，人物板不再依赖额外的 10 篇特例
        assert len(VerseIndex._FAMOUS_BY_AUTHOR["毛泽东"]) >= 20
        assert VerseIndex._famous_rank("北国风光，", "毛泽东") < VerseIndex._FAMOUS_RANK_MISS
        assert VerseIndex._famous_rank("人猿相揖别。", "毛泽东") == VerseIndex._FAMOUS_RANK_MISS
        # 别的作者不会蹭毛泽东名篇种子
        assert VerseIndex._famous_rank("北国风光，", "李白") == VerseIndex._FAMOUS_RANK_MISS
    finally:
        index.close()


def test_import_mao_poems_is_idempotent_and_updates_aux_indexes(tmp_path):
    db = _make_db(tmp_path / "import.db")
    # 预置 poem_fts 与 verse_pick（线上两表均存在）
    from scripts.poem_fts import create_table

    conn = sqlite3.connect(str(db))
    create_table(conn)
    conn.execute(
        """CREATE TABLE verse_pick (
            id TEXT PRIMARY KEY, poem_id TEXT NOT NULL, dynasty TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT '', author TEXT NOT NULL, title TEXT NOT NULL,
            line_no INTEGER NOT NULL, content TEXT NOT NULL,
            content_simple TEXT NOT NULL DEFAULT '',
            normalized_simple TEXT NOT NULL DEFAULT '', fame REAL NOT NULL DEFAULT 0
        )"""
    )
    conn.commit()
    conn.close()

    # 模拟库内已有《应舞狮》（标题不同、半句版本），校验按首句前缀跳过重复
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,"
        "author_simple,title_simple,fame) VALUES (?,?,?,?,?,?,?,?,0)",
        ("p_old", "近现代", "shi", "毛泽东", "儿歌·应舞狮",
         json.dumps(["狮子眼鼓鼓，"], ensure_ascii=False), "毛泽东", "儿歌·应舞狮"),
    )
    conn.execute(
        """INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no,
                              content, normalized, char_len,
                              content_simple, normalized_simple, fame)
           VALUES ('v_old','p_old','近现代','shi','毛泽东','儿歌·应舞狮',0,
                   '狮子眼鼓鼓，','狮子眼鼓鼓',5,'狮子眼鼓鼓，','狮子眼鼓鼓',0)"""
    )
    conn.commit()
    conn.close()

    stats = import_mao_poems(db, verbose=False)
    assert stats["listed"] == len(MAO_POEMS)
    assert stats["added"] == len(MAO_POEMS) - 1
    assert stats["skipped"] == 1
    assert stats["poems_total"] == len(MAO_POEMS)

    # 再跑一次：幂等，全部跳过
    stats2 = import_mao_poems(db, verbose=False)
    assert stats2["added"] == 0
    assert stats2["skipped"] == len(MAO_POEMS)

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    assert conn.execute("SELECT COUNT(*) FROM poem WHERE author_simple='毛泽东'").fetchone()[0] == len(MAO_POEMS)
    assert conn.execute("SELECT COUNT(*) FROM poem_fts WHERE author='毛泽东'").fetchone()[0] == len(MAO_POEMS) - 1
    # 咏指甲花进了整诗 FTS
    row = conn.execute("SELECT content FROM poem_fts WHERE title LIKE '%指甲花%'").fetchone()
    assert row is not None and "百花皆竞春" in row[0]
    # verse_pick 只放前两行且长度合规
    rows = conn.execute(
        "SELECT line_no FROM verse_pick WHERE title='读报诗·其一' ORDER BY line_no"
    ).fetchall()
    assert [r[0] for r in rows] == [0, 1]
    # 新诗按 import 引擎规则生成 poem_id / verse_id，没有空正文
    bad = conn.execute(
        "SELECT COUNT(*) FROM verse v JOIN poem p ON p.id=v.poem_id "
        "WHERE p.author_simple='毛泽东' AND (v.normalized_simple='' OR v.line_no IS NULL)"
    ).fetchone()[0]
    assert bad == 0
    conn.close()
