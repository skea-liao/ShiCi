#!/usr/bin/env python3
"""补录毛泽东诗词到现有诗库（增量、幂等）。

- 数据在 `scripts/mao_poems_data.py`（全网多源交叉比对后的补录清单）。
- 只做 INSERT：按「全诗归一化文本 / 首句前缀」与库内已有毛泽东诗词比对，
  已存在（或同首异题、整句/半句版本）直接跳过，不会产生重复记录。
- 同步维护派生索引：`poem_fts` 补插整诗 FTS 行；`verse_pick` 若存在则补插
  前两行（与 `scripts/build_search_aux.py` 的口径一致），不整表重建。
- 其它缓存（`*.authors.json` / `*.counts.json`）按库文件 mtime/size 自动失效。

用法：
    python scripts/import_mao_poems.py --db data/poetry.db --dry-run
    python scripts/import_mao_poems.py --db data/poetry.db
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import import_poetry as base  # noqa: E402
from scripts.import_poems import split_paragraphs  # noqa: E402
from scripts.mao_poems_data import MAO_POEMS  # noqa: E402

try:
    from opencc import OpenCC
except ImportError:  # pragma: no cover
    OpenCC = None

AUTHOR = "毛泽东"
DYNASTY = "近现代"
KIND = "shi"


def _norm(text: str, t2s) -> str:
    return base.normalize(t2s.convert(text) if t2s else (text or ""))


def plan_additions(conn: sqlite3.Connection, t2s) -> list[dict]:
    """返回待补录的条目（已跳过库内已有的毛泽东诗词）。

    去重口径与作者页 `_dedupe_first_rows` 一致：归一化全诗相同，或首句
    互为前缀（整句版 / 半句版、带题注版 / 无题注版）都视为同一首。
    """
    rows = conn.execute(
        "SELECT id, title, paragraphs FROM poem WHERE author_simple = ? OR author = ?",
        (AUTHOR, AUTHOR),
    ).fetchall()
    existing_full: set[str] = set()
    existing_first: set[str] = set()
    for row in rows:
        try:
            paras = json.loads(row["paragraphs"] or "[]")
        except (TypeError, ValueError):
            paras = []
        if not paras:
            continue
        existing_full.add(_norm("".join(str(p) for p in paras), t2s))
        existing_first.add(_norm(str(paras[0]), t2s))

    planned: list[dict] = []
    for item in MAO_POEMS:
        title = str(item["title"]).strip()
        paragraphs = split_paragraphs(str(item["content"]).strip())
        if not title or not paragraphs:
            continue
        full = _norm("".join(paragraphs), t2s)
        first = _norm(paragraphs[0], t2s)
        duplicate = full in existing_full or any(
            first.startswith(ef) or ef.startswith(first) for ef in existing_first if ef and first
        )
        if duplicate:
            continue
        existing_full.add(full)
        existing_first.add(first)
        planned.append({
            "title": title,
            "paragraphs": paragraphs,
            "content": str(item["content"]).strip(),
            "note": item.get("note", ""),
        })
    return planned


def import_mao_poems(db_path: str | Path, *, dry_run: bool = False, verbose: bool = True) -> dict:
    """把补录清单写入诗库，返回统计 {added, skipped, verses, poems_total}。"""
    db = Path(db_path)
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    t2s = OpenCC("t2s") if OpenCC else None
    t2s_conv = (lambda s: t2s.convert(s)) if t2s else (lambda s: s)
    try:
        planned = plan_additions(conn, t2s)
        stats = {
            "listed": len(MAO_POEMS),
            "added": 0,
            "skipped": len(MAO_POEMS) - len(planned),
            "verses": 0,
            "poems_total": conn.execute("SELECT COUNT(*) FROM poem").fetchone()[0],
            "items": [],
        }
        if not planned:
            return stats

        has_fts = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='poem_fts'"
        ).fetchone() is not None
        has_pick = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='verse_pick'"
        ).fetchone() is not None
        if has_fts:
            from scripts.poem_fts import _full_row  # noqa: PLC0415

        author_simple = t2s_conv(AUTHOR)
        dynasty_simple = t2s_conv(DYNASTY)
        for item in planned:
            title = item["title"]
            paragraphs = item["paragraphs"]
            title_simple = t2s_conv(title)
            poem_id = base.stable_id(
                DYNASTY, KIND, AUTHOR, title, json.dumps(paragraphs, ensure_ascii=False)
            )
            conn.execute(
                """INSERT OR IGNORE INTO poem
                   (id, dynasty, kind, author, title, rhythmic, paragraphs,
                    source_id, author_simple, title_simple, fame)
                   VALUES (?, ?, ?, ?, ?, '', ?, '', ?, ?, 0)""",
                (
                    poem_id, DYNASTY, KIND, AUTHOR, title,
                    json.dumps(paragraphs, ensure_ascii=False),
                    author_simple, title_simple,
                ),
            )
            line_count = 0
            for line_no, line in enumerate(paragraphs):
                norm = base.normalize(line)
                if not norm:
                    continue
                content_simple = t2s_conv(line)
                norm_simple = base.normalize(content_simple)
                verse_id = base.stable_id(DYNASTY, AUTHOR, title, line_no, norm)
                conn.execute(
                    """INSERT OR IGNORE INTO verse
                       (id, poem_id, dynasty, kind, author, title, line_no,
                        content, normalized, char_len, content_simple,
                        normalized_simple, fame)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                    (
                        verse_id, poem_id, DYNASTY, KIND, AUTHOR, title, line_no,
                        line, norm, len(norm), content_simple, norm_simple,
                    ),
                )
                line_count += 1
                if has_pick and line_no <= 1 and 4 <= len(norm_simple) <= 30:
                    conn.execute(
                        """INSERT OR IGNORE INTO verse_pick
                           (id, poem_id, dynasty, kind, author, title, line_no,
                            content, content_simple, normalized_simple, fame)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                        (
                            verse_id, poem_id, DYNASTY, KIND, AUTHOR, title, line_no,
                            line, content_simple, norm_simple,
                        ),
                    )
            if has_fts:
                t, a, d, c = _full_row(
                    title_simple,
                    author_simple,
                    dynasty_simple,
                    [t2s_conv(p) for p in paragraphs],
                )
                conn.execute("DELETE FROM poem_fts WHERE poem_id = ?", (poem_id,))
                conn.execute(
                    "INSERT INTO poem_fts(poem_id, title, author, dynasty, content) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (poem_id, t, a, d, c),
                )
            stats["added"] += 1
            stats["verses"] += line_count
            stats["items"].append({"title": title, "poem_id": poem_id, "lines": line_count})
            if verbose:
                print(f"  + {title}（{line_count} 句）{item['note']}")

        if dry_run:
            conn.rollback()
            stats["poems_total"] = conn.execute("SELECT COUNT(*) FROM poem").fetchone()[0]
            if verbose:
                print(f"[dry-run] 将补录 {stats['added']} 首（跳过已存在 {stats['skipped']} 首）")
        else:
            conn.commit()
            stats["poems_total"] = conn.execute("SELECT COUNT(*) FROM poem").fetchone()[0]
            if verbose:
                print(
                    f"[done] 新增 {stats['added']} 首 / {stats['verses']} 句；"
                    f"跳过已存在 {stats['skipped']} 首 -> {db}"
                )
        return stats
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="补录毛泽东诗词（增量、幂等）")
    parser.add_argument("--db", default=str(ROOT / "data" / "poetry.db"))
    parser.add_argument("--dry-run", action="store_true", help="只检查，不写库")
    args = parser.parse_args()
    stats = import_mao_poems(args.db, dry_run=args.dry_run)
    print(
        f"listed={stats['listed']} added={stats['added']} skipped={stats['skipped']} "
        f"verses={stats['verses']} poems_total={stats['poems_total']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
