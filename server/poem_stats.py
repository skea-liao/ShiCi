"""诗作卡片上的两个轻状态：这首诗有多少条评论 + 我是否评过/提到过。

- 评论数（comment_count）：公共可见评论里，涉及这首诗的评论条数。
  一首「被涉及」= 评论挂靠树的根诗 / 评论锚定的诗句 / 评论正文关联引用的诗句；
  评论来源包含公共树节点，以及人物志长文、共建作品、年谱/小说素材的公开划线评论
  （私密作品与回收站里的作品评论不计入，本人私密评论只影响自己的 my_comment）。
  同一评论涉及同一首诗多句只算一条；同一评论者相同正文（被复制到多棵树的副本）
  去重，与作者页评论去重口径一致。
- 我的状态（my_comment）：当前登录用户写过的评论涉及这首诗（含自己私密树里的
  评论与自己私密作品里的评论，但不计入公开的 comment_count）。

匿名访客只拿到评论数，my_comment 恒为 False。
"""

from __future__ import annotations

import sqlite3

from scripts.poetry_search import fold_key
from server.clues import extract_clues_from_path
from server.db import fetch_user, fetch_verse, parse_verse_links
from server.profile_notes import (
    fetch_note_rows,
    note_is_private_own,
    note_is_public,
    note_origin,
)
from server.trees import _db_path_of


def _poem_ids_for_links(links, poem_of_verse) -> set[str]:
    """评论 verse_links 命中的 poem_id 集合（缺 poem_id 时按 verse_id 反查）。"""
    pids: set[str] = set()
    for link in links or []:
        if not isinstance(link, dict):
            continue
        pid = str(link.get("poem_id") or "").strip()
        if not pid and link.get("verse_id"):
            pid = poem_of_verse(str(link["verse_id"]))
        if pid:
            pids.add(pid)
    return pids


def compute_poem_stats(
    conn: sqlite3.Connection, viewer_id: str | None = None
) -> dict[str, dict]:
    """扫描全部可见评论，返回 {poem_id: {"count": 公开评论条数, "mine": 我是否涉及}}。"""
    rows = conn.execute(
        """
        SELECT n.author_id, n.content, n.verse_links, t.visibility,
               rv.poem_id AS root_poem_id,
               av.poem_id AS anchor_poem_id
        FROM node n
        JOIN tree t ON t.id = n.tree_id
        JOIN verse rv ON rv.id = t.root_verse_id
        LEFT JOIN verse av ON av.id = n.anchor_verse_id
        WHERE n.status = 'visible'
        """
    ).fetchall()
    stats: dict[str, dict] = {}
    verse_poem_cache: dict[str, str] = {}
    seen: set[tuple[str, str, str]] = set()

    def poem_of_verse(vid: str) -> str:
        if vid not in verse_poem_cache:
            r = conn.execute("SELECT poem_id FROM verse WHERE id = ?", (vid,)).fetchone()
            verse_poem_cache[vid] = (r["poem_id"] or "") if r else ""
        return verse_poem_cache[vid]

    for row in rows:
        links = parse_verse_links(row)
        pids: set[str] = set()
        if row["root_poem_id"]:
            pids.add(row["root_poem_id"])
        if row["anchor_poem_id"]:
            pids.add(row["anchor_poem_id"])
        pids.update(_poem_ids_for_links(links, poem_of_verse))
        if not pids:
            continue
        public = row["visibility"] == "public"
        mine = bool(viewer_id) and row["author_id"] == viewer_id
        if not public and not mine:
            continue
        body = fold_key(row["content"] or "")
        for pid in pids:
            entry = stats.setdefault(pid, {"count": 0, "mine": False})
            if mine:
                entry["mine"] = True
            if public:
                key = (row["author_id"] or "", body, pid)
                if key not in seen:
                    seen.add(key)
                    entry["count"] += 1

    # 人物志划线评论：公开长文 / 作品 / 素材评论计入公开数；私密作品仅本人可见「已遇」。
    for row in fetch_note_rows(conn):
        public = note_is_public(row)
        mine_private = note_is_private_own(row, viewer_id)
        if not public and not mine_private:
            continue
        pids = _poem_ids_for_links(parse_verse_links(row), poem_of_verse)
        if not pids:
            continue
        mine = bool(viewer_id) and row["author_id"] == viewer_id and (public or mine_private)
        body = fold_key(row["content"] or "")
        for pid in pids:
            entry = stats.setdefault(pid, {"count": 0, "mine": False})
            if mine:
                entry["mine"] = True
            if public:
                key = (row["author_id"] or "", body, pid)
                if key not in seen:
                    seen.add(key)
                    entry["count"] += 1
    return stats


def attach_poem_stats(
    conn: sqlite3.Connection,
    items: list[dict] | None,
    viewer_id: str | None = None,
) -> list[dict]:
    """给诗作列表项补上 comment_count（公开评论数）与 my_comment（我是否涉及）。"""
    items = list(items or [])
    if not any(isinstance(it, dict) and it.get("poem_id") for it in items):
        return items
    stats = compute_poem_stats(conn, viewer_id)
    for it in items:
        if not isinstance(it, dict):
            continue
        st = stats.get(str(it.get("poem_id") or ""))
        it["comment_count"] = int(st["count"]) if st else 0
        it["my_comment"] = bool(st and st["mine"])
    return items


