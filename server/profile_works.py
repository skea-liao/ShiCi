"""人物志「诗词共建」：用户上传关于人物的文章、小说、评论等作品。

- 作品公开或仅自己可见（可控展示范围）；作者可以编辑、删除自己的作品；
- 每篇作品按自然段保存，段落 key 为 p0/p1……，供划线与评论锚定；
- 编辑正文时尝试按原句重定位已有批注，确实找不到的旧批注才清理；
- 作品删除时同步清理其批注；公开作品的所有访客可读，写入/编辑/回复需登录。
"""

from __future__ import annotations

import json
import re
import sqlite3

from server.db import db_path, fetch_user
from server.errors import ApiError
from server.ids import new_id, now_iso
from server.profile_notes import (
    _resolve_anchor,
    anchor_key,
    delete_work_notes,
    work_block_map,
)
from server.profiles_data import get_profile

WORK_KINDS: dict[str, str] = {
    "article": "文章",
    "novel": "小说",
    "comment": "评论",
    "essay": "随笔",
    "other": "其他",
}
WORK_VISIBILITY = ("public", "private")
MAX_TITLE = 100
MAX_SUMMARY = 300
MAX_CONTENT = 50000
MAX_PARAGRAPHS = 2000
ALLOWED_WORK_STYLES = (
    "p", "hero", "subtitle", "tagline", "label", "toc", "chapter-label",
    "chapter-title", "chapter-meta", "callout", "poem-index", "poem-title",
    "poem-meta", "verse", "note", "section-title", "end",
)


def profile_id_for(author: str) -> str:
    """人物志里的稳定归属键：已有策展长文用其 id，其余人物用作者名。"""
    data = get_profile(author)
    return data["id"] if data else author


def normalize_paragraphs(content: str) -> list[str]:
    raw = str(content or "").replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [line.strip() for line in raw.split("\n") if line.strip()]
    if not paragraphs:
        raise ApiError("VALIDATION_ERROR", 400, "正文不能为空")
    if len(paragraphs) > MAX_PARAGRAPHS:
        raise ApiError("VALIDATION_ERROR", 400, f"正文段落不能超过 {MAX_PARAGRAPHS} 段")
    if sum(len(p) for p in paragraphs) > MAX_CONTENT:
        raise ApiError("VALIDATION_ERROR", 400, f"正文不能超过 {MAX_CONTENT} 字")
    return paragraphs


def _clean_title(title: str) -> str:
    value = str(title or "").strip()
    if not value or len(value) > MAX_TITLE:
        raise ApiError("VALIDATION_ERROR", 400, f"标题需为 1–{MAX_TITLE} 字")
    return value


def _clean_kind(kind: str) -> str:
    if kind not in WORK_KINDS:
        raise ApiError("VALIDATION_ERROR", 400, "作品类型不合法")
    return kind


def _clean_visibility(value: str) -> str:
    if value not in WORK_VISIBILITY:
        raise ApiError("VALIDATION_ERROR", 400, "展示范围不合法")
    return value


def _clean_summary(summary: str, paragraphs: list[str]) -> str:
    value = str(summary or "").strip()
    if len(value) > MAX_SUMMARY:
        raise ApiError("VALIDATION_ERROR", 400, f"简介不能超过 {MAX_SUMMARY} 字")
    if not value:
        value = "".join(paragraphs)[:90]
    return value


def _parse_paragraphs(raw: str) -> list[str]:
    try:
        data = json.loads(raw or "[]")
    except (ValueError, TypeError):
        return []
    return [str(x) for x in data if str(x).strip()] if isinstance(data, list) else []


def _parse_styles(raw: str) -> list[str]:
    try:
        data = json.loads(raw or "[]")
    except (ValueError, TypeError):
        return []
    return [str(x) for x in data] if isinstance(data, list) else []


def normalize_styles(styles: list[str] | None, count: int) -> list[str]:
    """段落样式与正文逐段对齐；未知样式回退为普通段落。"""
    source = list(styles) if isinstance(styles, list) else []
    out: list[str] = []
    for i in range(count):
        value = str(source[i] or "").strip() if i < len(source) else ""
        out.append(value if value in ALLOWED_WORK_STYLES else "p")
    return out


def _parse_link_map(raw: str) -> dict:
    try:
        data = json.loads(raw or "{}")
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


