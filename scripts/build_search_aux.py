#!/usr/bin/env python3
"""搜索辅助索引：补齐 poem 检索索引 + 构建推荐句池 verse_pick（幂等，可重复执行）。

背景（v0.74.0 性能整改）：
- poem 表原先只有 idx_poem_author，`author_simple = ?`、`title_simple LIKE '前缀%'`、
  按朝代统计都会退化为 93 万行全表扫描（每次搜索约 0.2s）。
- suggest()/top_verses() 原先直接扫 verse 表 992 万行再按 fame 排序（1.1–1.6s）。
  fame 全为 0 时结果其实取决于扫表顺序，质量也不稳定；改从「名家推荐句池」
  verse_pick（名家诗作的前两行，约十万行）召回，既快又更常是名句。

用法：
    python3 scripts/build_search_aux.py --db data/poetry.db
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.poetry_search import AUTHOR_ALIAS_GROUPS  # noqa: E402

try:
    from opencc import OpenCC
except ImportError:  # pragma: no cover
    OpenCC = None

# 补充不在别名组、但教材/日常高频的诗人（与 _AUTHOR_RANK 口径一致）。
EXTRA_AUTHORS = [
    "王勃", "骆宾王", "卢照邻", "杨炯", "刘长卿", "韦应物", "曹操", "曹植",
    "谢灵运", "鲍照", "庾信", "李贺", "贾岛", "孟郊", "陈子昂", "张九龄",
    "王翰", "王湾", "崔颢", "张若虚", "岑参", "高适", "王之涣", "张养浩",
    "马致远", "关汉卿", "汤显祖", "毛泽东", "诗经", "曹操", "陶渊明",
    "杜牧", "李商隐", "温庭筠", "韦庄", "张继", "张志和", "柳宗元", "韩愈",
    "刘禹锡", "元稹", "白居易", "李白", "杜甫", "王维", "苏轼", "辛弃疾",
    "李清照", "陆游", "欧阳修", "王安石", "范仲淹", "晏殊", "晏几道",
    "岳飞", "文天祥", "杨万里", "范成大", "朱熹", "纳兰性德", "龚自珍",
    "郑燮", "蒲松龄", "曹雪芹", "李煜", "柳永", "秦观", "周邦彦", "姜夔",
    "黄庭坚", "吴文英", "贺知章", "孟浩然", "王昌龄", "高适", "岑参",
]

# poem 检索索引（与 scripts/import_poetry.py 的 INDEXES 保持一致）
POEM_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_poem_author_simple ON poem(author_simple);
CREATE INDEX IF NOT EXISTS idx_poem_title_simple ON poem(title_simple);
CREATE INDEX IF NOT EXISTS idx_poem_dynasty ON poem(dynasty);
"""


def pick_authors() -> list[str]:
    """名家集合（规范名，简体）：别名组组首 + 补充名单。"""
    names: list[str] = [group[0] for group in AUTHOR_ALIAS_GROUPS] + EXTRA_AUTHORS
    return sorted(set(names))


def build_indexes(conn: sqlite3.Connection) -> None:
    for stmt in POEM_INDEXES.strip().split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(stmt)
    conn.commit()


def build_verse_pick(conn: sqlite3.Connection, progress=print) -> int:
    """从 verse 重建 verse_pick：名家诗作的前两行（line_no<=1）。"""
    t2s = OpenCC("t2s") if OpenCC else None

    def simple(s: str) -> str:
        return t2s.convert(s) if t2s else (s or "")

    wanted = set(pick_authors())
    # 库内作者写法可能是繁体/字号，按简体归一筛选出等价写法
    variants = sorted({
        row[0] for row in conn.execute("SELECT DISTINCT author FROM poem")
        if row[0] and simple(row[0]) in wanted
    })
    conn.execute("DROP TABLE IF EXISTS verse_pick")
    conn.execute(
        """
        CREATE TABLE verse_pick (
            id                TEXT PRIMARY KEY,
            poem_id           TEXT NOT NULL,
            dynasty           TEXT NOT NULL,
            kind              TEXT NOT NULL DEFAULT '',
            author            TEXT NOT NULL,
            title             TEXT NOT NULL,
            line_no           INTEGER NOT NULL,
            content           TEXT NOT NULL,
            content_simple    TEXT NOT NULL DEFAULT '',
            normalized_simple TEXT NOT NULL DEFAULT '',
            fame              REAL NOT NULL DEFAULT 0
        )
        """
    )
    total = 0
    if variants:
        ph = ",".join("?" for _ in variants)
        rows = conn.execute(
            f"""
            SELECT id, poem_id, dynasty, kind, author, title, line_no, content,
                   content_simple, normalized_simple, fame
            FROM verse
            WHERE author IN ({ph}) AND line_no <= 1
              AND length(normalized_simple) BETWEEN 4 AND 30
            """,
            variants,
        )
        while True:
            batch = rows.fetchmany(5000)
            if not batch:
                break
            conn.executemany(
                "INSERT OR IGNORE INTO verse_pick VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                [tuple(r) for r in batch],
            )
            total += len(batch)
            if progress and total % 50000 < 5000:
                progress(f"verse_pick 已写入 {total} 行…")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_verse_pick_fame ON verse_pick(fame DESC, id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_verse_pick_norm ON verse_pick(normalized_simple)")
    conn.commit()
    if progress:
        progress(f"verse_pick 构建完成：{total} 行（名家 {len(variants)} 种署名写法）")
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description="搜索辅助索引：poem 索引 + 推荐句池")
    parser.add_argument("--db", default=str(ROOT / "data" / "poetry.db"))
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    try:
        start = time.time()
        build_indexes(conn)
        n = build_verse_pick(conn)
        # 顺便落盘作者归一映射缓存（服务冷启动直接读，免去 31k 作者建表耗时）
        from scripts.poetry_search import VerseIndex

        idx = VerseIndex(args.db)
        try:
            authors = len(idx._author_map())
        finally:
            idx.close()
        print(f"done in {time.time() - start:.1f}s, verse_pick={n}, author_map={authors}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
