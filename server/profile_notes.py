"""人物长文与共建作品批注：读者针对任意一句写下想法，正文只读不动。

锚点为「对象 + 段落 key + 段内起止偏移 + 选中原文」三元组：
- work_id 为空时是策展长文（profiles_data），非空时是用户上传的共建作品；
- block_key 由正文结构顺序生成（intro:0 / s{si}:b{bi} / outro:0；作品为 p0/p1…）；
- start/end 是该段「显示文本」中的字符偏移，quote 是选中原文；
- 支持跨段划选：end_block_key 为空表示同段（历史数据全部如此）；非空时
  block_key/start 是起始段与起点偏移，end_block_key/end 是结束段与终点偏移，
  quote 是各段选中文本（段间以换行连接）的拼接，anchor_key 把结束段纳入哈希；
- 正文微调导致偏移漂移时，同段以 quote 在显示文本中重新定位兜底；
- 写入前校验 block_key 合法、quote 确属该段，杜绝伪造锚点。

批注支持作者编辑、删除自己的评论，以及在任意一条评论下相互回复。
批注里若提到诗句，写入时走 detect 识别挂诗，供现有共读池按诗聚合。
只读汇总与详情匿名可用，写入/编辑/删除/回复需登录。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3

from server.clues import build_context, extract_clues
from server.db import fetch_user, parse_verse_links
from server.errors import ApiError
from server.ids import new_id, now_iso
from server.profiles_data import get_profile

_INLINE_V = re.compile(r"\[\[v:([^|\]]+)\|([^\]]+)\]\]")
_INLINE_P = re.compile(r"\[\[([^\]]+)\]\]")
_PLAIN_RE = re.compile(r"[^\w\u4e00-\u9fff]+")
_KEEP_RE = re.compile(r"[\w\u4e00-\u9fff]")
MAX_NOTE_LEN = 1000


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


def work_block_key_for(i: int) -> str:
    """共建作品段落 key：p0、p1……与用户上传时的段落顺序一一对应。"""
    return f"p{i}"


def work_block_map(paragraphs: list[str]) -> dict[str, str]:
    """共建作品段落：block_key -> 纯文本。"""
    out: dict[str, str] = {}
    for i, text in enumerate(paragraphs or []):
        value = str(text or "")
        if value.strip():
            out[work_block_key_for(i)] = value
    return out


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


def anchor_key(
    profile_id: str,
    block_key: str,
    start: int,
    end: int,
    quote: str,
    work_id: str = "",
    end_block_key: str = "",
) -> str:
    """锚点稳定键；同段保持旧算法兼容已落库 key，跨段把结束段纳入哈希域。"""
    if end_block_key:
        raw = (
            f"{profile_id}|{work_id}|{block_key}|{start}|{end_block_key}|{end}|{quote}"
        ).encode("utf-8")
    elif work_id:
        raw = f"{profile_id}|{work_id}|{block_key}|{start}|{end}|{quote}".encode("utf-8")
    else:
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


def _resolve_span(
    blocks: dict[str, str],
    block_key: str,
    start: int,
    end: int,
    end_block_key: str,
    quote: str,
) -> tuple[int, str, int, str]:
    """校验并规范化锚点（支持跨段），返回 (start, end_block_key, end, quote)。

    同段（end_block_key 为空或等于 block_key）走旧 _resolve_anchor，与历史完全一致；
    跨段要求起止段按正文块顺序递增，quote 必须等于各段选中文本以换行连接的拼接。
    """
    ek = (end_block_key or "").strip()
    if not ek or ek == block_key:
        display = blocks[block_key]
        if start < 0 or end <= start or end > len(display):
            raise ApiError("VALIDATION_ERROR", 400, "批注位置超出段落")
        s, e, q = _resolve_anchor(display, start, end, quote)
        return s, "", e, q
    if ek not in blocks:
        raise ApiError("VALIDATION_ERROR", 400, "批注段落不合法")
    keys = list(blocks.keys())
    i0, i1 = keys.index(block_key), keys.index(ek)
    if i1 <= i0:
        raise ApiError("VALIDATION_ERROR", 400, "批注跨度不合法")
    first, last = blocks[block_key], blocks[ek]
    if not isinstance(start, int) or not isinstance(end, int):
        raise ApiError("VALIDATION_ERROR", 400, "批注位置不合法")
    if start < 0 or start >= len(first) or end <= 0 or end > len(last):
        raise ApiError("VALIDATION_ERROR", 400, "批注位置超出段落")
    parts = [first[start:]] + [blocks[k] for k in keys[i0 + 1:i1]] + [last[:end]]
    q0 = "\n".join(p for p in parts if p)
    q = (quote or "").strip()
    if not q:
        raise ApiError("VALIDATION_ERROR", 400, "quote 不能为空")
    if q != q0 and q != q0.strip() and re.sub(r"\s+", "", q) != re.sub(r"\s+", "", q0):
        raise ApiError("VALIDATION_ERROR", 400, "选中的原文不在所选段落内")
    return start, ek, end, q0


def _work_filter(work_id: str) -> tuple[str, tuple]:
    if work_id:
        return "work_id = ?", (work_id,)
    return "work_id = ''", ()


_NOTE_WITH_WORK_SQL = """
    SELECT pn.id, pn.profile_id, pn.work_id, pn.block_key, pn.end_block_key, pn.anchor_key, pn.quote,
           pn.author_id, pn.content, pn.verse_links, pn.created_at,
           pn.updated_at, pn.parent_id,
           w.title AS work_title, w.kind AS work_kind,
           w.profile_author AS work_profile_author,
           w.visibility AS work_visibility, w.deleted_at AS work_deleted_at,
           w.author_id AS work_owner
    FROM profile_note pn
    LEFT JOIN profile_work w ON w.id = pn.work_id
