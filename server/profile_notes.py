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

from server.db import fetch_user, parse_verse_links
from server.errors import ApiError
from server.ids import new_id, now_iso
from server.profiles_data import get_profile

_INLINE_V = re.compile(r"\[\[v:([^|\]]+)\|([^\]]+)\]\]")
_INLINE_P = re.compile(r"\[\[([^\]]+)\]\]")
_PLAIN_RE = re.compile(r"[^\w\u4e00-\u9fff]+")
_KEEP_RE = re.compile(r"[\w\u4e00-\u9fff]")


def strip_punct(text: str) -> str:
    """去掉标点与空白，只留字词数字；用于标点容忍的比对（供 profiles 校验共用）。"""
    return _PLAIN_RE.sub("", text or "")


def display_text(raw: str) -> str:
    """把正文标记剥掉，得到与前端一致的可见文本。"""
    s = _INLINE_V.sub(lambda m: m.group(2), raw or "")
    return _INLINE_P.sub(lambda m: m.group(1), s)


def block_key_for(si: int, bi: int) -> str:
    """正文段落稳定 key（与 load_profile 附给前端的 block_key 同口径）。"""
    return f"s{si}:b{bi}"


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
                out[block_key_for(si, bi)] = display_text(block.get("v", ""))
    for i, text in enumerate(data.get("outro", [])):
        out[f"outro:{i}"] = display_text(text)
    return out


def anchor_key(profile_id: str, block_key: str, start: int, end: int, quote: str) -> str:
    raw = f"{profile_id}|{block_key}|{start}|{end}|{quote}".encode("utf-8")
    return "ann_" + hashlib.sha1(raw).hexdigest()[:16]


def _resolve_anchor(display: str, start: int, end: int, quote: str) -> tuple[int, int, str]:
    """用 quote 重新定位锚点，取权威 (start, end, quote)。

    优先精确匹配（防止同段重复短句定位错，结合传入偏移就近取）；
    精确找不到时退到去标点匹配，并把归一化下标映射回原文真实区间；
    仍找不到则拒绝。绝不回退成整段，避免一条批注把整段都划上线。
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
    if positions:
        # 就近选取：与提交 start 最贴合的一处
        best = min(positions, key=lambda p: abs(p - start))
        return best, best + len(q), q

    # 去标点兜底：容忍引号/标点差异，但必须映射回原文的真实起止。
    pq = strip_punct(q)
    if not pq:
        raise ApiError("VALIDATION_ERROR", 400, "选中的原文不在该段落中")
    kept = [(i, ch) for i, ch in enumerate(display) if _KEEP_RE.match(ch)]
    pd = "".join(ch for _, ch in kept)
    hits: list[int] = []
    at = 0
    while True:
        idx = pd.find(pq, at)
        if idx < 0:
            break
        hits.append(idx)
        at = idx + 1
    if not hits:
        raise ApiError("VALIDATION_ERROR", 400, "选中的原文不在该段落中")
    best = min(hits, key=lambda p: abs(kept[p][0] - start))
    s = kept[best][0]
    e = kept[best + len(pq) - 1][0] + 1
    return s, e, display[s:e]


def list_anchors(conn: sqlite3.Connection, profile_id: str) -> dict:
    """按锚点分组汇总想法条数，供正文就地渲染极淡下划线与上标数字。"""
    rows = conn.execute(
        """
        SELECT anchor_key, MIN(block_key) AS block_key, MIN(start) AS start,
               MIN(end) AS end, MIN(quote) AS quote, COUNT(*) AS cnt,
               MIN(created_at) AS first_at
        FROM profile_note
        WHERE profile_id = ? AND anchor_key != ''
        GROUP BY anchor_key
        ORDER BY first_at, anchor_key
        """,
        (profile_id,),
    ).fetchall()
    anchors = [
        {
            "anchor_key": r["anchor_key"],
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
        WHERE profile_id = ? AND anchor_key = ?
        ORDER BY created_at, id
        """,
        (profile_id, key),
    ).fetchall()
    if not rows:
        # 兼容未回填的旧行：只在这时全表按四元组现算，命中即顺手回填锚点键。
        legacy = conn.execute(
            """
            SELECT id, block_key, start, end, quote, author_id, content, verse_links, created_at
            FROM profile_note WHERE profile_id = ? AND anchor_key = ''
            ORDER BY created_at, id
            """,
            (profile_id,),
        ).fetchall()
        rows = [
            r for r in legacy
            if anchor_key(profile_id, r["block_key"], r["start"], r["end"], r["quote"]) == key
        ]
        if rows:
            conn.executemany(
                "UPDATE profile_note SET anchor_key = ? WHERE id = ?",
                [(key, r["id"]) for r in rows],
            )
            conn.commit()
    matched = rows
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
                "verse_links": parse_verse_links(r),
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
    if get_profile(profile_id) is None:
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
    key = anchor_key(profile_id, block_key, s, e, q)
    conn.execute(
        """
        INSERT INTO profile_note
            (id, profile_id, block_key, start, end, quote, author_id, content,
             verse_links, created_at, anchor_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            note_id, profile_id, block_key, s, e, q, user_id, text,
            json.dumps(verse_links or [], ensure_ascii=False), created_at, key,
        ),
    )
    conn.commit()
    u = fetch_user(conn, user_id)
    return {
        "id": note_id,
        "anchor_key": key,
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


def delete_note(
    conn: sqlite3.Connection, note_id: str, user_id: str, profile_id: str | None = None
) -> None:
    """作者删除自己的批注；他人不能删，也不允许经别的人物路径删。"""
    row = conn.execute(
        "SELECT author_id, profile_id FROM profile_note WHERE id = ?", (note_id,)
    ).fetchone()
    if row is None or (profile_id is not None and row["profile_id"] != profile_id):
        raise ApiError("NOT_FOUND", 404, "这条批注不存在")
    if row["author_id"] != user_id:
        raise ApiError("FORBIDDEN", 403, "只能删除自己写的想法")
    conn.execute("DELETE FROM profile_note WHERE id = ?", (note_id,))
    conn.commit()


def profile_note_readings(
    conn: sqlite3.Connection, poem_id: str, vids: set[str] | None = None
) -> list[dict]:
    """把批注里 detect 命中该诗的想法，纳入现有共读视图。

    复用 poem_readings 的条目形态，另标 source='profile'，前端据此显示
    「来自苏轼长文」而不给「看整棵树」按钮。
    vids 可由调用方传入（poem_readings 已经查过一次），避免重复查 verse 表。
    """
    if vids is None:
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
        links = parse_verse_links(r)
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
