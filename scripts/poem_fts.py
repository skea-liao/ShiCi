#!/usr/bin/env python3
"""整诗全文 FTS5 索引（trigram）。

解决的问题：verse 表按标点切句，「兴，」「百姓苦，」是两句，
单句检索无法命中「兴百姓苦」这类跨句组合。本模块把每首诗的
标题、作者、朝代、全诗繁转简并去标点后拼成整诗文本，建立 trigram
索引，支持任意子串（标点不敏感）模糊匹配，且可分别按字段检索。

查询串必须先 normalize（去标点 + 繁转简），因此「兴，百姓苦」与
「兴百姓苦」等价。索引是 poem 表的派生数据，可随时用 rebuild 重建；
缺失时检索层会优雅降级到原有单句检索，不影响基本功能。
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata

PUNCT = re.compile(r"[\s\u3000]")
KEEP = re.compile(r"[^\w\u4e00-\u9fff]", re.UNICODE)

FTS_TABLE = "poem_fts"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = PUNCT.sub("", text)
    return KEEP.sub("", text)


def fts_exists(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (FTS_TABLE,)
    ).fetchone()
    return row is not None


def create_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS {FTS_TABLE} USING fts5(
            poem_id UNINDEXED,
            title,
            author,
            dynasty,
            content,
            tokenize = 'trigram'
        )
        """
    )


def _full_row(title_s: str, author_s: str, dynasty_s: str, paragraphs: list[str]) -> tuple[str, str, str, str]:
    """返回 (title, author, dynasty, content)，均已去标点。content 为全诗连写。"""
    try:
        paras = paragraphs or []
    except Exception:
        paras = []
    content = normalize("".join(paras))
    return normalize(title_s), normalize(author_s), normalize(dynasty_s), content


def rebuild(conn: sqlite3.Connection, t2s=None, progress=print) -> int:
    """从 poem 表重建整诗 FTS5 索引。返回索引诗数。

    t2s: OpenCC('t2s') 实例；传入时先把标题/作者/朝代/正文转简体再 normalize。
    """
    conn.execute(f"DROP TABLE IF EXISTS {FTS_TABLE}")
    create_table(conn)

    def conv(s: str) -> str:
        return t2s.convert(s) if t2s else (s or "")

    conn.execute("PRAGMA temp_store=MEMORY")
    batch: list[tuple] = []
    count = 0
    for row in conn.execute(
        "SELECT id, dynasty, author, title, paragraphs, author_simple, title_simple FROM poem"
    ):
        pid, dynasty, author, title, paragraphs, author_simple, title_simple = row
        title_s = title_simple or conv(title)
        author_s = author_simple or conv(author)
        dynasty_s = conv(dynasty)
        # 正文原文多为繁体，统一转简再连写
        paras = json.loads(paragraphs) if paragraphs else []
        paras = [conv(p) for p in paras]
        t, a, d, c = _full_row(title_s, author_s, dynasty_s, paras)
        batch.append((pid, t, a, d, c))
        count += 1
        if len(batch) >= 5000:
            conn.executemany(
                f"INSERT INTO {FTS_TABLE}(poem_id, title, author, dynasty, content) VALUES (?,?,?,?,?)",
                batch,
            )
            batch.clear()
    if batch:
        conn.executemany(
            f"INSERT INTO {FTS_TABLE}(poem_id, title, author, dynasty, content) VALUES (?,?,?,?,?)",
            batch,
        )
    conn.commit()
    if progress:
        progress(f"整诗 FTS5 索引构建完成：{count} 首")
    return count


def build_cli() -> None:
    import argparse
    from pathlib import Path

    try:
        from opencc import OpenCC
    except ImportError:
        OpenCC = None

    parser = argparse.ArgumentParser(description="构建整诗全文 FTS5 索引")
    parser.add_argument(
        "--db", default=str(Path(__file__).resolve().parent.parent / "data" / "poetry.db")
    )
    args = parser.parse_args()
    conn = sqlite3.connect(args.db)
    t2s = OpenCC("t2s") if OpenCC else None
    try:
        rebuild(conn, t2s=t2s)
    finally:
        conn.close()


if __name__ == "__main__":
    build_cli()