"""


def fetch_note_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """全部划线评论（附带所在作品元信息），按时间倒序；旧库缺表返回空。"""
    try:
        return conn.execute(
            _NOTE_WITH_WORK_SQL + " ORDER BY pn.created_at DESC, pn.id DESC"
        ).fetchall()
    except sqlite3.OperationalError:
        return []


def note_is_public(row) -> bool:
    """公开可见性：长文 / 年谱小说素材公开；共建作品须公开且不在回收站。"""
    wid = row["work_id"] or ""
    if wid == "" or wid.startswith("mat:"):
        return True
    if row["work_title"] is None or row["work_deleted_at"]:
        return False
    return row["work_visibility"] == "public"


def note_is_private_own(row, viewer_id: str | None) -> bool:
    """自己的私密作品评论（未进回收站）：只用于本人「已遇」统计，不进公开列表。"""
    if not viewer_id:
        return False
    wid = row["work_id"] or ""
    if wid == "" or wid.startswith("mat:"):
        return False
    if row["work_title"] is None or row["work_deleted_at"]:
        return False
    return (
        row["work_visibility"] == "private"
        and row["work_owner"] == viewer_id
        and row["author_id"] == viewer_id
    )


def note_origin(row) -> dict:
    """评论来源（长文 / 共建作品 / 静态素材）：供诗评、作者页注明来源并深链回原处。"""
    wid = row["work_id"] or ""
    profile_id = row["profile_id"] or ""
    profile = get_profile(profile_id)
    if wid.startswith("mat:"):
        key = wid[4:]
        try:
            from server.materials import MATERIALS
            meta = MATERIALS.get(key) or {}
        except Exception:  # noqa: BLE001
            meta = {}
        return {
            "source_kind": "material",
            "source_title": meta.get("title") or "",
            "material_key": key,
            "profile_author": meta.get("profile_author")
            or (profile or {}).get("author") or profile_id,
        }
    if not wid:
        return {
            "source_kind": "profile",
            "source_title": (profile or {}).get("title") or "",
            "material_key": "",
            "profile_author": (profile or {}).get("author") or profile_id,
        }
    return {
        "source_kind": "work",
        "source_title": row["work_title"] or "",
        "material_key": "",
        "profile_author": row["work_profile_author"]
        or (profile or {}).get("author") or profile_id,
    }


def list_anchors(
    conn: sqlite3.Connection, profile_id: str, work_id: str = ""
) -> dict:
    """按锚点分组汇总想法条数，供正文就地渲染极淡下划线与上标数字。"""
    wsql, wargs = _work_filter(work_id)
    rows = conn.execute(
        f"""
        SELECT anchor_key, MIN(block_key) AS block_key, MIN(start) AS start,
               MIN(end) AS end, MIN(end_block_key) AS end_block_key,
               MIN(quote) AS quote, COUNT(*) AS cnt,
               MIN(created_at) AS first_at
        FROM profile_note
        WHERE profile_id = ? AND {wsql} AND anchor_key != ''
        GROUP BY anchor_key
        ORDER BY first_at, anchor_key
        """,
        (profile_id, *wargs),
    ).fetchall()
    anchors = [
        {
            "anchor_key": r["anchor_key"],
            "block_key": r["block_key"],
            "start": r["start"],
            "end": r["end"],
            "end_block_key": r["end_block_key"] or "",
            "quote": r["quote"],
            "count": r["cnt"],
        }
        for r in rows
    ]
    return {"anchors": anchors, "total": sum(a["count"] for a in anchors)}


def _user_brief(conn: sqlite3.Connection, user_id: str, cache: dict[str, dict]) -> dict:
    if user_id not in cache:
        u = fetch_user(conn, user_id)
        cache[user_id] = {"id": user_id, "nickname": u["nickname"] if u else "匿名"}
    return cache[user_id]


def _clues_for(conn: sqlite3.Connection, text: str) -> list[dict]:
    return extract_clues(text, _clue_context(conn))


def _clue_context(conn: sqlite3.Connection):
    """与树页评论复用同一份按库缓存的线索词表，保证线索 chip 规格一致。"""
    try:
        db_row = conn.execute("PRAGMA database_list").fetchone()
        path = str(db_row[2]) if db_row and db_row[2] else ""
    except Exception:
        path = ""
    return build_context(path) if path else None


def _serialize_note(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    viewer_id: str | None,
    users: dict[str, dict],
    parents: dict[str, sqlite3.Row],
    clue_ctx=None,
) -> dict:
    uid = row["author_id"]
    author = _user_brief(conn, uid, users)
    parent_id = row["parent_id"] or ""
    reply_to = None
    if parent_id:
        parent = parents.get(parent_id)
        if parent is not None:
            reply_to = _user_brief(conn, parent["author_id"], users)
        else:
            reply_to = {"id": parent_id, "nickname": "已删除"}
    created = row["created_at"]
    updated = row["updated_at"] if "updated_at" in row.keys() else ""
    return {
        "id": row["id"],
        "work_id": row["work_id"] if "work_id" in row.keys() else "",
        "parent_id": parent_id,
        "reply_to": reply_to,
        "author": author,
        "content": row["content"],
        "verse_links": parse_verse_links(row),
        "clues": extract_clues(row["content"], clue_ctx),
        "created_at": created,
        "updated_at": updated or created,
        "edited": bool(updated and updated != created),
        "mine": bool(viewer_id and viewer_id == uid),
    }


def _fetch_anchor_rows(
    conn: sqlite3.Connection, profile_id: str, key: str, work_id: str = ""
) -> list[sqlite3.Row]:
    wsql, wargs = _work_filter(work_id)
    rows = conn.execute(
        f"""
        SELECT id, profile_id, work_id, block_key, start, end, end_block_key, quote,
               author_id, content, verse_links, created_at, updated_at, anchor_key, parent_id
        FROM profile_note
        WHERE profile_id = ? AND {wsql} AND anchor_key = ?
        ORDER BY created_at, id
        """,
        (profile_id, *wargs, key),
    ).fetchall()
    if not rows and not work_id:
        # 兼容未回填的旧行：只在这时全表按四元组现算，命中即顺手回填锚点键。
        legacy = conn.execute(
            """
            SELECT id, profile_id, work_id, block_key, start, end, end_block_key, quote,
                   author_id, content, verse_links, created_at, updated_at, anchor_key, parent_id
            FROM profile_note
            WHERE profile_id = ? AND work_id = '' AND anchor_key = ''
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
    return list(rows)


