"""「回响」S2：待续主轴 + 三块压缩辅线 + 新用户第一跳。

红线：所有诗句正文按 verse_id 从主库 verse 表回查，不生成诗句、作者、篇名；
待续问题与引用边全部来自真实落库内容的人工核对结果（server/echo_data.py）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timezone, timedelta

from server import echo_data
from server.discover import associate_text
from server.db import db_path

BJ = timezone(timedelta(hours=8))

# 匿名第一跳限速：同 IP 60 秒最多 30 次，防刷（与 admin_mod 的反馈限速独立）
ECHO_WINDOW_SECONDS = 60
ECHO_MAX_HITS = 30
_echo_hits: dict[str, list[float]] = {}
_echo_lock = threading.Lock()


def echo_wait_seconds(ip: str) -> int:
    now = time.time()
    with _echo_lock:
        items = [t for t in _echo_hits.get(ip, []) if now - t < ECHO_WINDOW_SECONDS]
        _echo_hits[ip] = items
        if len(items) < ECHO_MAX_HITS:
            return 0
        return max(int(ECHO_WINDOW_SECONDS - (now - items[0])), 1)


def record_echo_hit(ip: str) -> None:
    now = time.time()
    with _echo_lock:
        items = [t for t in _echo_hits.get(ip, []) if now - t < ECHO_WINDOW_SECONDS]
        items.append(now)
        _echo_hits[ip] = items


def bj_today() -> str:
    return datetime.now(BJ).strftime("%Y-%m-%d")


def enabled() -> bool:
    """SHICI_ECHO=0 时一键关闭整套追加区块与接口。"""
    return os.environ.get("SHICI_ECHO", "1") != "0"


def init_echo_seed(conn) -> None:
    """幂等导入 S1 人工核对的种子；按 node/verse 实际存在性校验，不写孤儿数据。"""
    for seed in echo_data.PENDING_SEEDS:
        row = conn.execute(
            "SELECT id, tree_id, author_id, created_at FROM node WHERE id = ?",
            (seed["question_node_id"],),
        ).fetchone()
        if row is None:
            continue
        tree = conn.execute(
            "SELECT 1 FROM tree WHERE id = ?", (row["tree_id"],)
        ).fetchone()
        if tree is None:
            continue
        valid = [
            vid for vid in seed["answer_verse_ids"]
            if conn.execute("SELECT 1 FROM verse WHERE id = ?", (vid,)).fetchone()
        ]
        conn.execute(
            """
            INSERT OR IGNORE INTO my_pending
            (id, owner_id, question_node_id, tree_id, question, note,
             answer_verse_ids, status, created_at)
            VALUES (?, ?, ?, ?, '', ?, ?, 'open', ?)
            """,
            (
                "pend_" + seed["question_node_id"],
                row["author_id"],
                seed["question_node_id"],
                row["tree_id"],
                seed["note"],
                json.dumps(valid, ensure_ascii=False),
                row["created_at"],
            ),
        )
    for seed in echo_data.LINK_SEEDS:
        node = conn.execute(
            "SELECT author_id, created_at FROM node WHERE id = ?",
            (seed["source_node_id"],),
        ).fetchone()
        if node is None:
            continue
        if not conn.execute(
            "SELECT 1 FROM verse WHERE id = ?", (seed["verse_id"],)
        ).fetchone():
            continue
        conn.execute(
            """
            INSERT OR IGNORE INTO my_link
            (id, user_id, source_node_id, verse_id, quote, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "lnk_" + seed["source_node_id"] + "_" + seed["verse_id"],
                node["author_id"],
                seed["source_node_id"],
                seed["verse_id"],
                seed["quote"],
                node["created_at"],
            ),
        )
    conn.commit()


_LINE_END = re.compile(r"[。！？!?；;]$")
_LINE_NORM = re.compile(r"[\s，。！？、；：,.!?;:…\"'“”‘’（）()《》]")


def _norm_line(text: str) -> str:
    return _LINE_NORM.sub("", str(text or ""))


def _full_verse_line(content: str, paragraphs: list[str]) -> str:
    """主库 verse 常按逗号分句存储；拼到完整语义句，不让用户只看到半截。"""
    raw = (content or "").strip()
    if not raw or not paragraphs:
        return raw
    s = _norm_line(raw)
    idx = next(
        (i for i, p in enumerate(paragraphs)
         if _norm_line(p) == s or _norm_line(p).startswith(s)),
        -1,
    )
    if idx < 0:
        idx = next((i for i, p in enumerate(paragraphs) if s in _norm_line(p)), -1)
    if idx < 0:
        return raw
    end = idx
    tail = str(paragraphs[end] or "").strip()
    while end + 1 < len(paragraphs) and not _LINE_END.search(tail):
        end += 1
        tail += str(paragraphs[end] or "").strip()
    start = idx
    head = ""
    while start - 1 >= 0 and not _LINE_END.search(str(paragraphs[start - 1] or "").strip()):
        start -= 1
        head = str(paragraphs[start] or "").strip() + head
    return (head + tail) or raw


