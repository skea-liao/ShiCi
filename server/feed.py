"""发现页聚合：今日一树、动人一评、全部公共树、按意象逛。

只读、匿名可用；精选均为确定性规则，无模型、无随机，随内容增长自动更新。
"""

from __future__ import annotations

import json
import re
import sqlite3

from scripts.poetry_search import fold_key
from server.clues import extract_clues_from_path
from server.db import fetch_user, fetch_verse
from server.themes import latest_settled_date, theme_page
from server.trees import _db_path_of, public_stats

_END = re.compile(r"[。！？!?；;]$")
_PUNCT = re.compile(r"[，。！？；、：,.!?;:\s]")


def _completed_verse(verse: dict) -> str:
    """与前端 completeVerse 一致：把半句按整诗段落补成完整语义句。"""
    raw = (verse.get("content") or "").strip()
    paras = verse.get("paragraphs") or []
    if not raw or not isinstance(paras, list) or not paras:
        return raw
    s = _PUNCT.sub("", raw)
    idx = next(
        (i for i, p in enumerate(paras) if _PUNCT.sub("", str(p)) == s or _PUNCT.sub("", str(p)).startswith(s)),
        -1,
    )
    if idx < 0:
        idx = next((i for i, p in enumerate(paras) if s in _PUNCT.sub("", str(p))), -1)
    if idx < 0:
        return raw
    end = idx
    tail = str(paras[end] or "").strip()
    while end + 1 < len(paras) and not _END.search(tail):
        end += 1
        tail += str(paras[end] or "").strip()
    start = idx
    head = ""
    while start - 1 >= 0 and not _END.search(str(paras[start - 1] or "").strip()):
        start -= 1
        head = str(paras[start] or "").strip() + head
    return (head + tail) or raw


def _root_key(verse: dict) -> str:
    """同诗指纹：繁简归一后的完整语义句，用于合并重复收录起的树。"""
    return fold_key(_completed_verse(verse)) or fold_key(verse.get("content") or "")


def _comment_key(text: str) -> str:
    """评论指纹：去标点 + 繁简归一，用于跨区块去除同一条评论。"""
    return fold_key(_PUNCT.sub("", text or ""))


def _root_of(conn: sqlite3.Connection, verse_id: str | None) -> dict:
    verse = fetch_verse(conn, verse_id) if verse_id else None
    if not verse:
        return {
            "verse_id": verse_id or "",
            "title": "",
            "author": "",
            "content": "",
            "paragraphs": [],
        }
    return {
        "verse_id": verse_id or "",
        "title": verse["title"],
        "author": verse["author"],
        "content": verse["content"],
        "paragraphs": verse["paragraphs"],
    }


def _nickname(conn: sqlite3.Connection, user_id: str | None) -> str:
    if not user_id:
        return "匿名"
    user = fetch_user(conn, user_id)
    return user["nickname"] if user else "匿名"


