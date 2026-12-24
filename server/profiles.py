"""人物串诗长文：读取、摘要与引用完整性校验。

文稿本身是静态精修数据（server/profiles_data.py），接口只读；
本模块提供确定性校验函数，供测试核验每条引句的 verse_id 真实存在、
focus 与库中原文一致、正文 [[人名]] 有作者页，避免上线后出现死链。
接口返回时附带 linkable_people（确有作者页的人名），前端据此渲染可点链接。
"""

from __future__ import annotations

import sqlite3

from server.profiles_data import (
    PROFILES,
    get_profile,
    profile_briefs,
    profile_lines,
    profile_people,
)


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
    return {**data, "linkable_people": sorted(linkable_people(conn))}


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
