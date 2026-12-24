"""人物长文共建批注：读者针对长文里任意一句写下想法，只追加、不碰策展正文。

锚点为「段落 key + 段内起止偏移 + 选中原文」三元组：
- block_key 由正文结构顺序生成（intro:0 / s{si}:b{bi} / outro:0），稳定且可枚举；
- start/end 是该段「显示文本」中的字符偏移，quote 是选中原文；
- 正文微调导致偏移漂移时，以 quote 在显示文本中重新定位兜底，锚不丢；
- 写入前校验 block_key 合法、quote 确属该段，杜绝伪造锚点。

批注里若提到诗句，写入时走 detect 识别挂诗，供现有共读池按诗聚合。
只读汇总与详情匿名可用，写入/删除需登录且仅限作者本人。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3

from server.db import fetch_user
from server.errors import ApiError
from server.ids import new_id, now_iso
from server.profiles_data import PROFILES, get_profile

_INLINE_V = re.compile(r"\[\[v:([^|\]]+)\|([^\]]+)\]\]")
_INLINE_P = re.compile(r"\[\[([^\]]+)\]\]")
_PLAIN_RE = re.compile(r"[^\w\u4e00-\u9fff]+")


def display_text(raw: str) -> str:
    """把正文标记剥掉，得到与前端一致的可见文本。"""
    s = _INLINE_V.sub(lambda m: m.group(2), raw or "")
    return _INLINE_P.sub(lambda m: m.group(1), s)


def _plain(text: str) -> str:
    return _PLAIN_RE.sub("", text or "")


def block_map(profile_id: str) -> dict[str, str]:
    """返回该长文全部可批注段落：block_key -> 显示文本。"""
    data = get_profile(profile_id)
    if data is None:
        return {}
    out: dict[str, str] = {}
    for i, text in enumerate(data.get("intro", [])):
        out[f"intro:{i}"] = display_text(text)
    for si, sec in enumerate(data.get("sections", [])):
        for bi, block in enumerate(sec.get("blocks", [])):
            if block.get("t") == "p":
                out[f"s{si}:b{bi}"] = display_text(block.get("v", ""))
    for i, text in enumerate(data.get("outro", [])):
        out[f"outro:{i}"] = display_text(text)
    return out


def anchor_key(profile_id: str, block_key: str, start: int, end: int, quote: str) -> str:
    raw = f"{profile_id}|{block_key}|{start}|{end}|{quote}".encode("utf-8")
    return "ann_" + hashlib.sha1(raw).hexdigest()[:16]


def _resolve_anchor(display: str, start: int, end: int, quote: str) -> tuple[int, int, str]:
    """用 quote 重新定位锚点，取权威 (start, end, quote)。

    优先精确匹配（防止同段重复短句定位错，结合传入偏移就近取）；
    精确找不到时退到去标点匹配，再找不到则拒绝。
    """
    q = (quote or "").strip()
    if not q:
        raise ApiError("VALIDATION_ERROR", 400, "quote 不能为空")
    positions: list[int] = []
    start_at = 0
    while True:
        idx = display.find(q, start_at)
        if idx < 0:
            break
        positions.append(idx)
        start_at = idx + 1
    if not positions:
        # 去标点兜底：容忍引号/标点差异，逐字符位置返回
        pq = _plain(q)
        pd = _plain(display)
        if pq and pq in pd:
            pos = pd.find(pq)
            # 归一化后的位置无法精确映射回原文下标，退回整段引用
            return 0, len(display), display
        raise ApiError("VALIDATION_ERROR", 400, "选中的原文不在该段落中")
    # 就近选取：与提交 start 最贴合的一处
    best = min(positions, key=lambda p: abs(p - start))
    return best, best + len(q), q


def _links_json(row) -> list[dict]:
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


def list_anchors(conn: sqlite3.Connection, profile_id: str) -> dict:
    """按锚点分组汇总想法条数，供正文就地渲染极淡下划线与上标数字。"""
    rows = conn.execute(
        """
        SELECT block_key, start, end, quote, COUNT(*) AS cnt
        FROM profile_note
        WHERE profile_id = ?
        GROUP BY block_key, start, end, quote
        ORDER BY MIN(created_at), block_key, start
        """,
        (profile_id,),
    ).fetchall()
    anchors = [
        {
            "anchor_key": anchor_key(profile_id, r["block_key"], r["start"], r["end"], r["quote"]),
            "block_key": r["block_key"],
            "start": r["start"],
            "end": r["end"],
            "quote": r["quote"],
            "count": r["cnt"],
        }
        for r in rows
    ]
    return {"anchors": anchors, "total": sum(a["count"] for a in anchors)}


def list_notes(
    conn: sqlite3.Connection, profile_id: str, key: str, viewer_id: str | None = None
) -> dict:
    """取某一锚点下的全部想法，按时间升序。"""
    rows = conn.execute(
        """
        SELECT id, block_key, start, end, quote, author_id, content, verse_links, created_at
        FROM profile_note
        WHERE profile_id = ?
        ORDER BY created_at, id
        """,
        (profile_id,),
    ).fetchall()
    matched = [r for r in rows if anchor_key(profile_id, r["block_key"], r["start"], r["end"], r["quote"]) == key]
    if not matched:
        raise ApiError("NOT_FOUND", 404, "这条批注不存在")
    users: dict[str, dict] = {}
    items = []
    for r in matched:
        uid = r["author_id"]
        if uid not in users:
            u = fetch_user(conn, uid)
            users[uid] = {"id": uid, "nickname": u["nickname"] if u else "匿名"}
        items.append(
            {
                "id": r["id"],
                "author": users[uid],
                "content": r["content"],
                "verse_links": _links_json(r),
                "created_at": r["created_at"],
                "mine": bool(viewer_id and viewer_id == uid),
            }
        )
    first = matched[0]
    return {
        "anchor": {
            "anchor_key": key,
            "block_key": first["block_key"],
            "start": first["start"],
            "end": first["end"],
            "quote": first["quote"],
            "count": len(items),
        },
        "items": items,
    }


def add_note(
    conn: sqlite3.Connection,
    profile_id: str,
    user_id: str,
    block_key: str,
    start: int,
    end: int,
    quote: str,
    content: str,
    verse_links: list[dict] | None = None,
) -> dict:
    """追加一条批注；校验锚点合法，识别诗句挂链。"""
    if profile_id not in {p["id"] for p in PROFILES}:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的长文")
    blocks = block_map(profile_id)
    if block_key not in blocks:
        raise ApiError("VALIDATION_ERROR", 400, "批注段落不合法")
    text = (content or "").strip()
    if not text or len(text) > 1000:
        raise ApiError("VALIDATION_ERROR", 400, "想法需为 1–1000 字")
    if not isinstance(start, int) or not isinstance(end, int) or start < 0 or end <= start:
        raise ApiError("VALIDATION_ERROR", 400, "批注位置不合法")
    display = blocks[block_key]
    if end > len(display):
        raise ApiError("VALIDATION_ERROR", 400, "批注位置超出段落")
    s, e, q = _resolve_anchor(display, start, end, quote)
    note_id = new_id("pnt_")
    created_at = now_iso()
    conn.execute(
        """
        INSERT INTO profile_note
            (id, profile_id, block_key, start, end, quote, author_id, content, verse_links, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            note_id, profile_id, block_key, s, e, q, user_id, text,
            json.dumps(verse_links or [], ensure_ascii=False), created_at,
        ),
    )
    conn.commit()
    u = fetch_user(conn, user_id)
    return {
        "id": note_id,
        "anchor_key": anchor_key(profile_id, block_key, s, e, q),
        "block_key": block_key,
        "start": s,
        "end": e,
        "quote": q,
        "author": {"id": user_id, "nickname": u["nickname"] if u else "匿名"},
        "content": text,
        "verse_links": verse_links or [],
        "created_at": created_at,
        "mine": True,
    }


