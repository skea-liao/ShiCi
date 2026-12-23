"""主题聚类与日榜离线结算（词典规则，无模型）。

契约见 docs/API.md §2.5 / §5.5 / §7：
- 主题按诗句意象词典标签聚类，空树（无公开回复）不参与；
- 热度 = replies × 0.6 + participants × 0.4；
- 结算结果按日期整体覆盖，重复执行结果一致（幂等）。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone

from server.db import connect, fetch_verse, init_schema
from server.ids import now_iso
from server.pagination import decode_cursor, encode_cursor

# 词典主题规则：(稳定键, 主题名, 意象标签)
# 一棵树可命中多个主题，通过 theme_tree 建立多对多关系。
THEME_RULES: list[tuple[str, str, list[str]]] = [
    ("moon", "月下怀人", ["月", "霜", "露", "星", "银河", "夜"]),
    ("homesick", "思乡怀远", ["故乡", "乡", "家", "客", "归"]),
    ("farewell", "长亭送别", ["别", "送", "离", "舟", "帆", "酒", "柳"]),
    ("longing", "相思缱绻", ["相思", "梦", "泪", "情", "忆", "思"]),
    ("spring", "春日芳菲", ["春", "花", "莺", "燕", "蝶"]),
    ("autumn", "秋意萧瑟", ["秋", "落叶", "雁", "菊", "霜"]),
    ("frontier", "边塞雄风", ["边", "塞", "关", "烽", "戍", "马", "剑"]),
    ("landscape", "山水行旅", ["山", "水", "江", "河", "湖", "海", "云", "舟"]),
    ("wine", "对酒当歌", ["酒", "醉", "杯", "饮"]),
    ("history", "怀古伤今", ["古", "昔", "宫", "阙", "秦", "汉", "唐"]),
]

FALLBACK_KEY = "other"
FALLBACK_NAME = "随笔杂感"
FALLBACK_TAGS = ["杂感"]


def utc_today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def normalize_date(value: str) -> str:
    """校验 YYYY-MM-DD，返回同一格式；非法时抛 ValueError。"""
    return datetime.strptime(value, "%Y-%m-%d").date().isoformat()


def theme_id_for(date: str, key: str) -> str:
    """稳定主题 ID：同一日期 + 同一词典规则跨次执行不变。"""
    digest = hashlib.sha1(f"{date}|{key}".encode("utf-8")).hexdigest()[:16]
    return f"thm_{digest}"


def detect_themes(text: str) -> list[tuple[str, list[str], int]]:
    """按词典规则抽取主题，返回 (稳定键, 命中标签, 命中次数)。"""
    if not text:
        return []
    matched: list[tuple[str, list[str], int]] = []
    for key, _name, tags in THEME_RULES:
        hits = [tag for tag in tags if tag in text]
        if hits:
            count = sum(text.count(tag) for tag in hits)
            matched.append((key, hits, count))
    return matched


def _public_node_authors(conn: sqlite3.Connection, tree) -> list[str]:
    """公共可见回复的作者列表：隐藏/删除不计，私密树中树主节点不计。"""
    rows = conn.execute(
        "SELECT author_id FROM node WHERE tree_id = ? AND status = 'visible'",
        (tree["id"],),
    ).fetchall()
    return [
        row["author_id"]
        for row in rows
        if not (
            row["author_id"] == tree["owner_id"]
            and tree["visibility"] == "private"
        )
    ]


def _verse_text(conn: sqlite3.Connection, verse_id: str) -> str:
    verse = fetch_verse(conn, verse_id)
    if verse is None:
        return ""
    return verse["content_simple"] or verse["content"]


def settle_daily(
    db_path: str | None = None,
    date: str | None = None,
) -> dict:
    """结算指定日期的主题与日榜。

    - 以当前公开可见回复快照计算，空树（无公开回复）不参与；
    - 同一天重复执行会先清空再写入，保留首次结算时间，结果幂等。
    """
    conn = connect() if db_path is None else sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        init_schema(conn)
        target = normalize_date(date) if date else utc_today()

        existing = conn.execute(
            """
            SELECT settled_at FROM daily_rank
            WHERE date = ? AND settled_at IS NOT NULL
            LIMIT 1
            """,
            (target,),
        ).fetchone()
        settled_at = existing["settled_at"] if existing else now_iso()

        trees = conn.execute("SELECT * FROM tree ORDER BY id").fetchall()
        buckets: dict[str, dict] = {}

        def bucket_for(key: str, name: str):
            if key not in buckets:
                buckets[key] = {
                    "key": key,
                    "name": name,
                    "tags": set(),
                    "replies": 0,
                    "authors": set(),
                    "trees": [],
                }
            return buckets[key]

        for tree in trees:
            authors = _public_node_authors(conn, tree)
            if not authors:
                continue  # 空树不进主题、日榜

            matched = detect_themes(_verse_text(conn, tree["root_verse_id"]))
            if not matched:
                bucket = bucket_for(FALLBACK_KEY, FALLBACK_NAME)
                bucket["tags"].update(FALLBACK_TAGS)
                bucket["replies"] += len(authors)
                bucket["authors"].update(authors)
                bucket["trees"].append((tree["id"], 1.0))
                continue

            total = sum(count for _key, _tags, count in matched) or 1
            for key, tags, count in matched:
                name = next(
                    rule_name for rule_key, rule_name, _ in THEME_RULES if rule_key == key
                )
                bucket = bucket_for(key, name)
                bucket["tags"].update(tags)
                bucket["replies"] += len(authors)
                bucket["authors"].update(authors)
                bucket["trees"].append(
                    (tree["id"], round(count / total, 4))
                )

        ranked = []
        for bucket in buckets.values():
            replies = bucket["replies"]
            participants = len(bucket["authors"])
            score = round(replies * 0.6 + participants * 0.4, 2)
            ranked.append((bucket, replies, participants, score))
        ranked.sort(
            key=lambda item: (
                -item[3],
                -item[1],
                -item[2],
                item[0]["key"],
            )
        )

        # 同日期整体覆盖，保证重复执行幂等。
        old_ids = [
            row["id"]
            for row in conn.execute("SELECT id FROM theme WHERE date = ?", (target,))
        ]
        if old_ids:
            placeholders = ",".join("?" for _ in old_ids)
            conn.execute(
                f"DELETE FROM theme_tree WHERE theme_id IN ({placeholders})", old_ids
            )
        conn.execute("DELETE FROM theme WHERE date = ?", (target,))
        conn.execute("DELETE FROM daily_rank WHERE date = ?", (target,))

        tag_order = {
            tag: index
            for index, (_key, _name, tags) in enumerate(THEME_RULES)
            for tag in tags
        }
        tree_count = 0
        for position, (bucket, replies, participants, score) in enumerate(ranked, 1):
            theme_id = theme_id_for(target, bucket["key"])
            tags = sorted(bucket["tags"], key=lambda tag: tag_order.get(tag, 9999))
            if not tags:
                tags = list(FALLBACK_TAGS)
            conn.execute(
                """
                INSERT INTO theme (id, name, imagery_tags, date, status)
                VALUES (?, ?, ?, ?, 'published')
                """,
                (theme_id, bucket["name"], json.dumps(tags, ensure_ascii=False), target),
            )
            for tree_id, weight in bucket["trees"]:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO theme_tree (theme_id, tree_id, weight)
                    VALUES (?, ?, ?)
                    """,
                    (theme_id, tree_id, weight),
                )
                tree_count += 1
            conn.execute(
                """
                INSERT INTO daily_rank
                    (date, theme_id, replies, participants, score, rank, settled_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target,
                    theme_id,
                    replies,
                    participants,
                    score,
                    position,
                    settled_at,
                ),
            )
        conn.commit()
        return {
            "date": target,
            "settled_at": settled_at,
            "themes": len(ranked),
            "theme_trees": tree_count,
        }
    finally:
        conn.close()


# ---------- 只读查询 ----------


def latest_settled_date(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT MAX(date) AS date FROM daily_rank").fetchone()
    return row["date"] if row and row["date"] else None


def settled_at_for(conn: sqlite3.Connection, date: str) -> str | None:
    row = conn.execute(
        "SELECT MAX(settled_at) AS settled_at FROM daily_rank WHERE date = ?",
        (date,),
    ).fetchone()
    return row["settled_at"] if row else None


def theme_page(
    conn: sqlite3.Connection,
    date: str,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict], str | None]:
    conditions = ["d.date = ?", "t.status = 'published'"]
    params: list = [date]
    if cursor:
        score_value, theme_id = decode_cursor(cursor)
        score = float(score_value)
        conditions.append("(d.score < ? OR (d.score = ? AND t.id > ?))")
        params.extend([score, score, theme_id])

    rows = conn.execute(
        f"""
        SELECT t.id, t.name, t.imagery_tags,
               d.replies, d.participants, d.score
        FROM daily_rank d
        JOIN theme t ON t.id = d.theme_id
        WHERE {' AND '.join(conditions)}
        ORDER BY d.score DESC, t.id ASC
        LIMIT ?
        """,
        (*params, limit + 1),
    ).fetchall()
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit and page:
        last = page[-1]
        next_cursor = encode_cursor(f"{last['score']:.6f}", last["id"])
    items = [
        {
            "theme_id": row["id"],
            "name": row["name"],
            "imagery_tags": json.loads(row["imagery_tags"]),
            "replies": row["replies"],
            "participants": row["participants"],
            "score": row["score"],
        }
        for row in page
    ]
    return items, next_cursor


def theme_detail(conn: sqlite3.Connection, theme_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM theme WHERE id = ? AND status = 'published'",
        (theme_id,),
    ).fetchone()
    if row is None:
        return None

    from server.trees import public_stats

    tree_rows = conn.execute(
        """
        SELECT t.*, tt.weight
        FROM theme_tree tt
        JOIN tree t ON t.id = tt.tree_id
        WHERE tt.theme_id = ?
        ORDER BY tt.weight DESC, t.id ASC
        """,
        (theme_id,),
    ).fetchall()
    trees = []
    for tree in tree_rows:
        stats = public_stats(conn, tree)
        verse = fetch_verse(conn, tree["root_verse_id"])
        trees.append(
            {
                "tree_id": tree["id"],
                "root": {
                    "author": verse["author"] if verse else "",
                    "title": verse["title"] if verse else "",
                    "content": verse["content"] if verse else "",
                    "paragraphs": verse["paragraphs"] if verse else [],
                },
                "public_nodes": stats["public_nodes"],
                "last_active_at": stats["last_active_at"],
                "weight": tree["weight"],
            }
        )
    return {
        "theme_id": row["id"],
        "name": row["name"],
        "date": row["date"],
        "imagery_tags": json.loads(row["imagery_tags"]),
        "status": row["status"],
        "trees": trees,
    }


def rank_page(
    conn: sqlite3.Connection,
    date: str,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict], str | None]:
    conditions = ["d.date = ?"]
    params: list = [date]
    if cursor:
        rank_value, theme_id = decode_cursor(cursor)
        try:
            rank = int(rank_value)
        except (TypeError, ValueError):
            raise ValueError("invalid cursor")
        conditions.append("(d.rank > ? OR (d.rank = ? AND d.theme_id > ?))")
        params.extend([rank, rank, theme_id])

    rows = conn.execute(
        f"""
        SELECT d.rank, d.theme_id, d.replies, d.participants, d.score,
               t.name AS theme_name
        FROM daily_rank d
        JOIN theme t ON t.id = d.theme_id
        WHERE {' AND '.join(conditions)}
        ORDER BY d.rank ASC, d.theme_id ASC
        LIMIT ?
        """,
        (*params, limit + 1),
    ).fetchall()
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit and page:
        last = page[-1]
        next_cursor = encode_cursor(str(last["rank"]), last["theme_id"])
    items = [
        {
            "rank": row["rank"],
            "theme": {"id": row["theme_id"], "name": row["theme_name"]},
            "replies": row["replies"],
            "participants": row["participants"],
            "score": row["score"],
        }
        for row in page
    ]
    return items, next_cursor