def comments_for_poem(
    conn: sqlite3.Connection,
    poem_id: str,
    offset: int = 0,
    limit: int = 20,
) -> tuple[int, list[dict]]:
    """某个 poem_id 的全部公开评论（与 comment_count 同口径），按时间倒序。

    涉及 = 评论挂靠树的根诗 / 评论锚定的诗句 / 评论正文关联引用的诗句。
    来源包含公共树下可见节点，以及人物志公开长文、公开共建作品、年谱/小说素材的
    划线评论（私密作品与回收站里的作品排除）。同一评论者相同正文（简繁/标点归一）
    只保留一条。每条带来源字段：树评论可点进树定位，人物志评论可点回原资料并打开
    对应划线评论弹层。
    """
    rows = conn.execute(
        """
        SELECT n.id, n.tree_id, n.author_id, n.content, n.verse_links,
               n.created_at, t.root_verse_id,
               rv.poem_id AS root_poem_id,
               av.poem_id AS anchor_poem_id
        FROM node n
        JOIN tree t ON t.id = n.tree_id
        JOIN verse rv ON rv.id = t.root_verse_id
        LEFT JOIN verse av ON av.id = n.anchor_verse_id
        WHERE n.status = 'visible' AND t.visibility = 'public'
        ORDER BY n.created_at DESC, n.id DESC
        """
    ).fetchall()
    verse_poem_cache: dict[str, str] = {}

    def poem_of_verse(vid: str) -> str:
        if vid not in verse_poem_cache:
            r = conn.execute("SELECT poem_id FROM verse WHERE id = ?", (vid,)).fetchone()
            verse_poem_cache[vid] = (r["poem_id"] or "") if r else ""
        return verse_poem_cache[vid]

    db_file = _db_path_of(conn)
    candidates: list[dict] = []
    for row in rows:
        links = parse_verse_links(row)
        pids: set[str] = set()
        if row["root_poem_id"]:
            pids.add(row["root_poem_id"])
        if row["anchor_poem_id"]:
            pids.add(row["anchor_poem_id"])
        pids.update(_poem_ids_for_links(links, poem_of_verse))
        if poem_id not in pids:
            continue
        user = fetch_user(conn, row["author_id"])
        verse = fetch_verse(conn, row["root_verse_id"]) or {}
        candidates.append(
            {
                "created": row["created_at"] or "",
                "id": row["id"] or "",
                "author_id": row["author_id"] or "",
                "body": fold_key(row["content"] or ""),
                "item": {
                    "source": "tree",
                    "node_id": row["id"],
                    "tree_id": row["tree_id"],
                    "content": row["content"] or "",
                    "verse_links": links,
                    "clues": extract_clues_from_path(row["content"] or "", db_file),
                    "author": user["nickname"] if user else "匿名",
                    "created_at": row["created_at"],
                    "root": {
                        "verse_id": row["root_verse_id"],
                        "title": verse.get("title", ""),
                        "author": verse.get("author", ""),
                        "content": verse.get("content", ""),
                        "paragraphs": verse.get("paragraphs", []),
                    },
                },
            }
        )

    for row in fetch_note_rows(conn):
        if not note_is_public(row):
            continue
        links = parse_verse_links(row)
        pids = _poem_ids_for_links(links, poem_of_verse)
        if poem_id not in pids:
            continue
        origin = note_origin(row)
        user = fetch_user(conn, row["author_id"])
        candidates.append(
            {
                "created": row["created_at"] or "",
                "id": row["id"] or "",
                "author_id": row["author_id"] or "",
                "body": fold_key(row["content"] or ""),
                "item": {
                    "source": "profile",
                    "note_id": row["id"],
                    "parent_id": row["parent_id"] or "",
                    "profile_id": row["profile_id"] or "",
                    "profile_author": origin["profile_author"],
                    "source_kind": origin["source_kind"],
                    "source_title": origin["source_title"],
                    "material_key": origin["material_key"],
                    "work_id": row["work_id"] or "",
                    "anchor_key": row["anchor_key"] or "",
                    "content": row["content"] or "",
                    "verse_links": links,
                    "clues": extract_clues_from_path(row["content"] or "", db_file),
                    "author": user["nickname"] if user else "匿名",
                    "created_at": row["created_at"],
                    "root": {
                        "verse_id": "",
                        "title": "",
                        "author": "",
                        "content": "",
                        "paragraphs": [],
                    },
                },
            }
        )

    candidates.sort(key=lambda c: (c["created"], c["id"]), reverse=True)
    items: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for cand in candidates:
        body = cand["body"]
        if body:
            key = (cand["author_id"], body)
            if key in seen:
                continue
            seen.add(key)
        items.append(cand["item"])
    total = len(items)
    return total, items[offset: offset + limit]
