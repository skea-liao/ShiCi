"""人物串诗长文：读取、摘要与引用完整性校验。

文稿本身是静态精修数据（server/profiles_data.py），接口只读、不依赖诗库；
本模块提供确定性校验函数，供测试核验每条引诗的 verse_id 真实存在且 focus
与库中原文一致，避免文章上线后出现点不开或高亮错位的死链。
"""

from __future__ import annotations

from server.profiles_data import PROFILES, get_profile, profile_briefs, profile_quotes


def list_profiles() -> list[dict]:
    return profile_briefs()


def load_profile(author: str) -> dict | None:
    return get_profile(author)


def validate_profiles(conn) -> list[str]:
    """返回所有引用问题；空列表表示全部引诗可精确溯源。"""
    problems: list[str] = []
    for p in PROFILES:
        for key in ("id", "author", "dynasty", "title", "subtitle", "intro", "sections", "outro"):
            if not p.get(key):
                problems.append(f"{p.get('id')}: 缺少字段 {key}")
        for q in profile_quotes(p):
            vid = q.get("verse_id")
            row = conn.execute("SELECT content, author FROM verse WHERE id = ?", (vid,)).fetchone()
            if not row:
                problems.append(f"{p['id']}: verse_id 不存在 {vid}")
                continue
            if row["author"] != p["author"]:
                problems.append(f"{p['id']}: {vid} 作者为 {row['author']}，非 {p['author']}")
            if row["content"].strip() != (q.get("focus") or "").strip():
                problems.append(f"{p['id']}: {vid} focus 与库内原文不符")
            if (q.get("focus") or "") not in (q.get("text") or ""):
                problems.append(f"{p['id']}: {vid} 展示文本未包含 focus")
    return problems
