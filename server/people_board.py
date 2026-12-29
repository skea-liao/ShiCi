"""首页「读人物」人物板：按知名度与评论数综合排序，带每位人物的总评论数。

- 人物池：固定收录的 27 位名家（仅保留诗库确有作者页的人）。
- 知名度：该诗人在公开名篇种子表（VerseIndex._FAMOUS_BY_AUTHOR）中的名篇数，
  名篇越多越出名，属库内可复核的静态数据。
- 评论数：与作者页「关于 X 诗词的评论」完全同口径——公开树节点 + 公开人物志
  划线评论（长文 / 共建作品 / 年谱小说素材），按正文提到的作者 / 引用诗句作者 /
  锚点诗作者归属，同评论者同正文去重。
- 综合排序：知名度归一化占 50%，评论数归一化占 50%，相加后从高到低；同分依次
  按评论数、知名度、人序稳定排序。
- 缓存：一次扫描全部公开评论为池内作者计数，结果按「库路径 + 评论表签名」缓存，
  新增 / 编辑 / 隐藏评论或作品可见性变化后自动失效，不依赖固定 TTL。
"""

from __future__ import annotations

import sqlite3
import threading

from scripts.poetry_search import VerseIndex, fold_key
from server.attribution import comment_attribution
from server.clues import build_context
from server.db import parse_verse_links
from server.profile_notes import fetch_note_rows, note_is_public, note_origin

# 人物板固定人序：只作同分时的稳定次序，展示顺序由综合得分决定。
BOARD_PEOPLE: list[str] = [
    "苏轼", "辛弃疾", "李白", "杜甫", "李清照", "白居易", "王维", "陆游", "屈原",
    "杜牧", "李商隐", "陶渊明", "曹操", "柳永", "李煜", "王勃", "范仲淹", "欧阳修",
    "岑参", "张若虚", "纳兰性德", "岳飞", "曹植", "谢灵运", "孟浩然", "王安石", "刘禹锡",
]

_CACHE: dict[tuple, list[dict]] = {}
_CACHE_LOCK = threading.Lock()


def _canon_pool(conn: sqlite3.Connection, index: VerseIndex) -> list[dict]:
    """池内且诗库确有作者页的人：返回 [{author, dynasty, fame}]（保持固定人序）。"""
    out: list[dict] = []
    for order, name in enumerate(BOARD_PEOPLE):
        canonical, _variants = index.author_variants(name)
        if not canonical:
            continue
        row = conn.execute(
            "SELECT dynasty FROM poem WHERE author_simple = ? "
            "GROUP BY dynasty ORDER BY COUNT(*) DESC LIMIT 1",
            (canonical,),
        ).fetchone()
        if row is None:
            # 诗库作者名未必已转成 author_simple（夹具/旧库），退回原文匹配。
            row = conn.execute(
                "SELECT dynasty FROM poem WHERE author = ? "
                "GROUP BY dynasty ORDER BY COUNT(*) DESC LIMIT 1",
                (name,),
            ).fetchone()
        if row is None:
            continue
        out.append({
            "author": canonical,
            "dynasty": row["dynasty"] or "",
            "fame": len(VerseIndex._FAMOUS_BY_AUTHOR.get(canonical, [])),
            "order": order,
        })
    return out


def _comment_signature(conn: sqlite3.Connection) -> tuple:
    """评论表签名：任一评论新增/删除/改可见性或作品状态变化都会改变签名。"""
    row = conn.execute(
        """
        SELECT
          (SELECT COUNT(*) FROM node),
          (SELECT COALESCE(SUM(CASE WHEN status = 'visible' THEN 1 ELSE 0 END), 0) FROM node),
          (SELECT COALESCE(MAX(created_at), '') FROM node),
          (SELECT COALESCE(SUM(CASE WHEN visibility = 'public' THEN 1 ELSE 0 END), 0) FROM tree),
          (SELECT COUNT(*) FROM profile_note),
          (SELECT COALESCE(MAX(updated_at), '') FROM profile_note),
          (SELECT COALESCE(MAX(updated_at), '') FROM profile_work),
          (SELECT COALESCE(MAX(deleted_at), '') FROM profile_work)
        """
    ).fetchone()
    return tuple(row)


