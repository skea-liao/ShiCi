"""名篇断句 / 标点修订脚本测试。"""

from __future__ import annotations

import json
import sqlite3

from scripts import import_poetry as base
from scripts.fix_poem_texts import apply_fixes
from scripts.poem_fts import create_table
from scripts.poem_text_fixes import POEM_TEXT_FIXES

OLD_PARAGRAPHS = [
    "大江东去，浪淘尽、千古风流人物。",
    "故垒西边人道是，三国周郎赤壁。",
    "乱石穿空，惊涛拍岸，卷起千堆雪。",
    "江山如画，一时多少豪杰。",
    "遥想公瑾当年，小乔初嫁了，雄姿英发。",
    "羽扇纶巾谈笑间，强虏灰飞烟灭。",
    "故国神游，多情应笑，我早生华发。",
    "人间如梦，一尊还酹江月。",
]


def _make_db(path):
    conn = sqlite3.connect(str(path))
    conn.executescript(base.SCHEMA)
    create_table(conn)
    conn.execute(
        """CREATE TABLE verse_pick (
            id TEXT PRIMARY KEY, poem_id TEXT NOT NULL, dynasty TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT '', author TEXT NOT NULL, title TEXT NOT NULL,
            line_no INTEGER NOT NULL, content TEXT NOT NULL,
            content_simple TEXT NOT NULL DEFAULT '',
            normalized_simple TEXT NOT NULL DEFAULT '',
            fame REAL NOT NULL DEFAULT 0
        )"""
    )
    conn.commit()
    return conn


def _seed(conn, fix, paragraphs):
    poem_id = fix["poem_id"]
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,rhythmic,paragraphs,"
        "source_id,author_simple,title_simple,fame) VALUES (?,?,?,?,?,?,?,'','苏轼','念奴娇',0)",
        (poem_id, "宋", "ci", "苏轼", "念奴娇", "念奴娇",
         json.dumps(list(paragraphs), ensure_ascii=False)),
    )
    verse_ids = []
    for line_no, line in enumerate(paragraphs):
        norm = base.normalize(line)
        vid = base.stable_id("宋", "苏轼", "念奴娇", line_no, norm)
        verse_ids.append(vid)
        conn.execute(
            """INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no,
                                  content, normalized, char_len, content_simple,
                                  normalized_simple, fame)
               VALUES (?, ?, '宋','ci','苏轼','念奴娇', ?, ?, ?, ?, ?, ?, 0)""",
            (vid, poem_id, line_no, line, norm, len(norm), line, norm),
        )
        if line_no <= 1:
            conn.execute(
                """INSERT INTO verse_pick (id, poem_id, dynasty, kind, author, title,
                                           line_no, content, content_simple, normalized_simple, fame)
                   VALUES (?, ?, '宋','ci','苏轼','念奴娇', ?, ?, ?, ?, 0)""",
                (vid, poem_id, line_no, line, line, norm),
            )
    conn.execute(
        "INSERT INTO poem_fts(poem_id, title, author, dynasty, content) VALUES (?,?,?,?,?)",
        (poem_id, "念奴娇", "苏轼", "宋", base.normalize("".join(paragraphs))),
    )
    conn.commit()
    return verse_ids


def test_fix_list_is_well_formed():
    assert POEM_TEXT_FIXES
    for fix in POEM_TEXT_FIXES:
        assert fix["poem_id"] and fix["author"] and fix["title"] and fix["first"]
        assert len(fix["paragraphs"]) >= 2
        assert fix["paragraphs"][0].startswith(fix["first"])
        for line in fix["paragraphs"]:
            assert line.strip()


def test_apply_fixes_repairs_niannujiao_text_and_keeps_verse_ids(tmp_path):
    db = tmp_path / "fix.db"
    conn = _make_db(db)
    fix = POEM_TEXT_FIXES[0]
    old_ids = _seed(conn, fix, OLD_PARAGRAPHS)
    conn.close()

    stats = apply_fixes(db, clear_cache=False, verbose=False)
    assert stats["changed"] == 1 and stats["skipped"] == 0 and stats["missing"] == 0
    assert stats["verses"] == len(OLD_PARAGRAPHS)

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT paragraphs FROM poem WHERE id = ?", (fix["poem_id"],)).fetchone()
    assert json.loads(row["paragraphs"]) == fix["paragraphs"]

    verses = conn.execute(
        "SELECT id, line_no, content, normalized FROM verse WHERE poem_id = ? ORDER BY line_no",
        (fix["poem_id"],),
    ).fetchall()
    assert len(verses) == len(fix["paragraphs"])
    # verse id 保持原来的，用户树 / 节点引用不断链
    assert [v["id"] for v in verses] == old_ids
    assert verses[1]["content"] == "故垒西边，人道是，三国周郎赤壁。"
    assert verses[5]["content"] == "羽扇纶巾，谈笑间，樯橹灰飞烟灭。"
    assert verses[6]["content"] == "故国神游，多情应笑我，早生华发。"
    assert verses[7]["content"] == "人生如梦，一尊还酹江月。"
    assert verses[5]["normalized"] == "羽扇纶巾谈笑间樯橹灰飞烟灭"

    # 整诗 FTS 已换成修订后的文本
    fts = conn.execute(
        "SELECT content FROM poem_fts WHERE poem_id = ?", (fix["poem_id"],)
    ).fetchone()["content"]
    assert "故垒西边人道是三国周郎赤壁" in fts
    assert "多情应笑我早生华发" in fts
    assert "人生如梦一尊还酹江月" in fts

    # verse_pick 前两句同步更新
    picks = conn.execute(
        "SELECT line_no, content FROM verse_pick WHERE poem_id = ? ORDER BY line_no",
        (fix["poem_id"],),
    ).fetchall()
    assert [p["content"] for p in picks] == fix["paragraphs"][:2]
    conn.close()

    # 幂等：再跑一次不改动
    again = apply_fixes(db, clear_cache=False, verbose=False)
    assert again["changed"] == 0 and again["skipped"] == 1


def test_apply_fixes_clears_derived_caches(tmp_path):
    db = tmp_path / "fix2.db"
    conn = _make_db(db)
    fix = POEM_TEXT_FIXES[0]
    _seed(conn, fix, OLD_PARAGRAPHS)
    conn.close()
    for suffix in (".authors.json", ".people_guide.json", ".counts.json"):
        (tmp_path / f"fix2.db{suffix}").write_text("{}", encoding="utf-8")

    stats = apply_fixes(db, clear_cache=True, verbose=False)
    assert stats["changed"] == 1
    assert stats["cached_removed"] == 3
    assert not (tmp_path / "fix2.db.authors.json").exists()


def test_apply_fixes_skips_when_poem_absent(tmp_path):
    db = tmp_path / "empty.db"
    conn = _make_db(db)
    conn.close()
    stats = apply_fixes(db, clear_cache=False, verbose=False)
    assert stats["changed"] == 0 and stats["missing"] == len(POEM_TEXT_FIXES)
