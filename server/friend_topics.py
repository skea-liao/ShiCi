"""诗友圈：编辑策展的五组话题对话。

话题、诗人发言、引文与批注全部来自 `friend_topics_data.json`，由编辑按
「对撞句 → 交游 → 逐条回库核对」选出，引文已按统一校勘表校定为通行本；
服务端不生成诗人动态、不扮演诗人实时回复。真实用户可以做的只有两件事：
在三派里表一次态，或在话题下附一条自己的回答（青绿「读者」，不混进诗人串）。

本模块只负责读取策展数据与汇总用户表态/附写，匿名可读、登录可写。
"""

from __future__ import annotations

import json
import sqlite3
from functools import lru_cache
from pathlib import Path

from server.ids import new_id, now_iso

DATA_FILE = Path(__file__).with_name("friend_topics_data.json")
MAX_NOTE_LEN = 300


@lru_cache(maxsize=1)
def data() -> dict:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def topics() -> list[dict]:
    return list(data().get("topics") or [])


def get_topic(topic_id: str) -> dict | None:
    for topic in topics():
        if topic["id"] == topic_id:
            return topic
    return None


def topics_for_author(author: str) -> list[dict]:
    """人物主页用：列出这位诗人出现过的话题与在该话题里的立场。"""
    key = str(author or "").strip()
    out = []
    for topic in topics():
        for poet in topic.get("poets") or []:
            if poet.get("who") == key:
                out.append({
                    "id": topic["id"],
                    "title": topic["title"],
                    "kicker": topic["kicker"],
                    "side": poet.get("side", ""),
                })
                break
    return out


def _vote_extra(conn: sqlite3.Connection) -> dict[tuple[str, str], int]:
    rows = conn.execute(
        "SELECT topic_id, option, COUNT(*) AS n FROM friend_topic_vote GROUP BY topic_id, option"
    ).fetchall()
    return {(r["topic_id"], r["option"]): r["n"] for r in rows}


def _note_counts(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute(
        "SELECT topic_id, COUNT(*) AS n FROM friend_topic_note GROUP BY topic_id"
    ).fetchall()
    return {r["topic_id"]: r["n"] for r in rows}


def _my_votes(conn: sqlite3.Connection, user_id: str | None) -> dict[str, str]:
    if not user_id:
        return {}
    rows = conn.execute(
        "SELECT topic_id, option FROM friend_topic_vote WHERE user_id = ?", (user_id,)
    ).fetchall()
    return {r["topic_id"]: r["option"] for r in rows}


def list_notes(conn: sqlite3.Connection, topic_id: str, limit: int = 50) -> list[dict]:
    """话题下的读者回答，按时间正序返回最近若干条。"""
    rows = conn.execute(
        """
        SELECT n.id, n.user_id, n.body, n.created_at, u.nickname
        FROM friend_topic_note n
        LEFT JOIN user u ON u.id = n.user_id
        WHERE n.topic_id = ?
        ORDER BY n.created_at DESC, n.rowid DESC
        LIMIT ?
        """,
        (topic_id, max(1, min(limit, 100))),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "user_id": r["user_id"],
            "nickname": r["nickname"] or "读者",
            "body": r["body"],
            "created_at": r["created_at"],
        }
        for r in reversed(rows)
    ]


def _votes_with_counts(topic: dict, extra: dict[tuple[str, str], int]) -> list[list]:
    return [
        [opt, label, int(base) + int(extra.get((topic["id"], opt), 0))]
        for opt, label, base in topic.get("votes") or []
    ]


def list_payload(conn: sqlite3.Connection, user_id: str | None = None) -> dict:
    d = data()
    extra = _vote_extra(conn)
    counts = _note_counts(conn)
    mine = _my_votes(conn, user_id)
    items = []
    for topic in topics():
        items.append({
            "id": topic["id"],
            "kicker": topic["kicker"],
            "title": topic["title"],
            "lead": topic["lead"],
            "clash": topic["clash"],
            "info": topic["info"],
            "votes": _votes_with_counts(topic, extra),
            "my_vote": mine.get(topic["id"], ""),
            "poet_count": len(topic.get("poets") or []),
            "who": [p["who"] for p in topic.get("poets") or []],
            "note_count": sum(len(p.get("notes") or []) for p in topic.get("poets") or []),
            "reader_count": counts.get(topic["id"], 0),
        })
    return {"title": d.get("title", "诗友圈"), "subtitle": d.get("subtitle", ""), "topics": items}


def topic_payload(
    conn: sqlite3.Connection, topic_id: str, user_id: str | None = None
) -> dict | None:
    topic = get_topic(topic_id)
    if topic is None:
        return None
    extra = _vote_extra(conn)
    mine = _my_votes(conn, user_id)
    notes = list_notes(conn, topic_id)
    return {
        **topic,
        "votes": _votes_with_counts(topic, extra),
        "my_vote": mine.get(topic_id, ""),
        "reader_notes": notes,
        "reader_total": len(notes),
    }


def cast_vote(conn: sqlite3.Connection, topic_id: str, user_id: str, option: str) -> dict:
    """一题一票，可改选；返回更新后的票数与自己的选择。"""
    topic = get_topic(topic_id)
    if topic is None:
        return None
    valid = {v[0] for v in topic.get("votes") or []}
    if option not in valid:
        raise ValueError("选项不在这一题里")
    conn.execute(
        """
        INSERT INTO friend_topic_vote (id, topic_id, user_id, option, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(topic_id, user_id) DO UPDATE SET
            option = excluded.option, created_at = excluded.created_at
        """,
        (new_id("ftv"), topic_id, user_id, option, now_iso()),
    )
    conn.commit()
    return topic_payload(conn, topic_id, user_id)


def add_note(conn: sqlite3.Connection, topic_id: str, user_id: str, body: str) -> dict | None:
    """读者在话题下附一条自己的回答；与诗人发言分开存、分开显示。"""
    if get_topic(topic_id) is None:
        return None
    text = str(body or "").strip()
    if not text:
        raise ValueError("先写点什么吧")
    if len(text) > MAX_NOTE_LEN:
        raise ValueError(f"最多写 {MAX_NOTE_LEN} 个字")
    note_id = new_id("ftn")
    created = now_iso()
    conn.execute(
        """
        INSERT INTO friend_topic_note (id, topic_id, user_id, body, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (note_id, topic_id, user_id, text, created),
    )
    conn.commit()
    row = conn.execute(
        "SELECT nickname FROM user WHERE id = ?", (user_id,)
    ).fetchone()
    return {
        "id": note_id,
        "topic_id": topic_id,
        "user_id": user_id,
        "nickname": (row["nickname"] if row else None) or "读者",
        "body": text,
        "created_at": created,
    }
