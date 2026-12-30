#!/usr/bin/env python3
"""把误挂到《月下独酌》的陀二评论迁回《锦瑟》树（增量、幂等）。

背景（v0.102.0）：用户正文里写的是李商隐《锦瑟》两句，旧首页自动匹配在词典
未命中时固定兜底李白《月下独酌四首 一》，导致节点挂在《月下独酌》公共树下：
- node.tree_id 仍指向《月下独酌》树；
- node.anchor_verse_id 是「举杯邀明月」；
- verse_links 为空，正文里的《锦瑟》没有被关联。

本脚本只处理这一条已知误挂节点，按「如果当初识别正确就该发生的结果」迁移：
1. 复用/新建《锦瑟》公共树（root=锦瑟首句，poem_key 按 poem_identity）；
2. 节点迁到该树，anchor 改为「此情可待成追忆」，补两句 verse_links，
   anchor_source 记为 detect；
3. 原树 updated_at 回退到剩余节点的最新时间；写入前把旧数据备份为 JSON。
已迁移则跳过，可反复执行。

用法：
    python scripts/fix_misattached_nodes.py --db data/poetry.db --dry-run
    python scripts/fix_misattached_nodes.py --db data/poetry.db --backup-dir /opt/shici/data/backups
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.db import poem_identity  # noqa: E402
from server.ids import new_id  # noqa: E402

NODE_ID = "nod_01MB2GEQHA550JRAJCD1AQE1NA"
NODE_CONTENT = "此情可待成追忆，只是当时已惘然"
TARGET_POEM_ID = "b9cde31e62f33d21"
TARGET_ROOT_VERSE = "d85bab6b5c0e2a34"   # 锦瑟无端五十弦，
TARGET_ANCHOR_VERSE = "7c5c710c4b62bc0a"  # 此情可待成追忆，
LINKS = [
    {
        "start": 0, "end": 7, "text": "此情可待成追忆",
        "verse_id": "7c5c710c4b62bc0a", "poem_id": TARGET_POEM_ID,
        "dynasty": "唐", "author": "李商隐", "title": "锦瑟",
        "content": "此情可待成追忆，",
    },
    {
        "start": 8, "end": 15, "text": "只是当时已惘然",
        "verse_id": "a383d3e24cac81f3", "poem_id": TARGET_POEM_ID,
        "dynasty": "唐", "author": "李商隐", "title": "锦瑟",
        "content": "只是当时已惘然。",
    },
]


def _ensure_anchor_source_column(conn: sqlite3.Connection) -> None:
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(node)")}
    if "anchor_source" not in cols:
        conn.execute("ALTER TABLE node ADD COLUMN anchor_source TEXT NOT NULL DEFAULT ''")


def apply_fix(
    db_path: str | Path,
    *,
    node_id: str = NODE_ID,
    dry_run: bool = False,
    backup_dir: str | Path | None = None,
) -> dict:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        _ensure_anchor_source_column(conn)
        node = conn.execute("SELECT * FROM node WHERE id = ?", (node_id,)).fetchone()
        if node is None:
            return {"status": "missing", "node_id": node_id}
        if node["content"] != NODE_CONTENT:
            return {"status": "content_mismatch", "node_id": node_id, "content": node["content"]}
        target_poem = conn.execute(
            "SELECT 1 FROM poem WHERE id = ?", (TARGET_POEM_ID,)
        ).fetchone()
        root = conn.execute(
            "SELECT 1 FROM verse WHERE id = ? AND poem_id = ?",
            (TARGET_ROOT_VERSE, TARGET_POEM_ID),
        ).fetchone()
        links_ok = conn.execute(
            "SELECT COUNT(*) FROM verse WHERE poem_id = ? AND id IN (?, ?)",
            (TARGET_POEM_ID, LINKS[0]["verse_id"], LINKS[1]["verse_id"]),
        ).fetchone()[0]
        if target_poem is None or root is None or links_ok < 2:
            return {"status": "target_verse_missing", "node_id": node_id}

        key = poem_identity(conn, TARGET_ROOT_VERSE)
        target_tree = conn.execute(
            "SELECT * FROM tree WHERE poem_key = ? AND visibility = 'public' "
            "ORDER BY created_at, id LIMIT 1",
            (key,),
        ).fetchone()
        already = (
            target_tree is not None
            and node["tree_id"] == target_tree["id"]
            and node["anchor_verse_id"] == TARGET_ANCHOR_VERSE
            and (node["verse_links"] or "[]") != "[]"
        )
        if already:
            return {"status": "already_ok", "node_id": node_id, "tree_id": target_tree["id"]}

        old_tree = conn.execute(
            "SELECT * FROM tree WHERE id = ?", (node["tree_id"],)
        ).fetchone()
        backup = {
            "node": dict(node),
            "old_tree": dict(old_tree) if old_tree else None,
            "target_tree": dict(target_tree) if target_tree else None,
            "poem_key": key,
        }
        if dry_run:
            return {
                "status": "dry_run",
                "node_id": node_id,
                "old_tree_id": node["tree_id"],
                "target_tree_id": target_tree["id"] if target_tree else None,
                "poem_key": key,
                "need_new_tree": target_tree is None,
            }

        if backup_dir:
            backup_path = Path(backup_dir)
            backup_path.mkdir(parents=True, exist_ok=True)
            out = backup_path / f"node_{node_id}_pre-v0.102.0.json"
            out.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")

        created_tree = False
        if target_tree is None:
            tree_id = new_id("tre_")
            conn.execute(
                "INSERT INTO tree (id, owner_id, root_verse_id, poem_key, visibility, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, 'public', ?, ?)",
                (
                    tree_id,
                    node["author_id"],
                    TARGET_ROOT_VERSE,
                    key,
                    node["created_at"],
                    node["created_at"],
                ),
            )
            target_tree = conn.execute(
                "SELECT * FROM tree WHERE id = ?", (tree_id,)
            ).fetchone()
            created_tree = True

        conn.execute(
            "UPDATE node SET tree_id = ?, parent_id = NULL, anchor_verse_id = ?, "
            "anchor_source = 'detect', verse_links = ?, linked_tree_id = NULL WHERE id = ?",
            (
                target_tree["id"],
                TARGET_ANCHOR_VERSE,
                json.dumps(LINKS, ensure_ascii=False),
                node_id,
            ),
        )
        # 原树 updated_at 回退到剩余节点最新时间（删掉这条后别让它排到最前）
        if old_tree and old_tree["id"] != target_tree["id"]:
            latest = conn.execute(
                "SELECT MAX(created_at) AS t FROM node WHERE tree_id = ? AND status != 'deleted'",
                (old_tree["id"],),
            ).fetchone()["t"]
            conn.execute(
                "UPDATE tree SET updated_at = ? WHERE id = ?",
                (latest or old_tree["created_at"], old_tree["id"]),
            )
        conn.commit()
        return {
            "status": "migrated",
            "node_id": node_id,
            "old_tree_id": node["tree_id"],
            "tree_id": target_tree["id"],
            "created_tree": created_tree,
            "poem_key": key,
        }
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移一条误挂到《月下独酌》的《锦瑟》评论")
    parser.add_argument("--db", required=True, help="poetry.db 路径")
    parser.add_argument("--node-id", default=NODE_ID)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--backup-dir", default="")
    args = parser.parse_args()
    result = apply_fix(
        args.db,
        node_id=args.node_id,
        dry_run=args.dry_run,
        backup_dir=args.backup_dir or None,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