_VERSE_SENTENCE_SPLIT = re.compile(r"[。！？；!?;\n]+")
_VERSE_CLAUSE_SPLIT = re.compile(r"[。！？；!?;，,、：:\n]+")


def _compact_verse_link(start: int, end: int, row, text: str, clean_title) -> dict:
    return {
        "start": int(start),
        "end": int(end),
        "verse_id": row["verse_id"],
        "poem_id": row["poem_id"],
        "author": row["author"] or "",
        "title": clean_title(row["title"] or ""),
        "content": row["content"] or "",
        "text": text[int(start):int(end)],
    }


def _trim_span(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _fallback_verse_links(links: list[dict], index, text: str, clean_title) -> list[dict]:
    """detect 漏掉整行短句（如「转朱阁，低绮户，照无眠」每段不足 4 字）时，
    按整行/整句规范化后精确匹配补链；只认库中逐字一致的整句，不做模糊猜测。"""
    from scripts.poetry_search import VERSE_ALIASES

    def match(span_text: str):
        query = index._prepare(span_text)
        if len(query) < 4:
            return None
        try:
            return index._pick_best_verse(VERSE_ALIASES.get(query, query))
        except Exception:  # noqa: BLE001
            return None

    if not links:
        start, end = _trim_span(text, 0, len(text))
        row = match(text[start:end])
        if row is not None:
            return [_compact_verse_link(start, end, row, text, clean_title)]
    out = list(links)

    def spans_by(pattern):
        spans: list[tuple[int, int]] = []
        cursor = 0
        for sep in pattern.finditer(text):
            if sep.start() > cursor:
                spans.append((cursor, sep.start()))
            cursor = sep.end()
        if cursor < len(text):
            spans.append((cursor, len(text)))
        return spans

    # 先按整句匹配，整句仍有缺口再按分句补（仍要求逐字一致，短语不足 4 字不猜）
    for pattern in (_VERSE_SENTENCE_SPLIT, _VERSE_CLAUSE_SPLIT):
        for raw_start, raw_end in spans_by(pattern):
            start, end = _trim_span(text, raw_start, raw_end)
            if end - start < 4:
                continue
            if any(link["start"] < end and link["end"] > start for link in out):
                continue
            row = match(text[start:end])
            if row is not None:
                out.append(_compact_verse_link(start, end, row, text, clean_title))
    out.sort(key=lambda link: link["start"])
    return out


def detect_verse_links(paragraphs: list[str], styles: list[str]) -> dict:
    """识别所有正文段落里引用的诗句（与写作时停笔识别同一口径，整句溯源全诗）。"""
    targets = [
        (i, text, style) for i, (text, style) in enumerate(zip(paragraphs, styles))
        if len(text.strip()) >= 4
    ]
    if not targets:
        return {}
    try:
        from scripts.poetry_search import VerseIndex, clean_title
        index = VerseIndex(db_path())
    except Exception:  # noqa: BLE001 - 诗句库不可用时不影响作品发布
        return {}
    out: dict[str, list[dict]] = {}
    try:
        for i, text, style in targets:
            try:
                links = index.detect(text, limit=4 if style == "verse" else 3)
            except Exception:  # noqa: BLE001
                continue
            compact = []
            for link in links:
                if link.get("start") is None or link.get("end") is None:
                    continue
                compact.append({
                    "start": int(link["start"]),
                    "end": int(link["end"]),
                    "verse_id": link.get("verse_id", ""),
                    "poem_id": link.get("poem_id", ""),
                    "author": link.get("author", ""),
                    "title": link.get("title", ""),
                    "content": link.get("content", ""),
                    "text": link.get("text", ""),
                })
            try:
                compact = _fallback_verse_links(compact, index, text, clean_title)
            except Exception:  # noqa: BLE001
                pass
            if compact:
                out[f"p{i}"] = compact
    finally:
        try:
            index.close()
        except Exception:  # noqa: BLE001
            pass
    return out


def _work_dict(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    viewer_id: str | None,
    detail: bool = False,
) -> dict:
    u = fetch_user(conn, row["author_id"])
    paragraphs = _parse_paragraphs(row["paragraphs"])
    styles = normalize_styles(_parse_styles(row["styles"]), len(paragraphs))
    note_count = conn.execute(
        "SELECT COUNT(*) FROM profile_note WHERE work_id = ?", (row["id"],)
    ).fetchone()[0]
    kind = row["kind"] if row["kind"] in WORK_KINDS else "other"
    base = {
        "id": row["id"],
        "profile_id": row["profile_id"],
        "profile_author": row["profile_author"],
        "creator": {"id": row["author_id"], "nickname": u["nickname"] if u else "匿名"},
        "kind": kind,
        "kind_label": WORK_KINDS[kind],
        "title": row["title"],
        "summary": row["summary"],
        "excerpt": "".join(paragraphs)[:110],
        "char_count": sum(len(p) for p in paragraphs),
        "paragraph_count": len(paragraphs),
        "visibility": row["visibility"],
        "deleted_at": row["deleted_at"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "edited": bool(row["updated_at"] and row["updated_at"] != row["created_at"]),
        "mine": bool(viewer_id and viewer_id == row["author_id"]),
        "can_edit": bool(viewer_id and viewer_id == row["author_id"]),
        "note_count": note_count,
    }
    if detail:
        link_map = _parse_link_map(row["verse_links"])
        base["paragraphs"] = [
            {
                "block_key": f"p{i}",
                "text": text,
                "style": styles[i],
                "verse_links": link_map.get(f"p{i}", []),
            }
            for i, text in enumerate(paragraphs)
        ]
        # 供前端与长文一样就地渲染划线锚点。
        base["note_anchors"] = _work_anchors(conn, row["id"])
    return base


def _work_anchors(conn: sqlite3.Connection, work_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT anchor_key, MIN(block_key) AS block_key, MIN(start) AS start,
               MIN(end) AS end, MIN(quote) AS quote, COUNT(*) AS cnt,
               MIN(created_at) AS first_at
        FROM profile_note
        WHERE work_id = ? AND anchor_key != ''
        GROUP BY anchor_key
        ORDER BY first_at, anchor_key
        """,
        (work_id,),
    ).fetchall()
    return [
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


def _visible_clause(viewer_id: str | None) -> tuple[str, tuple]:
    """公开作品与自己的私密作品可见；回收站里的作品一律不在普通列表/搜索出现。"""
    if viewer_id:
        return "(w.deleted_at = '' AND (w.visibility = 'public' OR w.author_id = ?))", (viewer_id,)
    return "w.deleted_at = '' AND w.visibility = 'public'", ()


def search_works(
    conn: sqlite3.Connection,
    q: str,
    viewer_id: str | None = None,
    limit: int = 6,
) -> dict:
    """按标题 / 简介 / 人物 / 正文检索公开共建作品（登录者也能搜到自己的私密作品）。

    相关性规则：标题 / 人物 / 简介优先于正文；单字查询不扫正文——两万字长文
    几乎包含所有常用字（搜「酒」「雪」都能命中《苏轼100首经典诗词》），会把
    一篇长文顶到任意关键词的结果最前面。正文仅在两字及以上查询时参与。
    """
    query = str(q or "").strip()
    if not query:
        return {"total": 0, "items": []}
    clause, vargs = _visible_clause(viewer_id)
    like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    meta = (
        "w.title LIKE ? ESCAPE '\\' OR w.summary LIKE ? ESCAPE '\\' "
        "OR w.profile_author LIKE ? ESCAPE '\\'"
    )
    if len(query) >= 2:
        cond = f"{clause} AND ({meta} OR w.paragraphs LIKE ? ESCAPE '\\')"
        args = (*vargs, like, like, like, like)
    else:
        cond = f"{clause} AND ({meta})"
        args = (*vargs, like, like, like)
    total = conn.execute(
        f"SELECT COUNT(*) FROM profile_work w WHERE {cond}", args
    ).fetchone()[0]
    limit = max(1, min(20, int(limit)))
    rows = conn.execute(
        f"""
        SELECT w.* FROM profile_work w
        WHERE {cond}
        ORDER BY CASE
            WHEN w.title LIKE ? ESCAPE '\\' THEN 0
            WHEN w.profile_author LIKE ? ESCAPE '\\' THEN 1
            WHEN w.summary LIKE ? ESCAPE '\\' THEN 2
            WHEN w.paragraphs LIKE ? ESCAPE '\\' THEN 3
            ELSE 4
        END, w.created_at DESC, w.id DESC
        LIMIT ?
        """,
        (*args, like, like, like, like, limit),
    ).fetchall()
    return {"total": total, "items": [_work_dict(conn, r, viewer_id) for r in rows]}


def list_works(
    conn: sqlite3.Connection,
    profile_author: str | None = None,
    kind: str | None = None,
    viewer_id: str | None = None,
    offset: int = 0,
    limit: int = 20,
    mine: bool = False,
) -> dict:
    """列出公开作品；登录用户额外能看到自己的私密作品（不含回收站）。"""
    where = ["w.deleted_at = ''"]
    args: list[object] = []
    if mine:
        if not viewer_id:
            raise ApiError("UNAUTHORIZED", 401, "请先登录")
        where.append("w.author_id = ?")
        args.append(viewer_id)
    else:
        clause, cargs = _visible_clause(viewer_id)
        where.append(clause)
        args.extend(cargs)
    if profile_author:
        where.append("w.profile_author = ?")
        args.append(profile_author)
    if kind:
        if kind not in WORK_KINDS:
            raise ApiError("VALIDATION_ERROR", 400, "作品类型不合法")
        where.append("w.kind = ?")
        args.append(kind)
    cond = " AND ".join(where) if where else "1=1"
    total = conn.execute(
        f"SELECT COUNT(*) FROM profile_work w WHERE {cond}", tuple(args)
    ).fetchone()[0]
    offset = max(0, int(offset))
    limit = max(1, min(50, int(limit)))
    rows = conn.execute(
        f"""
        SELECT w.* FROM profile_work w
        WHERE {cond}
        ORDER BY w.created_at DESC, w.id DESC
        LIMIT ? OFFSET ?
        """,
        (*args, limit, offset),
    ).fetchall()
    annotation_total = conn.execute(
        "SELECT COUNT(*) FROM profile_note WHERE anchor_key != ''"
    ).fetchone()[0]
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "annotation_total": annotation_total,
        "items": [_work_dict(conn, r, viewer_id) for r in rows],
    }


def _row_if_visible(conn: sqlite3.Connection, work_id: str, viewer_id: str | None) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM profile_work WHERE id = ?", (work_id,)).fetchone()
    if row is None:
        raise ApiError("NOT_FOUND", 404, "这篇共建作品不存在或仅作者可见")
    if row["deleted_at"]:
        if viewer_id and row["author_id"] == viewer_id:
            raise ApiError("NOT_FOUND", 404, "这篇作品在回收站里，可到「我的 › 回收站」恢复")
        raise ApiError("NOT_FOUND", 404, "这篇共建作品不存在或仅作者可见")
    if row["visibility"] != "public" and row["author_id"] != viewer_id:
        raise ApiError("NOT_FOUND", 404, "这篇共建作品不存在或仅作者可见")
    return row


def get_work(conn: sqlite3.Connection, work_id: str, viewer_id: str | None = None) -> dict:
    row = _row_if_visible(conn, work_id, viewer_id)
    return _work_dict(conn, row, viewer_id, detail=True)


def get_work_blocks(conn: sqlite3.Connection, work_id: str, viewer_id: str | None = None) -> tuple[sqlite3.Row, dict[str, str]]:
    """取作品行与其可批注段落；用于评论写入与作品边界校验。"""
    row = _row_if_visible(conn, work_id, viewer_id)
    return row, work_block_map(_parse_paragraphs(row["paragraphs"]))


def create_work(
    conn: sqlite3.Connection,
    profile_author: str,
    user_id: str,
    kind: str,
    title: str,
    summary: str,
    content: str,
    visibility: str = "public",
    styles: list[str] | None = None,
) -> dict:
    author = str(profile_author or "").strip()
    if not author or len(author) > 40:
        raise ApiError("VALIDATION_ERROR", 400, "人物名不合法")
    kind = _clean_kind(kind)
    title = _clean_title(title)
    paragraphs = normalize_paragraphs(content)
    if styles is not None and len(styles) != len(paragraphs):
        raise ApiError("VALIDATION_ERROR", 400, "段落格式数量与正文不一致")
    resolved_styles = normalize_styles(styles, len(paragraphs))
    summary = _clean_summary(summary, paragraphs)
    visibility = _clean_visibility(visibility)
    verse_links = detect_verse_links(paragraphs, resolved_styles)
    work_id = new_id("wrk_")
    now = now_iso()
    conn.execute(
        """
        INSERT INTO profile_work
            (id, profile_id, profile_author, author_id, kind, title, summary,
             paragraphs, styles, verse_links, visibility, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            work_id, profile_id_for(author), author, user_id, kind, title, summary,
            json.dumps(paragraphs, ensure_ascii=False),
            json.dumps(resolved_styles, ensure_ascii=False),
            json.dumps(verse_links, ensure_ascii=False),
            visibility, now, now,
        ),
    )
    conn.commit()
    return get_work(conn, work_id, user_id)


def _reconcile_notes(
    conn: sqlite3.Connection,
    work_id: str,
    profile_id: str,
    new_blocks: dict[str, str],
) -> int:
    """正文编辑后按原 quote 重定位已有批注；无法溯源才清理，返回清理条数。"""
    rows = conn.execute(
        """
        SELECT id, block_key, start, end, quote, anchor_key
        FROM profile_note WHERE work_id = ?
        ORDER BY created_at, id
        """,
        (work_id,),
    ).fetchall()
    groups: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        groups.setdefault(row["anchor_key"], []).append(row)
    removed = 0
    for group in groups.values():
        first = group[0]
        quote = first["quote"]
        candidates = [first["block_key"]] + [k for k in new_blocks if k != first["block_key"]]
        found = None
        for block_key in candidates:
            display = new_blocks.get(block_key)
            if display is None:
                continue
            try:
                s, e, q = _resolve_anchor(display, first["start"], first["end"], quote)
            except ApiError:
                continue
            found = (block_key, s, e, q)
            break
        if found is None:
            ids = [r["id"] for r in group]
            conn.executemany("DELETE FROM profile_note WHERE id = ?", [(i,) for i in ids])
            removed += len(ids)
            continue
        block_key, s, e, q = found
        new_key = anchor_key(profile_id, block_key, s, e, q, work_id=work_id)
        for row in group:
            conn.execute(
                """
                UPDATE profile_note
                SET block_key = ?, start = ?, end = ?, quote = ?, anchor_key = ?
                WHERE id = ?
                """,
                (block_key, s, e, q, new_key, row["id"]),
            )
    return removed


def update_work(
    conn: sqlite3.Connection,
    work_id: str,
    user_id: str,
    *,
    profile_author: str | None = None,
    kind: str | None = None,
    title: str | None = None,
    summary: str | None = None,
    content: str | None = None,
    styles: list[str] | None = None,
    visibility: str | None = None,
) -> dict:
    row = conn.execute("SELECT * FROM profile_work WHERE id = ?", (work_id,)).fetchone()
    if row is None:
        raise ApiError("NOT_FOUND", 404, "这篇共建作品不存在")
    if row["author_id"] != user_id:
        raise ApiError("FORBIDDEN", 403, "只能编辑自己上传的作品")
    if row["deleted_at"]:
        raise ApiError("NOT_FOUND", 404, "这篇作品在回收站里，请先恢复再编辑")
    new_kind = _clean_kind(kind) if kind is not None else row["kind"]
    new_title = _clean_title(title) if title is not None else row["title"]
    if profile_author is not None:
        new_author = str(profile_author or "").strip()
        if not new_author or len(new_author) > 40:
            raise ApiError("VALIDATION_ERROR", 400, "人物名不合法")
        new_profile_id = profile_id_for(new_author)
    else:
        new_author = row["profile_author"]
        new_profile_id = row["profile_id"]
    paragraphs = _parse_paragraphs(row["paragraphs"])
    old_styles = normalize_styles(_parse_styles(row["styles"]), len(paragraphs))
    content_changed = content is not None
    if content_changed:
        paragraphs = normalize_paragraphs(content)
    if styles is not None and len(styles) != len(paragraphs):
        raise ApiError("VALIDATION_ERROR", 400, "段落格式数量与正文不一致")
    if styles is not None:
        new_styles = normalize_styles(styles, len(paragraphs))
    elif content_changed:
        new_styles = ["p"] * len(paragraphs)
    else:
        new_styles = normalize_styles(old_styles, len(paragraphs))
    if content_changed or styles is not None:
        verse_links = detect_verse_links(paragraphs, new_styles)
    else:
        verse_links = _parse_link_map(row["verse_links"])
    new_summary = (
        _clean_summary(summary, paragraphs) if summary is not None else row["summary"]
    )
    new_visibility = (
        _clean_visibility(visibility) if visibility is not None else row["visibility"]
    )
    now = now_iso()
    conn.execute(
        """
        UPDATE profile_work
        SET profile_id = ?, profile_author = ?, kind = ?, title = ?, summary = ?,
            paragraphs = ?, styles = ?, verse_links = ?, visibility = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            new_profile_id, new_author, new_kind, new_title, new_summary,
            json.dumps(paragraphs, ensure_ascii=False),
            json.dumps(new_styles, ensure_ascii=False),
            json.dumps(verse_links, ensure_ascii=False),
            new_visibility, now, work_id,
        ),
    )
    if new_profile_id != row["profile_id"]:
        # 改挂到另一个人物：作品评论的归属与锚点键都要跟着人物 id 迁移。
        note_rows = conn.execute(
            "SELECT id, block_key, start, end, quote FROM profile_note WHERE work_id = ?",
            (work_id,),
        ).fetchall()
        for note in note_rows:
            new_key = anchor_key(
                new_profile_id,
                note["block_key"],
                note["start"],
                note["end"],
                note["quote"],
                work_id=work_id,
            )
            conn.execute(
                "UPDATE profile_note SET profile_id = ?, anchor_key = ? WHERE id = ?",
                (new_profile_id, new_key, note["id"]),
            )
    if content_changed:
        _reconcile_notes(conn, work_id, new_profile_id, work_block_map(paragraphs))
    conn.commit()
    return get_work(conn, work_id, user_id)


def delete_work(conn: sqlite3.Connection, work_id: str, user_id: str) -> None:
    """软删除：移入回收站，作品与划线评论先保留，可恢复；彻底删除走 purge_work。"""
    row = conn.execute(
        "SELECT author_id, deleted_at FROM profile_work WHERE id = ?", (work_id,)
    ).fetchone()
    if row is None:
        raise ApiError("NOT_FOUND", 404, "这篇共建作品不存在")
    if row["author_id"] != user_id:
        raise ApiError("FORBIDDEN", 403, "只能删除自己上传的作品")
    if row["deleted_at"]:
        return
    conn.execute(
        "UPDATE profile_work SET deleted_at = ? WHERE id = ?", (now_iso(), work_id)
    )
    conn.commit()


def list_recycled_works(
    conn: sqlite3.Connection, user_id: str, limit: int = 50
) -> dict:
    """作者自己的作品回收站：按删除时间倒序，仅本人可见。"""
    limit = max(1, min(50, int(limit)))
    total = conn.execute(
        "SELECT COUNT(*) FROM profile_work WHERE author_id = ? AND deleted_at != ''",
        (user_id,),
    ).fetchone()[0]
    rows = conn.execute(
        """
        SELECT * FROM profile_work
        WHERE author_id = ? AND deleted_at != ''
        ORDER BY deleted_at DESC, id DESC
        LIMIT ?
        """,
        (user_id, limit),
    ).fetchall()
    return {"total": total, "items": [_work_dict(conn, r, user_id) for r in rows]}


def restore_work(conn: sqlite3.Connection, work_id: str, user_id: str) -> dict:
    """从回收站恢复作品（连同原有划线评论与诗句链接）。"""
    row = conn.execute(
        "SELECT author_id, deleted_at FROM profile_work WHERE id = ?", (work_id,)
    ).fetchone()
    if row is None:
        raise ApiError("NOT_FOUND", 404, "这篇共建作品不存在")
    if row["author_id"] != user_id:
        raise ApiError("FORBIDDEN", 403, "只能恢复自己上传的作品")
    if row["deleted_at"]:
        conn.execute("UPDATE profile_work SET deleted_at = '' WHERE id = ?", (work_id,))
        conn.commit()
    return get_work(conn, work_id, user_id)


def purge_work(conn: sqlite3.Connection, work_id: str, user_id: str) -> None:
    """彻底删除回收站里的作品，连同其划线评论一并清理；不可恢复。"""
    row = conn.execute(
        "SELECT author_id, deleted_at FROM profile_work WHERE id = ?", (work_id,)
    ).fetchone()
    if row is None:
        raise ApiError("NOT_FOUND", 404, "这篇共建作品不存在")
    if row["author_id"] != user_id:
        raise ApiError("FORBIDDEN", 403, "只能删除自己上传的作品")
    if not row["deleted_at"]:
        raise ApiError("VALIDATION_ERROR", 400, "请先将作品移入回收站再彻底删除")
    delete_work_notes(conn, work_id)
    conn.execute("DELETE FROM profile_work WHERE id = ?", (work_id,))
    conn.commit()