def _public_trees(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM tree WHERE visibility = 'public'").fetchall()
    items = []
    for tree in rows:
        stats = public_stats(conn, tree)
        notes = conn.execute(
            """
            SELECT content, author_id FROM node
            WHERE tree_id = ? AND status = 'visible'
            ORDER BY created_at DESC, id DESC
            """,
            (tree["id"],),
        ).fetchall()
        # 优先取够分量的一条作预览，避免恰好露出「好」「边塞诗人有哪些呢」这类应付句
        last = next(
            (
                n for n in notes
                if len((n["content"] or "").strip()) >= 30
                and sum((n["content"] or "").count(p) for p in "，。！？；、") >= 2
            ),
            notes[0] if notes else None,
        )
        activity = round(stats["public_nodes"] * 0.6 + stats["participants"] * 0.4, 2)
        root = _root_of(conn, tree["root_verse_id"])
        items.append(
            {
                "_key": _root_key(root),
                "tree_id": tree["id"],
                "owner": {"id": tree["owner_id"], "nickname": _nickname(conn, tree["owner_id"])},
                "root": root,
                "public_nodes": stats["public_nodes"],
                "participants": stats["participants"],
                "last_active_at": stats["last_active_at"],
                "created_at": tree["created_at"],
                "activity": activity,
                "last_note": {
                    "content": (last["content"] or "") if last else "",
                    "author": _nickname(conn, last["author_id"]) if last else "",
                } if last and last["content"] else None,
            }
        )

    # 同一句诗可能因繁简/异文重复收录被起成多棵树，展示层按同诗指纹合并，
    # 只保留最有分量的一棵（预览质量优先，其次活跃度/接力数/时间），不改原始库。
    def _note_weight(item):
        text = (item["last_note"] or {}).get("content", "")
        rich = 1 if len(text) >= 30 and sum(text.count(p) for p in "，。！？；、") >= 2 else 0
        return (rich, len(text))

    items.sort(key=lambda x: x["tree_id"])
    items.sort(key=lambda x: x["last_active_at"] or "")
    items.sort(key=lambda x: x["public_nodes"])
    items.sort(key=lambda x: x["activity"])
    items.sort(key=lambda x: _note_weight(x))
    merged = {}
    for item in items:
        merged[item.pop("_key")] = item
    items = list(merged.values())

    # 先按 tree_id 升序打底，再依次按时间、活跃度稳定降序
    items.sort(key=lambda x: x["tree_id"])
    items.sort(key=lambda x: x["last_active_at"] or "", reverse=True)
    items.sort(key=lambda x: x["activity"], reverse=True)

    # 分枝相连的双树可能共享同一条评论，导致不同树卡露出完全相同的预览；
    # 按展示优先级保留首次出现，其余树改选本树另一条有分量评论，没有则只显诗句卡，不删树。
    used_notes: set[str] = set()
    for item in items:
        note = item.get("last_note")
        if not note or not note.get("content"):
            continue
        key = _comment_key(note["content"])
        if key not in used_notes:
            used_notes.add(key)
            continue
        notes = conn.execute(
            """
            SELECT content, author_id FROM node
            WHERE tree_id = ? AND status = 'visible'
            ORDER BY created_at DESC, id DESC
            """,
            (item["tree_id"],),
        ).fetchall()
        alt = next(
            (
                n for n in notes
                if _comment_key(n["content"]) not in used_notes
                and len((n["content"] or "").strip()) >= 30
                and sum((n["content"] or "").count(p) for p in "，。！？；、") >= 2
            ),
            None,
        )
        if alt:
            item["last_note"] = {
                "content": alt["content"],
                "author": _nickname(conn, alt["author_id"]),
            }
            used_notes.add(_comment_key(alt["content"]))
        else:
            item["last_note"] = None
    return items


def _select_highlights(conn: sqlite3.Connection, limit: int, exclude_keys: set[str] | None = None) -> list[dict]:
    """精选公开接力：正文标红诗句、篇幅适中、被接力者为优，同一作者至多 2 条。

    exclude_keys 为今日一树与公共树预览已展示的评论指纹，避免同一条评论在页面重复出现。
    """
    rows = conn.execute(
        """
        SELECT n.id, n.tree_id, n.author_id, n.content, n.verse_links,
               n.anchor_verse_id, n.created_at, t.root_verse_id
        FROM node n JOIN tree t ON t.id = n.tree_id
        WHERE t.visibility = 'public' AND n.status = 'visible'
        """
    ).fetchall()
    candidates = []
    for row in rows:
        content = (row["content"] or "").strip()
        if not (30 <= len(content) <= 260):
            continue
        if sum(content.count(p) for p in "，。！？；、") < 2:
            continue
        if not row["anchor_verse_id"]:
            continue
        try:
            links = json.loads(row["verse_links"] or "[]")
        except (ValueError, TypeError):
            links = []
        if not isinstance(links, list):
            links = []
        children = conn.execute(
            "SELECT COUNT(*) FROM node WHERE parent_id = ? AND status = 'visible'",
            (row["id"],),
        ).fetchone()[0]
        link_score = min(len(links), 12)
        len_score = 3 if 60 <= len(content) <= 200 else 1
        score = 1 + link_score + len_score + children * 2
        candidates.append((score, row, links, content))

    # 稳定多轮排序：id 打底 → 时间降序 → 分数降序
    candidates.sort(key=lambda x: x[1]["id"])
    candidates.sort(key=lambda x: x[1]["created_at"] or "", reverse=True)
    candidates.sort(key=lambda x: x[0], reverse=True)
    picked: list[dict] = []
    per_author: dict[str, int] = {}
    seen_keys: set[str] = set()
    exclude_keys = exclude_keys or set()
    for _score, row, links, content in candidates:
        key = _comment_key(content)
        if key in exclude_keys or key in seen_keys:
            continue
        author_id = row["author_id"] or ""
        if per_author.get(author_id, 0) >= 2:
            continue
        seen_keys.add(key)
        per_author[author_id] = per_author.get(author_id, 0) + 1
        picked.append(
            {
                "node_id": row["id"],
                "tree_id": row["tree_id"],
                "content": content,
                "verse_links": links,
                "clues": extract_clues_from_path(content, _db_path_of(conn)),
                "created_at": row["created_at"],
                "author": _nickname(conn, author_id),
                "root": _root_of(conn, row["root_verse_id"]),
            }
        )
        if len(picked) >= limit:
            break
    return picked


def _select_latest(
    conn: sqlite3.Connection, limit: int, exclude_keys: set[str] | None = None
) -> list[dict]:
    """最新公开评论：按时间倒序，让新写的内容马上出现在评论页。

    只收公开树上的可见评论（自由想法树私密，不进公共广场）；过滤 6 字以下
    的应付短句与已在上方展示过的同一条评论；同一内容只保留最新一条。
    """
    exclude_keys = exclude_keys or set()
    rows = conn.execute(
        """
        SELECT n.id, n.tree_id, n.author_id, n.content, n.verse_links,
               n.created_at, t.root_verse_id
        FROM node n JOIN tree t ON t.id = n.tree_id
        WHERE t.visibility = 'public' AND n.status = 'visible'
        ORDER BY n.created_at DESC, n.id DESC
        LIMIT ?
        """,
        (max(limit * 5, 40),),
    ).fetchall()
    picked: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        content = (row["content"] or "").strip()
        if len(content) < 6:
            continue
        key = _comment_key(content)
        if not key or key in exclude_keys or key in seen:
            continue
        try:
            links = json.loads(row["verse_links"] or "[]")
        except (ValueError, TypeError):
            links = []
        if not isinstance(links, list):
            links = []
        seen.add(key)
        picked.append(
            {
                "node_id": row["id"],
                "tree_id": row["tree_id"],
                "content": content,
                "verse_links": links,
                "clues": extract_clues_from_path(content, _db_path_of(conn)),
                "created_at": row["created_at"],
                "author": _nickname(conn, row["author_id"]),
                "root": _root_of(conn, row["root_verse_id"]),
            }
        )
        if len(picked) >= limit:
            break
    return picked


def _imagery_entries(conn: sqlite3.Connection, limit: int) -> list[dict]:
    """最近结算日的主题，附代表诗句与关联树数。"""
    date = latest_settled_date(conn)
    if not date:
        return []
    items, _ = theme_page(conn, date, limit, None)
    entries = []
    for item in items:
        rep = conn.execute(
            """
            SELECT t.root_verse_id, tt.weight FROM theme_tree tt
            JOIN tree t ON t.id = tt.tree_id
            WHERE tt.theme_id = ? AND t.visibility = 'public'
            ORDER BY tt.weight DESC, tt.tree_id ASC LIMIT 1
            """,
            (item["theme_id"],),
        ).fetchone()
        count = conn.execute(
            """
            SELECT COUNT(*) FROM theme_tree tt
            JOIN tree t ON t.id = tt.tree_id
            WHERE tt.theme_id = ? AND t.visibility = 'public'
            """,
            (item["theme_id"],),
        ).fetchone()[0]
        entries.append(
            {
                "theme_id": item["theme_id"],
                "name": item["name"],
                "imagery_tags": item["imagery_tags"],
                "tree_count": count,
                "representative": _root_of(conn, rep["root_verse_id"]) if rep else None,
            }
        )
    return entries


_POST_SPLIT_RE = re.compile(r"^(.{4,30}?[。！？!?])(.+)$", re.S)


def _split_post_text(content: str) -> tuple[str, str]:
    """纯文字帖拆标题与正文：首行 / 首句作标题，余下作正文；拆不出就整段当正文。"""
    text = (content or "").strip()
    if not text:
        return "", ""
    first, newline, rest = text.partition("\n")
    if newline and rest.strip():
        return first.strip()[:40], rest.strip()
    m = _POST_SPLIT_RE.match(text)
    if m and m.group(2).strip():
        return m.group(1).strip(), m.group(2).strip()
    return "", text


def _visible_tree_nodes(conn: sqlite3.Connection, tree_id: str) -> list:
    return conn.execute(
        "SELECT * FROM node WHERE tree_id = ? AND status = 'visible' ORDER BY created_at, id",
        (tree_id,),
    ).fetchall()


def _main_node_of(conn: sqlite3.Connection, tree, nodes=None, prefer_latest: bool = False):
    """主帖节点：树主自己写的第一条（自由想法树取最近一条），没有就取最早一条。"""
    rows = nodes if nodes is not None else _visible_tree_nodes(conn, tree["id"])
    notes = [n for n in rows if (n["content"] or "").strip()]
    if not notes:
        return None
    own = [n for n in notes if n["author_id"] == tree["owner_id"]]
    if own:
        return own[-1] if prefer_latest else own[0]
    return notes[-1] if prefer_latest else notes[0]


def post_from_tree(
    conn: sqlite3.Connection,
    tree,
    nodes=None,
    prefer_latest: bool = False,
    collect_replies: bool = True,
) -> dict | None:
    """树 = 帖：主帖节点 + 其余节点作楼层回复，聚合成讨论广场一张帖子卡。"""
    rows = nodes if nodes is not None else _visible_tree_nodes(conn, tree["id"])
    main = _main_node_of(conn, tree, rows, prefer_latest=prefer_latest)
    if main is None:
        return None
    replies = (
        [n for n in rows if n["id"] != main["id"] and (n["content"] or "").strip()]
        if collect_replies
        else []
    )
    kind = "poem" if tree["root_verse_id"] else "text"
    root = _root_of(conn, tree["root_verse_id"])
    content = (main["content"] or "").strip()
    if kind == "text":
        title, body = _split_post_text(content)
    else:
        title, body = "", content
    last = replies[-1] if replies else None
    return {
        "tree_id": tree["id"],
        "kind": kind,
        "visibility": tree["visibility"],
        "owner": {"id": tree["owner_id"], "nickname": _nickname(conn, tree["owner_id"])},
        "root": root,
        "main": {
            "node_id": main["id"],
            "author": {
                "id": main["author_id"],
                "nickname": _nickname(conn, main["author_id"]),
            },
            "content": content,
            "created_at": main["created_at"],
        },
        "title": title,
        "body": body,
        "reply_count": len(replies),
        "last_reply": (
            {
                "node_id": last["id"],
                "author": _nickname(conn, last["author_id"]),
                "content": (last["content"] or "").strip(),
                "created_at": last["created_at"],
            }
            if last
            else None
        ),
        "created_at": main["created_at"],
        "last_active_at": (last["created_at"] if last else None) or main["created_at"],
    }


def _select_posts(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    """讨论广场帖子流：每棵公开树一帖（挂诗帖 + 纯文字帖），按最后活跃倒序。"""
    rows = conn.execute("SELECT * FROM tree WHERE visibility = 'public'").fetchall()
    items: list[dict] = []
    for tree in rows:
        post = post_from_tree(conn, tree)
        if post:
            items.append(post)
    items.sort(key=lambda x: (x["last_active_at"] or "", x["tree_id"]), reverse=True)
    return items[:limit]


def my_discussions(
    conn: sqlite3.Connection,
    user_id: str,
    limit_posts: int = 50,
    limit_replies: int = 100,
) -> dict:
    """「我参与的」：我发的帖（含仅自己可见）+ 我在公开帖下的回复。"""
    posts: list[dict] = []
    for tree in conn.execute(
        "SELECT * FROM tree WHERE owner_id = ? ORDER BY updated_at DESC, id DESC",
        (user_id,),
    ).fetchall():
        is_free = tree["visibility"] == "private" and not tree["root_verse_id"]
        post = post_from_tree(conn, tree, prefer_latest=is_free, collect_replies=not is_free)
        if post:
            posts.append(post)
    posts.sort(key=lambda x: (x["last_active_at"] or "", x["tree_id"]), reverse=True)

    tree_cache: dict[str, tuple] = {}
    replies: list[dict] = []
    rows = conn.execute(
        """
        SELECT n.* FROM node n JOIN tree t ON t.id = n.tree_id
        WHERE n.author_id = ? AND n.status = 'visible' AND t.visibility = 'public'
        ORDER BY n.created_at DESC, n.id DESC
        """,
        (user_id,),
    ).fetchall()
    for row in rows:
        tree_id = row["tree_id"]
        if tree_id not in tree_cache:
            tree = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
            nodes = _visible_tree_nodes(conn, tree_id) if tree else []
            main = _main_node_of(conn, tree, nodes) if tree else None
            tree_cache[tree_id] = (tree, main, {n["id"]: n for n in nodes})
        tree, main, node_map = tree_cache[tree_id]
        if tree is None or main is None or row["id"] == main["id"]:
            continue
        if not (row["content"] or "").strip():
            continue
        parent = node_map.get(row["parent_id"]) if row["parent_id"] else None
        kind = "poem" if tree["root_verse_id"] else "text"
        main_content = (main["content"] or "").strip()
        title, body = _split_post_text(main_content) if kind == "text" else ("", main_content)
        replies.append(
            {
                "node_id": row["id"],
                "tree_id": tree_id,
                "content": (row["content"] or "").strip(),
                "created_at": row["created_at"],
                "reply_to": _nickname(conn, parent["author_id"]) if parent is not None else "",
                "post": {
                    "tree_id": tree_id,
                    "kind": kind,
                    "root": _root_of(conn, tree["root_verse_id"]),
                    "title": title,
                    "body": body,
                    "author": _nickname(conn, main["author_id"]),
                },
            }
        )
        if len(replies) >= limit_replies:
            break
    return {"posts": posts[:limit_posts], "replies": replies}


def discover_feed(
    conn: sqlite3.Connection,
    limit_trees: int = 100,
    limit_highlights: int = 3,
    limit_themes: int = 8,
    limit_latest: int = 3,
    limit_posts: int = 100,
) -> dict:
    trees = _public_trees(conn)
    featured = trees[0] if trees and trees[0]["public_nodes"] > 0 else None
    # 今日一树已在页首完整展示，公共树列表不再重复同一棵。
    shown_trees = [t for t in trees if not featured or t["tree_id"] != featured["tree_id"]]

    # v0.103.0：最新评论单独一块（按时间倒序），让刚写下的评论一进评论页就能看到。
    # 先占最新位，再让页首树卡与其他树卡预览避开它：与最新重复的树改选本树另一条
    # 有分量评论（且不与其他区块重复），没有则只显诗句卡、不删树；动人评价同样避开。
    latest = _select_latest(conn, limit_latest, set())
    used_keys: set[str] = {_comment_key(i["content"]) for i in latest if _comment_key(i["content"])}
    visible_trees = ([featured] if featured else []) + shown_trees[:limit_trees]
    for item in visible_trees:
        note = item.get("last_note") or {}
        key = _comment_key(note.get("content", ""))
        if key and key in used_keys:
            notes = conn.execute(
                """
                SELECT content, author_id FROM node
                WHERE tree_id = ? AND status = 'visible'
                ORDER BY created_at DESC, id DESC
                """,
                (item["tree_id"],),
            ).fetchall()
            alt = next(
                (
                    n for n in notes
                    if _comment_key(n["content"]) not in used_keys
                    and len((n["content"] or "").strip()) >= 30
                    and sum((n["content"] or "").count(p) for p in "，。！？；、") >= 2
                ),
                None,
            )
            item["last_note"] = (
                {"content": alt["content"], "author": _nickname(conn, alt["author_id"])}
                if alt else None
            )
            key = _comment_key(alt["content"]) if alt else ""
        if key:
            used_keys.add(key)
    return {
        "featured": featured,
        "latest": latest,
        "highlights": _select_highlights(conn, limit_highlights, used_keys),
        "trees": shown_trees[:limit_trees],
        "themes": _imagery_entries(conn, limit_themes),
        "posts": _select_posts(conn, limit_posts),
    }


def _tree_stream_meta(conn: sqlite3.Connection, tree_id: str) -> dict:
    """讨论页「最近/我的」共用的轻量树上下文，带缓存避免逐条回查。"""
    tree = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
    if not tree:
        return {}
    nodes = conn.execute(
        "SELECT id, parent_id, author_id, content, created_at FROM node "
        "WHERE tree_id = ? AND status = 'visible' ORDER BY created_at, id",
        (tree_id,),
    ).fetchall()
    verse = _root_of(conn, tree["root_verse_id"]) if tree["root_verse_id"] else {}
    main = next((n for n in nodes if not n["parent_id"]), None)
    return {
        "tree": tree,
        "nodes": nodes,
        "by_id": {n["id"]: n for n in nodes},
        "verse": verse,
        "main": main,
        "is_text": not bool(tree["root_verse_id"]),
    }


def _stream_tree_label(meta: dict) -> tuple[str, str]:
    """返回 (所在对话标题, 主帖短标题)，用于「最近/我的」的上下文行。"""
    if not meta:
        return "", ""
    verse = meta.get("verse") or {}
    main = meta.get("main")
    title = verse.get("title") or ""
    thread = ""
    if meta.get("is_text"):
        raw = (main["content"] or "").strip() if main else ""
        head = raw.split("\n", 1)[0].strip()
        thread = head[:24] + ("…" if len(head) > 24 else "")
        title = thread or "纯文字帖"
    return title, thread


def discover_stream(conn: sqlite3.Connection, limit: int = 60) -> dict:
    """讨论页「最近」：公开树上的全部可见节点（起头 + 接话）按时间混排。

    对话不再按「主帖 / 回复」拆成两个列表，每条都带「起头或接话 + 所在诗/对话」。
    """
    rows = conn.execute(
        """
        SELECT n.*, t.owner_id FROM node n JOIN tree t ON t.id = n.tree_id
        WHERE t.visibility = 'public' AND n.status = 'visible'
        ORDER BY n.created_at DESC, n.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    cache: dict[str, dict] = {}
    items = []
    for row in rows:
        tid = row["tree_id"]
        if tid not in cache:
            cache[tid] = _tree_stream_meta(conn, tid)
        meta = cache[tid]
        if not meta:
            continue
        parent = meta["by_id"].get(row["parent_id"]) if row["parent_id"] else None
        is_start = (not row["parent_id"]) and row["author_id"] == meta["tree"]["owner_id"]
        title, _ = _stream_tree_label(meta)
        verse = meta["verse"] or {}
        items.append(
            {
                "tree_id": tid,
                "node_id": row["id"],
                "parent_id": row["parent_id"] or "",
                "author": _nickname(conn, row["author_id"]),
                "created_at": row["created_at"],
                "content": (row["content"] or "").strip(),
                "kind": "start" if is_start else "reply",
                "reply_to": _nickname(conn, parent["author_id"]) if parent else "",
                "is_text": meta["is_text"],
                "verse_title": verse.get("title") or "",
                "verse_lines": [p for p in (verse.get("paragraphs") or []) if p][:8],
                "thread_title": title,
                "node_count": len(meta["nodes"]),
            }
        )
    return {"items": items}


def my_conversations(conn: sqlite3.Connection, user_id: str, limit: int = 100) -> dict:
    """讨论页「我的」：按对话（树）去重，一场对话只列一次，保留完整上下文。

    合并原「我发的帖」与「我的回复」：我发起的树（含私密）+ 我接话的公开树，
    显示我最后一句与「我发起 / 接过 N 次」，不再把单条回复从对话里剥出来。
    """
    cache: dict[str, dict] = {}
    conv: dict[str, dict] = {}

    def get(tid: str) -> dict:
        if tid not in conv:
            if tid not in cache:
                cache[tid] = _tree_stream_meta(conn, tid)
            meta = cache[tid]
            title, _ = _stream_tree_label(meta)
            main = meta.get("main") if meta else None
            tree = meta["tree"] if meta else None
            verse = (meta.get("verse") or {}) if meta else {}
            conv[tid] = {
                "tree_id": tid,
                "title": title or ("我的想法" if tree and tree["visibility"] != "public" else "纯文字帖"),
                "is_text": bool(meta.get("is_text")) if meta else False,
                "private": bool(tree and tree["visibility"] != "public"),
                "started": False,
                "my_count": 0,
                "my_last": (main["content"] or "").strip() if main else "",
                "my_last_at": (main["created_at"] if main else (tree["created_at"] if tree else "")),
                "node_count": len(meta["nodes"]) if meta else 0,
                "verse_title": verse.get("title") or "",
                "verse_lines": [p for p in (verse.get("paragraphs") or []) if p][:8],
            }
        return conv[tid]

    for tree in conn.execute(
        "SELECT * FROM tree WHERE owner_id = ? ORDER BY updated_at DESC, id DESC",
        (user_id,),
    ).fetchall():
        c = get(tree["id"])
        c["started"] = True
        c["private"] = tree["visibility"] != "public"

    rows = conn.execute(
        """
        SELECT n.* FROM node n JOIN tree t ON t.id = n.tree_id
        WHERE n.author_id = ? AND n.status = 'visible' AND t.visibility = 'public'
        ORDER BY n.created_at DESC, n.id DESC
        """,
        (user_id,),
    ).fetchall()
    for row in rows:
        tid = row["tree_id"]
        c = get(tid)
        meta = cache.get(tid) or {}
        main = meta.get("main")
        if main and row["id"] == main["id"]:
            if not c["my_last_at"] or row["created_at"] > c["my_last_at"]:
                c["my_last_at"] = row["created_at"]
                c["my_last"] = (row["content"] or "").strip()
            continue
        c["my_count"] += 1
        if not c["my_last_at"] or row["created_at"] > c["my_last_at"]:
            c["my_last_at"] = row["created_at"]
            c["my_last"] = (row["content"] or "").strip()

    items = sorted(conv.values(), key=lambda x: (x["my_last_at"] or "", x["tree_id"]), reverse=True)
    return {"items": items[:limit]}
