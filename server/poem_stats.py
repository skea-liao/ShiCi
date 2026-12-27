"""诗作卡片上的两个轻状态：这首诗有多少条评论 + 我是否评过/提到过。

- 评论数（comment_count）：公共树下可见评论里，涉及这首诗的评论条数。
  一首「被涉及」= 评论挂靠树的根诗 / 评论锚定的诗句 / 评论正文关联引用的诗句。
  同一评论涉及同一首诗多句只算一条；同一评论者相同正文（被复制到多棵树的副本）
  去重，与作者页评论去重口径一致。
- 我的状态（my_comment）：当前登录用户写过的评论涉及这首诗（含我自己私密树里的
  评论，但不计入公开的 comment_count）。

匿名访客只拿到评论数，my_comment 恒为 False。
"""

from __future__ import annotations

import json
import sqlite3

from scripts.poetry_search import fold_key
from server.clues import extract_clues_from_path
from server.db import fetch_user, fetch_verse
from server.trees import _db_path_of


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
        try:
            links = json.loads(row["verse_links"] or "[]")
        except (ValueError, TypeError):
            links = []
        if not isinstance(links, list):
            links = []
        pids: set[str] = set()
        if row["root_poem_id"]:
            pids.add(row["root_poem_id"])
        if row["anchor_poem_id"]:
            pids.add(row["anchor_poem_id"])
        for link in links:
            if not isinstance(link, dict):
                continue
            pid = str(link.get("poem_id") or "").strip()
            if not pid and link.get("verse_id"):
                pid = poem_of_verse(str(link["verse_id"]))
            if pid:
                pids.add(pid)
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
    """公共树下涉及某首诗的全部可见评论（与 comment_count 同口径）。

    涉及 = 评论挂靠树的根诗 / 评论锚定的诗句 / 评论正文关联引用的诗句。
    同一评论者相同正文（简繁/标点归一）的复制副本只保留一条；按时间倒序。
    每条带评论者、正文、关联诗句与挂靠树，前端直接显示文字并可点进树定位。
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

    seen: set[tuple[str, str]] = set()
    items: list[dict] = []
    for row in rows:
        try:
            links = json.loads(row["verse_links"] or "[]")
        except (ValueError, TypeError):
            links = []
        if not isinstance(links, list):
            links = []
        pids: set[str] = set()
        if row["root_poem_id"]:
            pids.add(row["root_poem_id"])
        if row["anchor_poem_id"]:
            pids.add(row["anchor_poem_id"])
        for link in links:
            if not isinstance(link, dict):
                continue
            pid = str(link.get("poem_id") or "").strip()
            if not pid and link.get("verse_id"):
                pid = poem_of_verse(str(link["verse_id"]))
            if pid:
                pids.add(pid)
        if poem_id not in pids:
            continue
        body = fold_key(row["content"] or "")
        if body:
            key = (row["author_id"] or "", body)
            if key in seen:
                continue
            seen.add(key)
        user = fetch_user(conn, row["author_id"])
        verse = fetch_verse(conn, row["root_verse_id"]) or {}
        items.append(
            {
                "node_id": row["id"],
                "tree_id": row["tree_id"],
                "content": row["content"] or "",
                "verse_links": links,
                "clues": extract_clues_from_path(row["content"] or "", _db_path_of(conn)),
                "author": user["nickname"] if user else "匿名",
                "created_at": row["created_at"],
                "root": {
                    "verse_id": row["root_verse_id"],
                    "title": verse.get("title", ""),
                    "author": verse.get("author", ""),
                    "content": verse.get("content", ""),
                    "paragraphs": verse.get("paragraphs", []),
                },
            }
        )
    total = len(items)
    return total, items[offset: offset + limit]
