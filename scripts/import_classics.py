#!/usr/bin/env python3
"""把精选古文名篇（kind='wen'）导入 ShiCi 的 SQLite 库。

用法:
    python3 scripts/import_classics.py --out data/poetry.db

语料来自 scripts/classics_data.py（仓库内，精选教材/古文观止名篇）。
复用 import_poetry 的 stable_id / normalize / OpenCC 算法，与现库粒度一致：
  - 按标点切成短分句逐行入库（/verses/detect 靠 normalized_simple 整行精确匹配）
  - INSERT OR IGNORE 追加：不动一行已有数据，可重复执行（幂等）
  - 体裁标签（赋/记/说…）写入 rhythmic 字段，供前端区分展示

散文原文与诗词不同，不设置 fame（默认 0）；detect / 搜索的权威性由
poetry_search 内置 _AUTHOR_RANK（苏轼/欧阳修等名家优先）保证。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from scripts import import_poetry as base
from scripts.classics_data import CLASSICS, classic_paragraphs

try:
    from opencc import OpenCC
except ImportError:
    OpenCC = None

KIND = "wen"


def main() -> int:
    parser = argparse.ArgumentParser(description="导入精选古文到 SQLite")
    parser.add_argument("--out", default="data/poetry.db", help="输出 SQLite 路径")
    args = parser.parse_args()

    out = Path(args.out)
    if not out.exists():
        print(f"[error] 数据库不存在: {out}（请先导入诗词库）")
        return 1

    conn = sqlite3.connect(out)
    conn.executescript(base.SCHEMA)
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")

    t2s = OpenCC("t2s") if OpenCC else None
    added_poems = added_verses = skipped = 0

    for item in CLASSICS:
        title = item["title"].strip()
        dynasty = item["dynasty"].strip()
        author = item["author"].strip()
        genre = item.get("genre", "").strip()
        paragraphs = classic_paragraphs(item)
        if not paragraphs:
            continue

        author_simple = t2s.convert(author) if t2s else author
        title_simple = t2s.convert(title) if t2s else title
        # poem_id 加 KIND 前缀，确保与诗词同题（如「赤壁赋」）时主键不碰撞。
        poem_id = "wen_" + base.stable_id(
            dynasty, KIND, author, title, json.dumps(paragraphs, ensure_ascii=False)
        )

        cur = conn.execute(
            "INSERT OR IGNORE INTO poem "
            "(id,dynasty,kind,author,title,rhythmic,paragraphs,source_id,"
            "author_simple,title_simple,fame) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                poem_id, dynasty, KIND, author, title, genre,
                json.dumps(paragraphs, ensure_ascii=False), "classics",
                author_simple, title_simple, 0.0,
            ),
        )
        if cur.rowcount == 0:
            skipped += 1
            continue
        added_poems += 1

        verse_rows: list[tuple] = []
        for line_no, line in enumerate(paragraphs):
            norm = base.normalize(line)
            if not norm:
                continue
            content_simple = t2s.convert(line) if t2s else line
            # verse_id 同样加 wen_ 前缀，避免与诗词行碰撞。
            verse_rows.append((
                "wen_" + base.stable_id(dynasty, author, title, line_no, norm),
                poem_id, dynasty, KIND, author, title, line_no,
                line, norm, len(norm),
                content_simple,
                base.normalize(content_simple) if content_simple else "",
                0.0,
            ))
        conn.executemany(
            "INSERT OR IGNORE INTO verse "
            "(id,poem_id,dynasty,kind,author,title,line_no,content,normalized,"
            "char_len,content_simple,normalized_simple,fame) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            verse_rows,
        )
        added_verses += len(verse_rows)
        print(f"[ok] {genre}·{title}（{author}） {len(verse_rows)} 句")

    conn.commit()
    conn.executescript(base.INDEXES)  # 幂等，新行自动纳入索引
    conn.close()

    print(f"\n完成：新增 {added_poems} 篇 / {added_verses} 句，跳过 {skipped} 篇（已存在）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
