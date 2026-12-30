#!/usr/bin/env python3
"""按修订清单修正线上诗库里的断句 / 标点 / 异文（增量、幂等）。

- 修订清单见 `scripts/poem_text_fixes.py`（诗库原文来自 chinese-poetry，个别名篇
  的断句、标点有误，这里按通行教材本逐条订正）。
- 只做 UPDATE / 局部 DELETE+INSERT，不动诗库其它记录：
  * `poem.paragraphs` 改为修订后的整组段落；
  * 同 line_no 的 `verse` 行更新 content / normalized / 简体字段，**保留原 verse id**
    （id 由「朝代+作者+题名+行号+归一化句」生成，这里不重算，避免用户树、节点、
    长文引用的 `v:<id>` 断链）；段落变多则补行、变少则删行（有引用时不删）；
  * 若该诗在 `verse_pick` 有行，同步更新对应行的句子内容；
  * 重建该诗 `poem_fts` 整诗索引行（标题、作者、朝代、正文简体连写）；
  * 删除派生缓存文件（`<db>.authors.json` 等），服务重启后按需重建。
- 已修订的条目再次执行直接跳过，可反复运行。

用法：
    python scripts/fix_poem_texts.py --db data/poetry.db --dry-run
    python scripts/fix_poem_texts.py --db data/poetry.db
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
from scripts.poem_fts import _full_row, fts_exists  # noqa: E402
from scripts.poem_text_fixes import POEM_TEXT_FIXES  # noqa: E402

try:
    from opencc import OpenCC
except ImportError:  # pragma: no cover
    OpenCC = None

CACHE_SUFFIXES = (
    ".authors.json",
    ".counts.json",
    ".people_guide.json",
    ".imagery.json",
    ".collections.json",
)


def _find_poem(conn: sqlite3.Connection, fix: dict) -> sqlite3.Row | None:
    """按 poem_id 定位并校验作者与首段前缀；找不到时退回按作者+首段前缀匹配。"""
    row = conn.execute(
        "SELECT id, dynasty, kind, author, title, rhythmic, paragraphs, "
        "author_simple, title_simple, fame FROM poem WHERE id = ?",
        (str(fix["poem_id"]),),
    ).fetchone()
    if row is not None and _matches(row, fix):
        return row
    rows = conn.execute(
        "SELECT id, dynasty, kind, author, title, rhythmic, paragraphs, "
        "author_simple, title_simple, fame FROM poem "
        "WHERE author = ? OR author_simple = ?",
        (fix["author"], fix["author"]),
    ).fetchall()
    for candidate in rows:
        if _matches(candidate, fix):
            return candidate
    return None


def _matches(row: sqlite3.Row, fix: dict) -> bool:
    if str(row["author"]) != str(fix["author"]):
        return False
    try:
        paras = json.loads(row["paragraphs"] or "[]")
    except (TypeError, ValueError):
        return False
    if not paras:
        return False
    return str(paras[0]).startswith(str(fix["first"]))


def _is_referenced(conn: sqlite3.Connection, verse_id: str) -> bool:
    """树根或节点锚点是否引用了这句诗（有引用则删句要谨慎）。"""
    for table, column in (("tree", "root_verse_id"), ("node", "anchor_verse_id")):
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            continue
        hit = conn.execute(
            f"SELECT 1 FROM {table} WHERE {column} = ? LIMIT 1", (verse_id,)
        ).fetchone()
        if hit:
            return True
    return False


def apply_fixes(
    db_path: str | Path,
    *,
    dry_run: bool = False,
    clear_cache: bool = True,
    verbose: bool = True,
) -> dict:
    """执行修订清单，返回统计 {listed, changed, skipped, missing, verses, cached_removed}。"""
    db = Path(db_path)
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    t2s = OpenCC("t2s") if OpenCC else None
    conv = (lambda s: t2s.convert(s)) if t2s else (lambda s: s)
    has_fts = fts_exists(conn)
    has_pick = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='verse_pick'"
    ).fetchone() is not None

    stats = {
        "listed": len(POEM_TEXT_FIXES),
        "changed": 0,
        "skipped": 0,
        "missing": 0,
        "verses": 0,
        "items": [],
        "cached_removed": 0,
    }
    try:
        for fix in POEM_TEXT_FIXES:
            row = _find_poem(conn, fix)
            if row is None:
                stats["missing"] += 1
                if verbose:
                    print(f"  ! 未找到：{fix['author']}《{fix['title']}》（{fix['poem_id']}）")
                continue
            target = [str(p) for p in fix["paragraphs"]]
            try:
                current = json.loads(row["paragraphs"] or "[]")
            except (TypeError, ValueError):
                current = []
            if [str(p) for p in current] == target:
                stats["skipped"] += 1
                if verbose:
                    print(f"  = 已是最新：{fix['author']}《{fix['title']}》")
                continue

            poem_id = str(row["id"])
            dynasty, author, title = str(row["dynasty"]), str(row["author"]), str(row["title"])
            conn.execute(
                "UPDATE poem SET paragraphs = ? WHERE id = ?",
                (json.dumps(target, ensure_ascii=False), poem_id),
            )

            existing = {
                int(v["line_no"]): v
                for v in conn.execute(
                    "SELECT * FROM verse WHERE poem_id = ? ORDER BY line_no", (poem_id,)
                ).fetchall()
            }
            touched = 0
            for line_no, line in enumerate(target):
                content = line.strip()
                norm = base.normalize(content)
                if not norm:
                    continue
                content_simple = conv(content)
                norm_simple = base.normalize(content_simple)
                old = existing.get(line_no)
                if old is not None:
                    # 保留原 id：同一句只改断句标点/异文时引用不断链
                    conn.execute(
                        "UPDATE verse SET content = ?, normalized = ?, char_len = ?, "
                        "content_simple = ?, normalized_simple = ? WHERE id = ?",
                        (content, norm, len(norm), content_simple, norm_simple, old["id"]),
                    )
                    vid = str(old["id"])
                else:
                    vid = base.stable_id(dynasty, author, title, line_no, norm)
                    conn.execute(
                        """INSERT OR IGNORE INTO verse
                           (id, poem_id, dynasty, kind, author, title, line_no,
                            content, normalized, char_len, content_simple,
                            normalized_simple, fame)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                        (vid, poem_id, dynasty, str(row["kind"]), author, title,
                         line_no, content, norm, len(norm), content_simple, norm_simple),
                    )
                touched += 1
                if has_pick:
                    conn.execute(
                        "UPDATE verse_pick SET content = ?, content_simple = ?, "
                        "normalized_simple = ? WHERE poem_id = ? AND line_no = ?",
                        (content, content_simple, norm_simple, poem_id, line_no),
                    )

            for line_no, old in sorted(existing.items()):
                if line_no < len(target):
                    continue
                if _is_referenced(conn, str(old["id"])):
                    if verbose:
                        print(f"  ! 保留被引用的多余句：{old['content']}")
                    continue
                conn.execute("DELETE FROM verse WHERE id = ?", (old["id"],))
                if has_pick:
                    conn.execute(
                        "DELETE FROM verse_pick WHERE poem_id = ? AND line_no = ?",
                        (poem_id, line_no),
                    )

            if has_fts:
                t, a, d, c = _full_row(
                    str(row["title_simple"] or conv(title)),
                    str(row["author_simple"] or conv(author)),
                    conv(dynasty),
                    [conv(p) for p in target],
                )
                conn.execute("DELETE FROM poem_fts WHERE poem_id = ?", (poem_id,))
                conn.execute(
                    "INSERT INTO poem_fts(poem_id, title, author, dynasty, content) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (poem_id, t, a, d, c),
                )

            stats["changed"] += 1
            stats["verses"] += touched
            stats["items"].append({
                "poem_id": poem_id,
                "title": title,
                "author": author,
                "lines": touched,
                "note": fix.get("note", ""),
            })
            if verbose:
                print(f"  ✓ {author}《{title}》{len(current)}→{len(target)} 段（{fix.get('note', '')}）")

        if dry_run:
            conn.rollback()
            if verbose:
                print(f"[dry-run] 将修订 {stats['changed']} 首 / 跳过 {stats['skipped']} 首 / 未找到 {stats['missing']} 首")
            return stats

        conn.commit()
    finally:
        conn.close()

    if clear_cache and stats["changed"]:
        for suffix in CACHE_SUFFIXES:
            path = Path(str(db) + suffix)
            if path.exists():
                try:
                    path.unlink()
                    stats["cached_removed"] += 1
                except OSError:
                    pass
    if verbose:
        print(
            f"[done] 修订 {stats['changed']} 首（{stats['verses']} 句）/ 跳过 {stats['skipped']} 首"
            f" / 未找到 {stats['missing']} 首；清缓存 {stats['cached_removed']} 个 -> {db}"
        )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="修正诗库断句 / 标点 / 异文（增量、幂等）")
    parser.add_argument("--db", default=str(ROOT / "data" / "poetry.db"))
    parser.add_argument("--dry-run", action="store_true", help="只检查，不写库")
    parser.add_argument("--keep-cache", action="store_true", help="不清理派生缓存文件")
    args = parser.parse_args()
    apply_fixes(args.db, dry_run=args.dry_run, clear_cache=not args.keep_cache)
    return 0


if __name__ == "__main__":
    sys.exit(main())
