"""人物串诗长文：读取、摘要与引用完整性校验。

文稿本身是静态精修数据（server/profiles_data.py），接口只读；
本模块提供确定性校验函数，供测试核验每条引句的 verse_id 真实存在、
focus 与库中原文一致、正文 [[人名]] 有作者页，避免上线后出现死链。
接口返回时附带 linkable_people（确有作者页的人名），前端据此渲染可点链接。
"""

from __future__ import annotations

import copy
import sqlite3

from server.profiles_data import (
    PROFILES,
    get_profile,
    profile_briefs,
    profile_lines,
    profile_people,
)
from server.readings import poem_readings


def list_profiles() -> list[dict]:
    return profile_briefs()


def linkable_people(conn: sqlite3.Connection) -> set[str]:
    """正文中提及且在诗库确有作者页的人名，才渲染为可点链接。"""
    names = {name for p in PROFILES for name in profile_people(p)}
    if not names:
        return set()
    placeholders = ",".join("?" for _ in names)
    rows = conn.execute(
        f"SELECT DISTINCT author FROM verse WHERE author IN ({placeholders})",
        tuple(names),
    ).fetchall()
    return {row[0] for row in rows}


def load_profile(conn: sqlite3.Connection, author: str) -> dict | None:
    data = get_profile(author)
    if data is None:
        return None
    data = copy.deepcopy(data)
    # 给每张引诗卡补 poem_id（一首一卡，取首句所属诗），并附各诗的共读条数。
    # 共读按 poem_id 聚合公共树节点，读者点开即可看到大家在这首词上写的评论。
    counts: dict[str, dict] = {}
    for sec in data.get("sections", []):
        for block in sec.get("blocks", []):
            if block.get("t") != "q":
                continue
            lines = block.get("lines") or []
            if not lines:
                continue
            row = conn.execute(
                "SELECT poem_id FROM verse WHERE id = ?", (lines[0].get("verse_id"),)
            ).fetchone()
            pid = row[0] if row else ""
            block["poem_id"] = pid
            if pid and pid not in counts:
                r = poem_readings(conn, pid)
                counts[pid] = {"total": r["total"], "participants": r["participants"]}
    return {
        **data,
        "linkable_people": sorted(linkable_people(conn)),
        "reading_counts": counts,
    }


def validate_profiles(conn) -> list[str]:
    """返回所有引用与链接问题；空列表表示全部可精确溯源、无死链。"""
    problems: list[str] = []
    linkable = linkable_people(conn)
    for p in PROFILES:
        for key in ("id", "author", "dynasty", "title", "subtitle", "intro", "sections", "outro"):
            if not p.get(key):
                problems.append(f"{p.get('id')}: 缺少字段 {key}")
        for name in profile_people(p):
            if name not in linkable:
                problems.append(f"{p['id']}: 人名 [[{name}]] 在诗库无作者页")
        for line in profile_lines(p):
            vid = line.get("verse_id")
            row = conn.execute("SELECT content, author FROM verse WHERE id = ?", (vid,)).fetchone()
            if not row:
                problems.append(f"{p['id']}: verse_id 不存在 {vid}")
                continue
            if row["author"] != p["author"]:
                problems.append(f"{p['id']}: {vid} 作者为 {row['author']}，非 {p['author']}")
            if row["content"].strip() != (line.get("focus") or "").strip():
                problems.append(f"{p['id']}: {vid} focus 与库内原文不符")
            if (line.get("focus") or "") not in (line.get("text") or ""):
                problems.append(f"{p['id']}: {vid} 展示文本未包含 focus")
    return problems
