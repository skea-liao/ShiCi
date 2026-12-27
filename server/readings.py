"""共读：按诗聚合所有公共树上围绕同一首诗的读者评论（跨树、跨用户）。

正文保持策展不动，读者的解读以公共树节点的形式挂在诗句上；
本模块把一个 poem_id 下的这些节点聚到一起，形成「共读一首词」的视图。
只读、实时计算，不落库。
"""

from __future__ import annotations

import sqlite3

from server.clues import extract_clues_from_path
from server.db import fetch_user, fetch_verse, parse_verse_links
from server.profile_notes import profile_note_readings
from server.trees import _db_path_of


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
        links = parse_verse_links(row)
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
                "verse_links": links,
                "clues": extract_clues_from_path(row["content"], _db_path_of(conn)),
                "type": row["type"],
                "anchor": anchor_cache[aid],
                "created_at": row["created_at"],
            }
        )

    # 长文共建批注里若提到这首诗，也汇入共读池，两套体系同源。
    items.extend(profile_note_readings(conn, poem_id, vids=vid_set))
    total = len(items)
    participants = len({item["author"]["id"] for item in items})
    items = items[:limit]
    return {
        "poem_id": poem_id,
        "total": total,
        "participants": participants,
        "items": items,
    }


def reading_counts(conn: sqlite3.Connection, poem_ids: list[str]) -> dict[str, dict]:
    """批量统计若干首诗各自的共读条数与参与人数。

    与 poem_readings 同口径（公开可见的树节点 + 命中该诗的长文批注），
    一次查表算出全部诗，替代长文页对每张引诗卡各调一次 poem_readings
    的 N+1 全表扫描。
    """
    ids = [pid for pid in dict.fromkeys(poem_ids) if pid]
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    vid_to_poem = {
        row[0]: row[1]
        for row in conn.execute(
            f"SELECT id, poem_id FROM verse WHERE poem_id IN ({placeholders})", ids
        )
    }
    total = {pid: 0 for pid in ids}
    authors: dict[str, set[str]] = {pid: set() for pid in ids}
    if not vid_to_poem:
        return {pid: {"total": 0, "participants": 0} for pid in ids}

    rows = conn.execute(
        """
        SELECT n.author_id, n.anchor_verse_id, n.verse_links, t.root_verse_id
        FROM node n
        JOIN tree t ON t.id = n.tree_id
        WHERE t.visibility = 'public' AND n.status = 'visible'
        """
    ).fetchall()
    for row in rows:
        hits = set()
        for vid in (row["anchor_verse_id"], row["root_verse_id"]):
            if vid in vid_to_poem:
                hits.add(vid_to_poem[vid])
        for link in parse_verse_links(row):
            vid = link.get("verse_id")
            if vid in vid_to_poem:
                hits.add(vid_to_poem[vid])
        for pid in hits:
            total[pid] += 1
            authors[pid].add(row["author_id"])

    try:
        notes = conn.execute("SELECT author_id, verse_links FROM profile_note").fetchall()
    except sqlite3.OperationalError:
        notes = []
    for row in notes:
        hits = {
            vid_to_poem[link["verse_id"]]
            for link in parse_verse_links(row)
            if link.get("verse_id") in vid_to_poem
        }
        for pid in hits:
            total[pid] += 1
            authors[pid].add(row["author_id"])

    return {
        pid: {"total": total[pid], "participants": len(authors[pid])} for pid in ids
    }
