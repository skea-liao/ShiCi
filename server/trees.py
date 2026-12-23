"""树 / 节点序列化与可见祖先链计算（不落库，每次读取实时计算）。"""

from __future__ import annotations

import json
from collections import defaultdict

from server.clues import build_context, extract_clues
from server.db import fetch_user, fetch_verse


def _db_path_of(conn) -> str:
    """从连接取出库文件路径，供线索词表缓存按库隔离。"""
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        if row and row[2]:
            return str(row[2])
    except Exception:
        pass
    return ""


def _user_obj(conn, user_id: str) -> dict:
    user = fetch_user(conn, user_id)
    if user is None:
        return {"id": user_id, "nickname": user_id}
    return user


def public_stats(conn, tree) -> dict:
    """公共视图统计：隐藏节点、私密树中树主的节点都不计入。"""
    rows = conn.execute(
        "SELECT author_id, status, created_at FROM node WHERE tree_id = ?",
        (tree["id"],),
    ).fetchall()
    visible = [
        row
        for row in rows
        if row["status"] == "visible"
        and not (
            row["author_id"] == tree["owner_id"]
            and tree["visibility"] == "private"
        )
    ]
    last_active = max((row["created_at"] for row in visible), default=None)
    return {
        "public_nodes": len(visible),
        "participants": len({row["author_id"] for row in visible}),
        "last_active_at": last_active or tree["created_at"],
        "in_rank": bool(visible),
    }


def serialize_tree(conn, tree, viewer_id: str | None = None) -> dict:
    root_verse = fetch_verse(conn, tree["root_verse_id"])
    if root_verse is None:
        root = {
            "poem_id": None,
            "verse_id": tree["root_verse_id"],
            "dynasty": "",
            "author": "",
            "title": "",
            "paragraphs": [],
        }
    else:
        root = {
            "poem_id": root_verse["poem_id"],
            "verse_id": root_verse["verse_id"],
            "dynasty": root_verse["dynasty"],
            "author": root_verse["author"],
            "title": root_verse["title"],
            "paragraphs": root_verse["paragraphs"],
            "stanzas": root_verse.get("stanzas"),
        }

    is_owner = viewer_id is not None and viewer_id == tree["owner_id"]
    try:
        source_tree_id = tree["source_tree_id"]
    except (IndexError, KeyError):
        source_tree_id = None
    return {
        "id": tree["id"],
        "owner": _user_obj(conn, tree["owner_id"]),
        "visibility": tree["visibility"],
        "source": _tree_link_obj(conn, source_tree_id),
        "root": root,
        "stats": public_stats(conn, tree),
        "permissions": {
            "can_set_visibility": is_owner,
            "can_reply": viewer_id is not None
            and (tree["visibility"] == "public" or is_owner),
        },
        "created_at": tree["created_at"],
        "updated_at": tree["updated_at"],
    }


def _verse_links(row) -> list[dict]:
    """解析节点的诗句关联注释；旧库/非法 JSON 优雅降级为空。"""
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


def _anchor_obj(conn, verse_id: str) -> dict:
    verse = fetch_verse(conn, verse_id)
    if verse is None:
        return {
            "verse_id": verse_id,
            "poem_id": None,
            "author": "",
            "title": "",
            "content": "",
        }
    return {
        "verse_id": verse["verse_id"],
        "poem_id": verse["poem_id"],
        "author": verse["author"],
        "title": verse["title"],
        "content": verse["content"],
    }


def _tree_link_obj(conn, tree_id) -> dict | None:
    """跨树链接摘要：供新树显示来源、老树节点显示挂接的分支树。"""
    if not tree_id:
        return None
    tree = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
    if tree is None:
        return None
    verse = fetch_verse(conn, tree["root_verse_id"])
    owner = _user_obj(conn, tree["owner_id"])
    return {
        "tree_id": tree["id"],
        "verse_id": tree["root_verse_id"],
        "title": (verse["title"] if verse else "") or "",
        "content": (verse["content"] if verse else "") or tree["root_verse_id"],
        "paragraphs": (verse["paragraphs"] if verse else []) or [],
        "author": (verse["author"] if verse else "") or "",
        "owner": owner.get("nickname") or "",
    }


