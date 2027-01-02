"""星标收藏：作者 / 诗句 / 评论三类，幂等写入，只读聚合供「我的 - 收藏」展示。"""

from __future__ import annotations

import sqlite3
from typing import Literal

from server.errors import ApiError
from server.ids import new_id, now_iso

StarKind = Literal["author", "verse", "comment"]
KINDS = ("author", "verse", "comment")


def _check(kind: str, target_id: str) -> tuple[str, str]:
    if kind not in KINDS:
        raise ApiError("VALIDATION_ERROR", 400, "不支持的星标类型")
    target = str(target_id or "").strip()
    if not target or len(target) > 120:
        raise ApiError("VALIDATION_ERROR", 400, "星标对象无效")
    return kind, target


def star_ids(conn: sqlite3.Connection, user_id: str) -> dict:
    out: dict[str, list[str]] = {k: [] for k in KINDS}
    for row in conn.execute(
        "SELECT kind, target_id FROM star WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (user_id,),
    ):
        if row["kind"] in out:
            out[row["kind"]].append(row["target_id"])
    return out


def add_star(conn: sqlite3.Connection, user_id: str, kind: str, target_id: str) -> dict:
    kind, target = _check(kind, target_id)
    conn.execute(
        "INSERT OR IGNORE INTO star (id, user_id, kind, target_id, created_at) VALUES (?, ?, ?, ?, ?)",
        (new_id("str"), user_id, kind, target, now_iso()),
    )
    conn.commit()
    return {"ok": True, "starred": True, "kind": kind, "target_id": target}


def remove_star(conn: sqlite3.Connection, user_id: str, kind: str, target_id: str) -> dict:
    kind, target = _check(kind, target_id)
    conn.execute(
        "DELETE FROM star WHERE user_id = ? AND kind = ? AND target_id = ?",
        (user_id, kind, target),
    )
    conn.commit()
    return {"ok": True, "starred": False, "kind": kind, "target_id": target}


def _author_detail(conn: sqlite3.Connection, name: str) -> dict:
    row = conn.execute(
        "SELECT dynasty, COUNT(*) AS n FROM verse WHERE author = ? GROUP BY dynasty ORDER BY n DESC LIMIT 1",
        (name,),
    ).fetchone()
    return {
        "kind": "author",
        "target_id": name,
        "name": name,
        "dynasty": (row["dynasty"] or "") if row else "",
        "poem_count": int(row["n"]) if row else 0,
        "href": f"/author/{name}",
    }


def _verse_detail(conn: sqlite3.Connection, vid: str) -> dict:
    row = conn.execute(
        "SELECT id, title, author, dynasty, content FROM verse WHERE id = ?", (vid,)
    ).fetchone()
    if not row:
        return {
            "kind": "verse", "target_id": vid, "title": "", "author": "",
            "dynasty": "", "first_line": "", "missing": True,
        }
    return {
        "kind": "verse",
        "target_id": vid,
        "title": row["title"] or "",
        "author": row["author"] or "",
        "dynasty": row["dynasty"] or "",
        "first_line": row["content"] or "",
    }


def _comment_detail(conn: sqlite3.Connection, nid: str) -> dict:
    row = conn.execute(
        """SELECT n.id, n.tree_id, n.author_id, n.content, n.created_at, n.verse_links,
                  u.nickname, v.title AS verse_title, t.root_verse_id
           FROM node n
           LEFT JOIN user u ON u.id = n.author_id
           LEFT JOIN tree t ON t.id = n.tree_id
           LEFT JOIN verse v ON v.id = t.root_verse_id
           WHERE n.id = ?""",
        (nid,),
    ).fetchone()
    if not row:
        return {
            "kind": "comment", "target_id": nid, "content": "",
            "author": "", "tree_id": "", "missing": True,
        }
    return {
        "kind": "comment",
        "target_id": nid,
        "tree_id": row["tree_id"] or "",
        "author": row["nickname"] or "匿名",
        "content": row["content"] or "",
        "created_at": row["created_at"] or "",
        "verse_title": row["verse_title"] or "",
        "verse_id": row["root_verse_id"] or "",
        "href": f"/tree/{row['tree_id']}?focus={nid}&from=discover",
    }


def my_stars(conn: sqlite3.Connection, user_id: str) -> dict:
    """我的收藏：按加星时间倒序，作者 / 诗句 / 评论各带展示摘要。"""
    rows = conn.execute(
        "SELECT kind, target_id, created_at FROM star "
        "WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (user_id,),
    ).fetchall()
    items = []
    for row in rows:
        kind, target = row["kind"], row["target_id"]
        if kind == "author":
            detail = _author_detail(conn, target)
        elif kind == "verse":
            detail = _verse_detail(conn, target)
        else:
            detail = _comment_detail(conn, target)
        detail["starred_at"] = row["created_at"]
        items.append(detail)
    return {"items": items}