def list_notes(
    conn: sqlite3.Connection,
    profile_id: str,
    key: str,
    viewer_id: str | None = None,
    work_id: str = "",
) -> dict:
    """取某一锚点下的全部想法（含回复），按时间升序。"""
    rows = _fetch_anchor_rows(conn, profile_id, key, work_id)
    if not rows:
        raise ApiError("NOT_FOUND", 404, "这条批注不存在")
    users: dict[str, dict] = {}
    parents = {r["id"]: r for r in rows}
    clue_ctx = _clue_context(conn)
    items = [_serialize_note(conn, r, viewer_id, users, parents, clue_ctx) for r in rows]
    first = rows[0]
    return {
        "anchor": {
            "anchor_key": key,
            "block_key": first["block_key"],
            "start": first["start"],
            "end": first["end"],
            "end_block_key": first["end_block_key"] or "",
            "quote": first["quote"],
            "count": len(items),
        },
        "items": items,
    }


def list_note_groups(
    conn: sqlite3.Connection,
    profile_id: str,
    work_id: str,
    viewer_id: str | None = None,
) -> dict:
    """共建作品全文划线评论汇总：按正文出现顺序分组，含划线句、评论与回复。"""
    wsql, wargs = _work_filter(work_id)
    rows = conn.execute(
        f"""
        SELECT id, profile_id, work_id, block_key, start, end, end_block_key, quote,
               author_id, content, verse_links, created_at, updated_at, anchor_key, parent_id
        FROM profile_note
        WHERE profile_id = ? AND {wsql}
        ORDER BY created_at, id
        """,
        (profile_id, *wargs),
    ).fetchall()
    users: dict[str, dict] = {}
    parents = {r["id"]: r for r in rows}
    clue_ctx = _clue_context(conn)
    by_key: dict[str, dict] = {}
    for r in rows:
        key = r["anchor_key"] or anchor_key(
            profile_id, r["block_key"], r["start"], r["end"], r["quote"], work_id,
            end_block_key=r["end_block_key"] or "",
        )
        if key not in by_key:
            by_key[key] = {
                "anchor_key": key,
                "block_key": r["block_key"],
                "start": r["start"],
                "end": r["end"],
                "end_block_key": r["end_block_key"] or "",
                "quote": r["quote"],
                "items": [],
            }
        by_key[key]["items"].append(
            _serialize_note(conn, r, viewer_id, users, parents, clue_ctx)
        )

    def _order(g: dict) -> tuple[int, int, int, str]:
        """按正文段落顺序排：长文 intro/sN:bN/outro、作品 pN、素材 bN。"""
        key = g["block_key"] or ""
        start = g["start"] or 0
        m = re.fullmatch(r"p(\d+)|b(\d+)", key)
        if m:
            return (0, int(m.group(1) or m.group(2)), start, g["anchor_key"])
        m = re.fullmatch(r"intro:(\d+)", key)
        if m:
            return (-1, int(m.group(1)), start, g["anchor_key"])
        m = re.fullmatch(r"s(\d+):b(\d+)", key)
        if m:
            return (int(m.group(1)), int(m.group(2)), start, g["anchor_key"])
        m = re.fullmatch(r"outro:(\d+)", key)
        if m:
            return (9999, int(m.group(1)), start, g["anchor_key"])
        return (0, 0, start, g["anchor_key"])

    groups = sorted(by_key.values(), key=_order)
    for g in groups:
        g["count"] = len(g["items"])
    return {"total": sum(g["count"] for g in groups), "groups": groups}


