"""共读：按诗聚合所有公共树上围绕同一首诗的读者评论（跨树、跨用户）。

正文保持策展不动，读者的解读以公共树节点的形式挂在诗句上；
本模块把一个 poem_id 下的这些节点聚到一起，形成「共读一首词」的视图。
只读、实时计算，不落库。
"""

from __future__ import annotations

import json
import sqlite3

from server.db import fetch_user, fetch_verse
from server.profile_notes import profile_note_readings


def _verse_links(row) -> list[dict]:
    try:
        raw = row["verse_links"]
    except (IndexError, KeyError):
        return []
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return data if isinstance(data, list) else []


def poem_readings(conn: sqlite3.Connection, poem_id: str, limit: int = 100) -> dict:
    """返回围绕某首诗的公共共读条目，按时间升序。

    关联判定（任一满足即算这首诗的共读）：
    - 节点 anchor_verse_id 属于该诗
    - 节点所属公共树的 root_verse_id 属于该诗
    - 节点 verse_links 中任一 verse_id 属于该诗

    可见性与公共视图一致：只取 visibility='public' 的树、status='visible' 的节点。
    """
    vids = [
        row[0]
        for row in conn.execute("SELECT id FROM verse WHERE poem_id = ?", (poem_id,))
    ]
    if not vids:
        return {"poem_id": poem_id, "total": 0, "participants": 0, "items": []}
    vid_set = set(vids)

    rows = conn.execute(
        """
        SELECT n.id, n.tree_id, n.author_id, n.anchor_verse_id, n.type,
               n.content, n.verse_links, n.created_at, t.root_verse_id
        FROM node n
        JOIN tree t ON t.id = n.tree_id
        WHERE t.visibility = 'public' AND n.status = 'visible'
        ORDER BY n.created_at, n.id
        """
    ).fetchall()

    anchor_cache: dict[str, dict] = {}
    user_cache: dict[str, dict] = {}
    items: list[dict] = []
    for row in rows:
        links = _verse_links(row)
        related = (
            row["anchor_verse_id"] in vid_set
            or row["root_verse_id"] in vid_set
            or any(link.get("verse_id") in vid_set for link in links)
        )
        if not related:
            continue
        aid = row["anchor_verse_id"] or row["root_verse_id"]
        if aid not in anchor_cache:
            verse = fetch_verse(conn, aid) if aid else None
            anchor_cache[aid] = {
                "verse_id": aid,
                "content": verse["content"] if verse else "",
                "title": verse["title"] if verse else "",
            }
        uid = row["author_id"]
        if uid not in user_cache:
            user = fetch_user(conn, uid)
            user_cache[uid] = {"id": uid, "nickname": user["nickname"] if user else "匿名"}
        items.append(
            {
                "node_id": row["id"],
                "tree_id": row["tree_id"],
                "author": user_cache[uid],
                "content": row["content"],
                "type": row["type"],
                "anchor": anchor_cache[aid],
                "created_at": row["created_at"],
            }
        )

    # 长文共建批注里若提到这首诗，也汇入共读池，两套体系同源。
    items.extend(profile_note_readings(conn, poem_id))
    items = items[:limit]
    return {
        "poem_id": poem_id,
        "total": len(items),
        "participants": len({item["author"]["id"] for item in items}),
        "items": items,
    }