def build_nodes(
    conn,
    tree,
    viewer_id: str | None = None,
    view: str = "public",
) -> list[dict]:
    """按 docs/API.md §3.2 计算扁平节点数组（含 depth / via_hidden）。

    - `view=public`：隐藏节点、私密树中树主的节点被过滤，后代上浮并标 via_hidden。
    - `view=owner`：树主可见全部未删除节点；被折叠节点带 folded /
      has_lifted_descendants，其后代同样上浮。
    """
    rows = conn.execute(
        "SELECT * FROM node WHERE tree_id = ? ORDER BY created_at, id",
        (tree["id"],),
    ).fetchall()
    by_id = {row["id"]: row for row in rows}
    owner_view = view == "owner"

    def displayed(row) -> bool:
        if row["status"] == "deleted":
            return False
        if owner_view:
            return True
        if row["status"] != "visible":
            return False
        if (
            row["author_id"] == tree["owner_id"]
            and tree["visibility"] == "private"
        ):
            return False
        return True

    def is_anchor(row) -> bool:
        """只有真正 visible 的节点才能作为展示父节点。"""
        return displayed(row) and row["status"] == "visible"

    anchor_ids = {row["id"] for row in rows if is_anchor(row)}

    display_parent: dict[str, str | None] = {}
    via_hidden: dict[str, bool] = {}
    lifted: set[str] = set()

    for row in rows:
        if not displayed(row):
            continue
        parent_id = None
        via = False
        cursor = row["parent_id"]
        seen: set[str] = set()
        while cursor and cursor in by_id and cursor not in seen:
            seen.add(cursor)
            ancestor = by_id[cursor]
            if cursor in anchor_ids:
                parent_id = cursor
                break
            # 被过滤/折叠的祖先：标记上浮，若它在树主视图中仍展示则记 lifted
            via = True
            if displayed(ancestor):
                lifted.add(cursor)
            cursor = ancestor["parent_id"]
        else:
            if cursor is not None:
                # 父链断裂（父节点不在本树）：同样视为上浮到诗根
                via = via or bool(row["parent_id"])
        display_parent[row["id"]] = parent_id
        via_hidden[row["id"]] = via

    depth_cache: dict[str, int] = {}

    def depth_of(node_id: str) -> int:
        if node_id in depth_cache:
            return depth_cache[node_id]
        parent = display_parent.get(node_id)
        depth_cache[node_id] = 1 if parent is None else depth_of(parent) + 1
        return depth_cache[node_id]

    children: dict[str | None, list] = defaultdict(list)
    for row in rows:
        if row["id"] in display_parent:
            children[display_parent[row["id"]]].append(row)
    for siblings in children.values():
        siblings.sort(key=lambda item: (item["created_at"], item["id"]))

    is_tree_owner = viewer_id is not None and viewer_id == tree["owner_id"]
    # 线索词表按库缓存、一次构建复用；库路径取不到时降级为无作者/朝代识别。
    db_path = _db_path_of(conn)
    clue_ctx = build_context(db_path) if db_path else None
    link_cache: dict[str, dict | None] = {}
    out: list[dict] = []
    stack = list(reversed(children.get(None, [])))
    while stack:
        row = stack.pop()
        try:
            linked_tree_id = row["linked_tree_id"]
        except (IndexError, KeyError):
            linked_tree_id = None
        if linked_tree_id:
            if linked_tree_id not in link_cache:
                link_cache[linked_tree_id] = _tree_link_obj(conn, linked_tree_id)
            linked_tree = link_cache[linked_tree_id]
        else:
            linked_tree = None
        node = {
            "id": row["id"],
            "parent_id": display_parent[row["id"]],
            "depth": depth_of(row["id"]),
            "author": _user_obj(conn, row["author_id"]),
            "type": row["type"],
            "content": row["content"],
            "clues": extract_clues(row["content"], clue_ctx),
            "verse_links": _verse_links(row),
            "anchor": _anchor_obj(conn, row["anchor_verse_id"]),
            "linked_tree": linked_tree,
            "via_hidden": via_hidden[row["id"]],
            "permissions": {
                "can_delete": viewer_id is not None
                and viewer_id == row["author_id"],
                "can_edit": viewer_id is not None
                and viewer_id == row["author_id"]
                and row["status"] != "deleted",
                "can_hide": is_tree_owner
                and row["author_id"] != tree["owner_id"]
                and row["status"] == "visible",
            },
            "created_at": row["created_at"],
        }
        if owner_view:
            node["status"] = row["status"]
            node["folded"] = row["status"] != "visible"
            node["has_lifted_descendants"] = row["id"] in lifted
        elif viewer_id is not None and viewer_id == row["author_id"]:
            node["status"] = row["status"]
        out.append(node)
        stack.extend(reversed(children.get(row["id"], [])))
    return out


def parse_paragraphs(raw: str) -> list[str]:
    return json.loads(raw)