def _verse_payload(conn, verse_id: str) -> dict | None:
    row = conn.execute(
        "SELECT id, poem_id, content, author, title, dynasty FROM verse WHERE id = ?",
        (verse_id,),
    ).fetchone()
    if row is None:
        return None
    poem = conn.execute(
        "SELECT paragraphs FROM poem WHERE id = ?", (row["poem_id"],)
    ).fetchone()
    try:
        paragraphs = json.loads(poem["paragraphs"]) if poem else []
    except (ValueError, TypeError):
        paragraphs = []
    return {
        "verse_id": row["id"],
        "quote": _full_verse_line(row["content"], paragraphs),
        "author": row["author"],
        "title": row["title"],
        "dynasty": row["dynasty"],
    }


def _seed_by_node(conn) -> dict[str, dict]:
    by_node: dict[str, dict] = {}
    for seed in echo_data.PENDING_SEEDS:
        by_node[seed["question_node_id"]] = seed
    return by_node


def pending_for_user(conn, user: dict | None, tree_id: str = "") -> dict:
    """待续主轴：问题出自真实 node，答案按 verse_id 回查，接话是真实回复。"""
    seeds = _seed_by_node(conn)
    uid = (user or {}).get("id", "")
    sql = """
        SELECT p.id, p.owner_id, p.question_node_id, p.tree_id, p.note,
               p.answer_verse_ids, p.status, p.created_at,
               n.content AS question, t.visibility, t.owner_id AS tree_owner_id,
               u.nickname AS asker
        FROM my_pending p
        JOIN node n ON n.id = p.question_node_id
        JOIN tree t ON t.id = p.tree_id
        JOIN user u ON u.id = n.author_id
    """
    args: list = []
    if tree_id:
        sql += " WHERE p.tree_id = ?"
        args.append(tree_id)
    sql += " ORDER BY p.rowid"
    rows = conn.execute(sql, args).fetchall()
    items = []
    for row in rows:
        seed = seeds.get(row["question_node_id"], {})
        answers = []
        for vid in json.loads(row["answer_verse_ids"] or "[]"):
            payload = _verse_payload(conn, vid)
            if payload:
                answers.append(payload)
        replies = conn.execute(
            """
            SELECT r.id, r.content, r.created_at, r.author_id, u.nickname
            FROM node r JOIN user u ON u.id = r.author_id
            WHERE r.parent_id = ? AND r.status = 'visible'
            ORDER BY r.created_at
            """,
            (row["question_node_id"],),
        ).fetchall()
        can_answer = bool(uid) and (
            row["visibility"] == "public" or uid == row["tree_owner_id"]
        )
        items.append({
            "id": row["id"],
            "question_node_id": row["question_node_id"],
            "tree_id": row["tree_id"],
            "question": row["question"],
            "short": seed.get("short") or row["question"][:40],
            "note": row["note"],
            "date": row["created_at"][:10],
            "asker": row["asker"],
            "mine": row["owner_id"] == uid,
            "answers": answers,
            "can_answer": can_answer,
            "private_tree": row["visibility"] != "public",
            "replies": [
                {
                    "node_id": r["id"],
                    "content": r["content"],
                    "author": r["nickname"],
                    "mine": r["author_id"] == uid,
                    "date": r["created_at"][:10],
                }
                for r in replies
            ],
        })
    answered = sum(1 for p in items if p["replies"])
    return {"items": items, "total": len(items), "answered": answered}


def link_groups_for_user(conn, user_id: str, verse_id: str = "", node_id: str = "") -> dict:
    """联想边：把用户亲手引过的诗句按来源回复分组，verse 正文全部回查主库。"""
    sql = "SELECT source_node_id, verse_id, quote, created_at FROM my_link WHERE user_id = ?"
    args: list = [user_id]
    if verse_id:
        sql += " AND verse_id = ?"
        args.append(verse_id)
    if node_id:
        sql += " AND source_node_id = ?"
        args.append(node_id)
    sql += " ORDER BY created_at DESC, rowid"
    rows = conn.execute(sql, args).fetchall()
    groups: dict[str, dict] = {}
    for row in rows:
        g = groups.setdefault(row["source_node_id"], {
            "node_id": row["source_node_id"],
            "date": row["created_at"][:10],
            "links": [],
        })
        payload = _verse_payload(conn, row["verse_id"])
        g["links"].append(payload or {
            "verse_id": row["verse_id"], "quote": row["quote"],
            "author": "", "title": "",
        })
    content_map: dict[str, str] = {}
    for nid in groups:
        n = conn.execute("SELECT content FROM node WHERE id = ?", (nid,)).fetchone()
        content_map[nid] = n["content"] if n else ""
    items = [
        {**g, "content": content_map.get(g["node_id"], "")}
        for g in groups.values()
    ]
    return {"items": items, "total": sum(len(g["links"]) for g in items)}