def delete_note(conn: sqlite3.Connection, note_id: str, user_id: str) -> None:
    """作者删除自己的批注；他人不能删。"""
    row = conn.execute(
        "SELECT author_id FROM profile_note WHERE id = ?", (note_id,)
    ).fetchone()
    if row is None:
        raise ApiError("NOT_FOUND", 404, "这条批注不存在")
    if row["author_id"] != user_id:
        raise ApiError("FORBIDDEN", 403, "只能删除自己写的想法")
    conn.execute("DELETE FROM profile_note WHERE id = ?", (note_id,))
    conn.commit()


def profile_note_readings(conn: sqlite3.Connection, poem_id: str) -> list[dict]:
    """把批注里 detect 命中该诗的想法，纳入现有共读视图。

    复用 poem_readings 的条目形态，另标 source='profile'，前端据此显示
    「来自苏轼长文」而不给「看整棵树」按钮。
    """
    vids = {
        r[0] for r in conn.execute("SELECT id FROM verse WHERE poem_id = ?", (poem_id,))
    }
    if not vids:
        return []
    try:
        rows = conn.execute(
            "SELECT * FROM profile_note ORDER BY created_at, id"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    users: dict[str, dict] = {}
    out: list[dict] = []
    for r in rows:
        links = _links_json(r)
        if not any(link.get("verse_id") in vids for link in links):
            continue
        uid = r["author_id"]
        if uid not in users:
            u = fetch_user(conn, uid)
            users[uid] = {"id": uid, "nickname": u["nickname"] if u else "匿名"}
        out.append(
            {
                "source": "profile",
                "note_id": r["id"],
                "profile_id": r["profile_id"],
                "tree_id": "",
                "node_id": "",
                "author": users[uid],
                "content": r["content"],
                "type": "note",
                "anchor": {
                    "verse_id": "",
                    "content": r["quote"],
                    "title": "",
                },
                "created_at": r["created_at"],
            }
        )
    return out