def _validate_content(content: str) -> str:
    text = (content or "").strip()
    if not text or len(text) > MAX_NOTE_LEN:
        raise ApiError("VALIDATION_ERROR", 400, "想法需为 1–1000 字")
    return text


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
    work_id: str = "",
    blocks: dict[str, str] | None = None,
    parent_id: str = "",
    end_block_key: str = "",
) -> dict:
    """追加一条批注；校验锚点合法（支持跨段），识别诗句挂链。"""
    if not work_id and get_profile(profile_id) is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的长文")
    if blocks is None:
        blocks = block_map(profile_id)
    if block_key not in blocks:
        raise ApiError("VALIDATION_ERROR", 400, "批注段落不合法")
    text = _validate_content(content)
    if not isinstance(start, int) or not isinstance(end, int) or start < 0 or end <= 0:
        raise ApiError("VALIDATION_ERROR", 400, "批注位置不合法")
    s, ek, e, q = _resolve_span(blocks, block_key, start, end, end_block_key, quote)
    note_id = new_id("pnt_")
    created_at = now_iso()
    key = anchor_key(profile_id, block_key, s, e, q, work_id=work_id, end_block_key=ek)
    conn.execute(
        """
        INSERT INTO profile_note
            (id, profile_id, work_id, block_key, start, end, end_block_key, quote,
             author_id, content, verse_links, created_at, updated_at, anchor_key, parent_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            note_id, profile_id, work_id, block_key, s, e, ek, q, user_id, text,
            json.dumps(verse_links or [], ensure_ascii=False), created_at,
            created_at, key, parent_id,
        ),
    )
    conn.commit()
    u = fetch_user(conn, user_id)
    return {
        "id": note_id,
        "work_id": work_id,
        "anchor_key": key,
        "block_key": block_key,
        "start": s,
        "end": e,
        "end_block_key": ek,
        "quote": q,
        "parent_id": parent_id,
        "reply_to": None,
        "author": {"id": user_id, "nickname": u["nickname"] if u else "匿名"},
        "content": text,
        "verse_links": verse_links or [],
        "clues": _clues_for(conn, text),
        "created_at": created_at,
        "updated_at": created_at,
        "edited": False,
        "mine": True,
    }


def _fetch_note_scoped(
    conn: sqlite3.Connection,
    note_id: str,
    profile_id: str | None = None,
    work_id: str | None = None,
) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM profile_note WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        raise ApiError("NOT_FOUND", 404, "这条批注不存在")
    if profile_id is not None and row["profile_id"] != profile_id:
        raise ApiError("NOT_FOUND", 404, "这条批注不存在")
    if work_id is not None and (row["work_id"] or "") != work_id:
        raise ApiError("NOT_FOUND", 404, "这条批注不存在")
    return row


def add_reply(
    conn: sqlite3.Connection,
    parent_note_id: str,
    user_id: str,
    content: str,
    verse_links: list[dict] | None = None,
    profile_id: str | None = None,
    work_id: str | None = None,
) -> dict:
    """在一条评论下回复：继承原锚点，只新增内容与 parent_id。"""
    parent = _fetch_note_scoped(conn, parent_note_id, profile_id=profile_id, work_id=work_id)
    text = _validate_content(content)
    note_id = new_id("pnt_")
    created_at = now_iso()
    conn.execute(
        """
        INSERT INTO profile_note
            (id, profile_id, work_id, block_key, start, end, end_block_key, quote,
             author_id, content, verse_links, created_at, updated_at, anchor_key, parent_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            note_id, parent["profile_id"], parent["work_id"] or "", parent["block_key"],
            parent["start"], parent["end"], parent["end_block_key"] or "",
            parent["quote"], user_id, text,
            json.dumps(verse_links or [], ensure_ascii=False), created_at,
            created_at, parent["anchor_key"], parent_note_id,
        ),
    )
    conn.commit()
    u = fetch_user(conn, user_id)
    pu = fetch_user(conn, parent["author_id"])
    return {
        "id": note_id,
        "work_id": parent["work_id"] or "",
        "anchor_key": parent["anchor_key"],
        "block_key": parent["block_key"],
        "start": parent["start"],
        "end": parent["end"],
        "end_block_key": parent["end_block_key"] or "",
        "quote": parent["quote"],
        "parent_id": parent_note_id,
        "reply_to": {
            "id": parent["author_id"],
            "nickname": pu["nickname"] if pu else "匿名",
        },
        "author": {"id": user_id, "nickname": u["nickname"] if u else "匿名"},
        "content": text,
        "verse_links": verse_links or [],
        "clues": _clues_for(conn, text),
        "created_at": created_at,
        "updated_at": created_at,
        "edited": False,
        "mine": True,
    }