def echo_for_user(conn, user_id: str, day: str = "") -> dict:
    """当日一条「旧句回响」：确定性取自用户自己的旧回复，附其中的引用句。"""
    day = day or bj_today()
    rows = conn.execute(
        """
        SELECT id, content, created_at FROM node
        WHERE author_id = ? AND status = 'visible' AND length(content) >= 12
        ORDER BY created_at, id
        """,
        (user_id,),
    ).fetchall()
    if not rows:
        return {"item": None, "date": day}
    def _with_links(row):
        links = conn.execute(
            "SELECT verse_id FROM my_link WHERE source_node_id = ? ORDER BY rowid",
            (row["id"],),
        ).fetchall()
        verse_items = [p for p in (_verse_payload(conn, r["verse_id"]) for r in links) if p]
        return {
            "node_id": row["id"],
            "content": row["content"],
            "date": row["created_at"][:10],
            "links": verse_items,
        }

    digest = int(hashlib.sha256((day + user_id).encode("utf-8")).hexdigest()[:8], 16)
    chosen = rows[digest % len(rows)]
    pool = [rows[(digest + k) % len(rows)] for k in range(min(3, len(rows)))]
    return {
        "item": _with_links(chosen),
        "pool": [_with_links(r) for r in pool],
        "date": day,
    }


THEME_RULES = [
    ("民生与公平", "劳动|农民|底层|穷|富|不公平|百姓|苍生|朱门|蚕|锄禾"),
    ("物是人非与时光", "物是人非|白发|时光|当年|回首|往年|变迁|沧桑|旧"),
    ("人生短暂与豁达", "人生不满百|短暂|豁达|尽欢|自在|一蓑烟雨|看开|释怀"),
    ("家国与苍生", "国破|家国|天下|忧国|山河|苍生|范仲淹|文天祥|岳飞"),
    ("离别与想家", "想家|故乡|思乡|离别|故人|阳关|明月|团圆"),
    ("酒与月", "举杯|把酒|明月|对饮|金樽|独酌|桃花庵"),
    ("钱与自处", "造孽钱|钱|贫贱|富贵|比较|自处|闲"),
]


def taste_for_user(conn, user_id: str) -> dict:
    """兴趣地图：全部从用户自己的树与回复统计，不出现无出处的画像结论。"""
    poet_rows = conn.execute(
        """
        SELECT v.author AS name, COUNT(*) AS count
        FROM tree t JOIN verse v ON v.id = t.root_verse_id
        WHERE t.owner_id = ?
        GROUP BY v.author ORDER BY count DESC, v.author
        LIMIT 8
        """,
        (user_id,),
    ).fetchall()
    nodes = conn.execute(
        "SELECT content, created_at FROM node WHERE author_id = ? AND status = 'visible' ORDER BY created_at",
        (user_id,),
    ).fetchall()
    themes = []
    for name, pattern in THEME_RULES:
        rx = re.compile(pattern)
        hits = [r for r in nodes if rx.search(r["content"] or "")]
        if hits:
            themes.append({
                "name": name,
                "count": len(hits),
                "quotes": [
                    {"text": r["content"][:80], "date": r["created_at"][:10]}
                    for r in hits[:2]
                ],
            })
    themes.sort(key=lambda x: -x["count"])
    return {
        "poets": [{"name": r["name"], "count": r["count"]} for r in poet_rows],
        "themes": themes[:8],
    }


def first_echo(conn, text: str, exclude_user_id: str = "") -> dict:
    """新用户第一跳的「自己写一句」：1 句古人 + 1 条最接近的真人旧话，或诚实空态。"""
    text = (text or "").strip()[:2000]
    if not text:
        return {"ancient": None, "old": None, "empty": True}
    index_path = str(db_path())
    ancient = None
    try:
        res = associate_text(index_path, text, limit=1)
        items = res.get("items") or []
        if items:
            ancient = _verse_payload(conn, items[0].get("verse_id", ""))
    except Exception:
        ancient = None

    chars = set(re.findall(r"[\u4e00-\u9fff]", text))
    rows = conn.execute(
        """
        SELECT n.content, n.created_at, n.tree_id, u.nickname
        FROM node n JOIN user u ON u.id = n.author_id
        JOIN tree t ON t.id = n.tree_id
        WHERE n.status = 'visible' AND t.visibility = 'public'
          AND length(n.content) >= 10
          AND (? = '' OR n.author_id != ?)
        ORDER BY n.created_at
        LIMIT 400
        """,
        (exclude_user_id, exclude_user_id),
    ).fetchall()
    best = None
    best_score = 0
    for row in rows:
        cand = set(re.findall(r"[\u4e00-\u9fff]", row["content"]))
        score = len(chars & cand)
        if score > best_score:
            best_score = score
            best = row
    old = None
    if best and best_score >= 2:
        old = {
            "text": best["content"][:240],
            "date": best["created_at"][:10],
            "tree_id": best["tree_id"],
            "author": best["nickname"],
            "score": best_score,
        }
    return {
        "ancient": ancient,
        "old": old,
        "empty": old is None,
        "empty_text": "这里目前只有一个人在写，你可以看看他都在想什么",
    }
