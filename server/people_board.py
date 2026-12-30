"""首页「读人物」人物板：按知名度与评论数综合排序，带每位人物的总评论数。

- 人物池（按来源叠加，仅保留诗库确有作品、且不是「无名氏 / 诗经」这类非个人署名的）：
  1) 固定收录的 28 位名家（含毛泽东）；
  2) 教材与通行选本里的诗人（小学 / 中学 / 高中必背 + 唐诗三百首 / 宋词三百首 /
     元曲三百首与作者专题），让池子不止 89 位名篇作者；
  3) 用户订阅过的诗人（subscription.kind='poet'，所有用户口径合并）；
  4) 公开评论正文里明确提到的诗人（与评论归属同一套作者词表；私密树、隐藏评论、
     私密人物志划线不参与）。
- 知名度：公开名篇种子表（VerseIndex._FAMOUS_BY_AUTHOR）里的名篇数 + 教材必背
  入选篇数（毛泽东按 10 篇计），属库内可复核的静态数据。
- 评论数：与作者页「关于 X 诗词的评论」完全同口径——公开树节点 + 公开人物志
  划线评论（长文 / 共建作品 / 年谱小说素材），按正文提到的作者 / 引用诗句作者 /
  锚点诗作者归属，同评论者同正文去重。
- 综合排序：知名度归一化占 50%，评论数归一化占 50%，相加后从高到低；同分依次
  按评论数、知名度、人序稳定排序。
- 缓存：一次扫描全部公开评论为池内作者计数，结果按「库路径 + 签名」缓存，评论 /
  正文内容 / 订阅 / 作品可见性变化后自动失效，不依赖固定 TTL。
"""

from __future__ import annotations

import sqlite3
import threading

from scripts.poetry_search import VerseIndex, fold_key
from server.attribution import comment_attribution
from server.clues import build_context, extract_author_mentions
from server.collections import COLLECTION_DEFS, FEATURED_AUTHORS
from server.db import parse_verse_links
from server.profile_notes import fetch_note_rows, note_is_public, note_origin

# 固定收录名家（人序只作同分时的稳定次序，展示顺序由综合得分决定）。
BOARD_PEOPLE: list[str] = [
    "苏轼", "辛弃疾", "李白", "杜甫", "李清照", "白居易", "王维", "陆游", "屈原",
    "杜牧", "李商隐", "陶渊明", "曹操", "柳永", "李煜", "王勃", "范仲淹", "欧阳修",
    "岑参", "张若虚", "纳兰性德", "岳飞", "曹植", "谢灵运", "孟浩然", "王安石", "刘禹锡",
    "毛泽东",
]

# 名篇表未收、但须计入知名度的特例（毛泽东旧体诗词多为近现代名篇，不在古诗种子表）。
BOARD_EXTRA_FAME: dict[str, int] = {"毛泽东": 10}

# 教材必背诗单（贡献知名度）与三大选本（只贡献人物池，不重复加权）。
TEXTBOOK_COLLECTION_IDS = ("primary", "middle", "high")

# 非个人署名（诗单/选本里用作作者标签），不能当「人物」进池。
NON_PERSON_AUTHORS = frozenset({
    "无名氏", "佚名", "失名", "阙名", "无名", "无名氏作", "民歌",
    "诗经", "两汉乐府", "汉乐府", "乐府", "乐府诗集", "魏晋乐府", "南朝乐府",
})


def _collect_selection_names() -> tuple[list[str], dict[str, int]]:
    """教材 / 选本 / 作者专题的候补作者名，以及教材必背的原始入选篇数。"""
    names: list[str] = []
    textbook: dict[str, int] = {}
    for col in COLLECTION_DEFS:
        is_textbook = col.get("id") in TEXTBOOK_COLLECTION_IDS
        for author, _first in col.get("picks", []):
            name = str(author or "").strip()
            if not name:
                continue
            names.append(name)
            if is_textbook:
                textbook[name] = textbook.get(name, 0) + 1
    names.extend(FEATURED_AUTHORS)
    return names, textbook


_SELECTION_NAMES, _TEXTBOOK_PICKS = _collect_selection_names()