def edit_note(
    conn: sqlite3.Connection,
    note_id: str,
    user_id: str,
    content: str,
    verse_links: list[dict] | None = None,
    profile_id: str | None = None,
    work_id: str | None = None,
) -> dict:
    """作者编辑自己的评论正文；锚点、归属、发布时间保持不动。"""
    row = _fetch_note_scoped(conn, note_id, profile_id=profile_id, work_id=work_id)
    if row["author_id"] != user_id:
        raise ApiError("FORBIDDEN", 403, "只能编辑自己写的评论")
    text = _validate_content(content)
    updated_at = now_iso()
    links = verse_links if verse_links is not None else parse_verse_links(row)
    conn.execute(
        "UPDATE profile_note SET content = ?, verse_links = ?, updated_at = ? WHERE id = ?",
        (text, json.dumps(links, ensure_ascii=False), updated_at, note_id),
    )
    conn.commit()
    return {
        "id": note_id,
        "work_id": row["work_id"] or "",
        "anchor_key": row["anchor_key"],
        "content": text,
        "verse_links": links,
        "clues": _clues_for(conn, text),
        "created_at": row["created_at"],
        "updated_at": updated_at,
        "edited": bool(updated_at != row["created_at"]),
        "mine": True,
    }


def delete_note(
    conn: sqlite3.Connection,
    note_id: str,
    user_id: str,
    profile_id: str | None = None,
    work_id: str | None = None,
) -> None:
    """作者删除自己的评论；其下属回复保留并上浮到被删评论的上一级。"""
    row = _fetch_note_scoped(conn, note_id, profile_id=profile_id, work_id=work_id)
    if row["author_id"] != user_id:
        raise ApiError("FORBIDDEN", 403, "只能删除自己写的评论")
    # 保留别人在下面写的回复：把直接子回复接到被删评论的父级；原先就是顶层则升为顶层。
    conn.execute(
        "UPDATE profile_note SET parent_id = ? WHERE parent_id = ?",
        (row["parent_id"] or "", note_id),
    )
    conn.execute("DELETE FROM profile_note WHERE id = ?", (note_id,))
    conn.commit()


def delete_work_notes(conn: sqlite3.Connection, work_id: str) -> None:
    """作品删除时一并清理其上的批注。"""
    conn.execute("DELETE FROM profile_note WHERE work_id = ?", (work_id,))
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
    rows = fetch_note_rows(conn)
    users: dict[str, dict] = {}
    out: list[dict] = []
    for r in reversed(rows):
        if not note_is_public(r):
            continue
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
                "verse_links": links,
                "clues": extract_clues(r["content"], _clue_context(conn)),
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