def _count_comments(
    conn: sqlite3.Connection, db_path: str, pool: list[dict]
) -> dict[str, int]:
    """一次扫描全部公开评论，按归属作者统计池内人物的总评论数。"""
    index = VerseIndex(db_path)
    try:
        canon_cache: dict[str, str] = {}

        def canon(name: str) -> str:
            raw = (name or "").strip()
            if not raw:
                return ""
            if raw not in canon_cache:
                canon_cache[raw] = index.author_variants(raw)[0] or raw
            return canon_cache[raw]

        wanted = {p["author"] for p in pool}
        if not wanted:
            return {}
        ctx = build_context(db_path)
        counts: dict[str, int] = {name: 0 for name in wanted}
        seen: dict[str, set[tuple[str, str]]] = {name: set() for name in wanted}

        node_rows = conn.execute(
            """
            SELECT n.id, n.author_id, n.content, n.verse_links,
                   t.root_verse_id,
                   rv.author AS root_author, rv.poem_id AS root_poem_id,
                   av.author AS anchor_author, av.poem_id AS anchor_poem_id
            FROM node n
            JOIN tree t ON t.id = n.tree_id
            JOIN verse rv ON rv.id = t.root_verse_id
            LEFT JOIN verse av ON av.id = n.anchor_verse_id
            WHERE t.visibility = 'public' AND n.status = 'visible'
            """
        ).fetchall()
        for row in node_rows:
            links = parse_verse_links(row)
            owners = comment_attribution(row, links, ctx, canon) & wanted
            if not owners:
                continue
            body = fold_key(row["content"] or "")
            author_id = row["author_id"] or ""
            for owner in owners:
                key = (author_id, body)
                if body and key in seen[owner]:
                    continue
                if body:
                    seen[owner].add(key)
                counts[owner] += 1

        for row in fetch_note_rows(conn):
            if not note_is_public(row):
                continue
            origin = note_origin(row)
            attribution_row = {
                "content": row["content"] or "",
                "anchor_author": "",
                "anchor_poem_id": "",
                "root_author": origin["profile_author"],
                "root_poem_id": "",
            }
            links = parse_verse_links(row)
            owners = comment_attribution(attribution_row, links, ctx, canon) & wanted
            if not owners:
                continue
            body = fold_key(row["content"] or "")
            author_id = row["author_id"] or ""
            for owner in owners:
                key = (author_id, body)
                if body and key in seen[owner]:
                    continue
                if body:
                    seen[owner].add(key)
                counts[owner] += 1
        return counts
    finally:
        index.close()


def board_people(conn: sqlite3.Connection, db_path: str) -> dict:
    """首页人物板：返回按综合分排序的人物与评论数（带缓存）。"""
    key = (db_path, _comment_signature(conn))
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
    if cached is not None:
        return {"items": [dict(item) for item in cached], "total": len(cached)}

    index = VerseIndex(db_path)
    try:
        pool = _canon_pool(conn, index)
    finally:
        index.close()
    if not pool:
        return {"items": [], "total": 0}
    counts = _count_comments(conn, db_path, pool)

    max_fame = max((p["fame"] for p in pool), default=0) or 1
    max_comments = max((counts.get(p["author"], 0) for p in pool), default=0) or 1
    for p in pool:
        count = counts.get(p["author"], 0)
        p["comment_count"] = count
        p["_score"] = 0.5 * (p["fame"] / max_fame) + 0.5 * (count / max_comments)
    pool.sort(
        key=lambda p: (
            -p["_score"],
            -p["comment_count"],
            -p["fame"],
            p["order"],
        )
    )
    items = [
        {
            "author": p["author"],
            "dynasty": p["dynasty"],
            "comment_count": p["comment_count"],
            "fame": p["fame"],
        }
        for p in pool
    ]
    with _CACHE_LOCK:
        if len(_CACHE) >= 16:
            _CACHE.clear()
        _CACHE[key] = items
    return {"items": [dict(item) for item in items], "total": len(items)}