_CACHE: dict[tuple, list[dict]] = {}
_CACHE_LOCK = threading.Lock()


def _subscribed_authors(conn: sqlite3.Connection) -> list[str]:
    """所有用户订阅过的诗人（兼容 author: 前缀）。"""
    try:
        rows = conn.execute(
            "SELECT DISTINCT value FROM subscription WHERE kind = 'poet'"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    out: list[str] = []
    for (value,) in rows:
        name = str(value or "").strip()
        if name.startswith("author:"):
            name = name[len("author:"):].strip()
        if name:
            out.append(name)
    return out


def _mentioned_authors(conn: sqlite3.Connection, db_path: str) -> tuple[str, ...]:
    """公开评论正文里明确提到的诗人（私密树、隐藏评论、私密划线不参与）。"""
    ctx = build_context(db_path)
    found: set[str] = set()
    rows = conn.execute(
        "SELECT n.content FROM node n JOIN tree t ON t.id = n.tree_id "
        "WHERE t.visibility = 'public' AND n.status = 'visible'"
    ).fetchall()
    for row in rows:
        found.update(extract_author_mentions(row["content"] or "", ctx))
    for row in fetch_note_rows(conn):
        if note_is_public(row):
            found.update(extract_author_mentions(row["content"] or "", ctx))
    return tuple(sorted(found))


def _canon_pool(
    conn: sqlite3.Connection, index: VerseIndex, extra_raw: tuple[str, ...] | list[str] = ()
) -> list[dict]:
    """池内且诗库确有作者页的人：返回 [{author, dynasty, fame, order}]。"""
    textbook: dict[str, int] = {}
    for raw, count in _TEXTBOOK_PICKS.items():
        canonical = index.author_variants(raw)[0] or raw
        textbook[canonical] = textbook.get(canonical, 0) + count

    out: list[dict] = []
    seen: set[str] = set()
    for raw in [*BOARD_PEOPLE, *_SELECTION_NAMES, *extra_raw]:
        raw = str(raw or "").strip()
        if not raw:
            continue
        canonical = index.author_variants(raw)[0] or raw
        if canonical in seen or canonical in NON_PERSON_AUTHORS:
            continue
        row = conn.execute(
            "SELECT dynasty FROM poem WHERE author_simple = ? OR author = ? "
            "GROUP BY dynasty ORDER BY COUNT(*) DESC LIMIT 1",
            (canonical, raw),
        ).fetchone()
        if row is None:
            continue
        seen.add(canonical)
        fame = len(VerseIndex._FAMOUS_BY_AUTHOR.get(canonical, []))
        fame += textbook.get(canonical, 0) + BOARD_EXTRA_FAME.get(canonical, 0)
        out.append({
            "author": canonical,
            "dynasty": row["dynasty"] or "",
            "fame": fame,
            "order": len(out),
        })
    return out


def _comment_signature(conn: sqlite3.Connection) -> tuple:
    """数据签名：评论新增/删除/改可见性、正文长度、订阅或作品状态变化都会改变。"""
    row = conn.execute(
        """
        SELECT
          (SELECT COUNT(*) FROM node),
          (SELECT COALESCE(SUM(CASE WHEN status = 'visible' THEN 1 ELSE 0 END), 0) FROM node),
          (SELECT COALESCE(MAX(created_at), '') FROM node),
          (SELECT COALESCE(SUM(LENGTH(content)), 0) FROM node),
          (SELECT COALESCE(SUM(CASE WHEN visibility = 'public' THEN 1 ELSE 0 END), 0) FROM tree),
          (SELECT COUNT(*) FROM profile_note),
          (SELECT COALESCE(MAX(updated_at), '') FROM profile_note),
          (SELECT COALESCE(SUM(LENGTH(content)), 0) FROM profile_note),
          (SELECT COALESCE(MAX(updated_at), '') FROM profile_work),
          (SELECT COALESCE(MAX(deleted_at), '') FROM profile_work),
          (SELECT COUNT(*) FROM subscription),
          (SELECT COALESCE(MAX(created_at), '') FROM subscription)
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
        extra = [*_subscribed_authors(conn), *_mentioned_authors(conn, db_path)]
        pool = _canon_pool(conn, index, extra)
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
