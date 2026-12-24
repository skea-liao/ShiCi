"""人物串诗长文：读取、摘要与引用完整性校验。

文稿本身是静态精修数据（server/profiles_data.py），接口只读；
本模块提供确定性校验函数，供测试核验每条引句的 verse_id 真实存在、
focus 与库中原文一致、整句 text 也由库内诗文原样拼成、正文 [[人名]] 有作者页，
避免上线后出现死链或把库外异文当正文。
接口返回时附带 linkable_people（确有作者页的人名），前端据此渲染可点链接。
"""

from __future__ import annotations

import copy
import re
import sqlite3

from server.profiles_data import (
    PROFILES,
    get_profile,
    profile_briefs,
    profile_lines,
    profile_people,
)
from server.readings import poem_readings

# 已知异文句（非通行定本）：文章若要引用，必须在 note 里明确写出「异文」二字。
# 只靠「与库一致」验不出这类问题——库里两种文本都在；这张表专拦「把异文当唯一正文」。
# 该 id 对应的重复异文条目（《卜算子》「枫落吴江冷」版）已于 v0.70.1 从诗库移除；
# 映射仍保留：一旦从外部诗源重建诗库、异文句回流，校验立刻重新拦截。
QUOTE_VARIANT_NOTES = {
    "5e1cff649b5bdc39": "《卜算子》末句异文「枫落吴江冷」（通行本作「寂寞沙洲冷」）",
}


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


_PLAIN_RE = re.compile(r"[^\w\u4e00-\u9fff]+")


def _plain(text: str) -> str:
    """去标点、空白，便于核对整句 text 是否由库内原句连拼而成。"""
    return _PLAIN_RE.sub("", text or "")


def validate_profiles(conn, profiles=None) -> list[str]:
    """返回所有引用与链接问题；空列表表示引文可精确溯源、异文已注明、人名无死链。

    校验三层：① focus 与 verse 原文逐字一致（作者相符）；② 整句 text 去标点后
    必须能在同一首诗的全部 verse 原文中连续找到——拦住 focus 之外偷换的异文；
    ③ 已知异文句须在 note 写明「异文」。

    边界：仍不保证「库内文本即通行定本」（库里若存异文，②也能通过）；库本归正
    属于数据修复，已知异文由 QUOTE_VARIANT_NOTES 单独把关。
    """
    profiles = PROFILES if profiles is None else profiles
    problems: list[str] = []
    linkable = linkable_people(conn)
    for p in profiles:
        for key in ("id", "author", "dynasty", "title", "subtitle", "intro", "sections", "outro"):
            if not p.get(key):
                problems.append(f"{p.get('id')}: 缺少字段 {key}")
        for name in profile_people(p):
            if name not in linkable:
                problems.append(f"{p['id']}: 人名 [[{name}]] 在诗库无作者页")
        for sec in p.get("sections", []):
            for block in sec.get("blocks", []):
                if block.get("t") != "q":
                    continue
                note = block.get("note") or ""
                if not note.strip():
                    problems.append(f"{p['id']}: 引诗块 {block.get('source')} 缺少 note")
                for line in block.get("lines", []):
                    vid = line.get("verse_id")
                    if vid in QUOTE_VARIANT_NOTES and "异文" not in note:
                        problems.append(
                            f"{p['id']}: {vid} 引用了异文（{QUOTE_VARIANT_NOTES[vid]}），须在 note 注明"
                        )
        for line in profile_lines(p):
            vid = line.get("verse_id")
            row = conn.execute(
                "SELECT content, author, poem_id FROM verse WHERE id = ?", (vid,)
            ).fetchone()
            if not row:
                problems.append(f"{p['id']}: verse_id 不存在 {vid}")
                continue
            if row["author"] != p["author"]:
                problems.append(f"{p['id']}: {vid} 作者为 {row['author']}，非 {p['author']}")
            if row["content"].strip() != (line.get("focus") or "").strip():
                problems.append(f"{p['id']}: {vid} focus 与库内原文不符")
            text = line.get("text") or ""
            if (line.get("focus") or "") not in text:
                problems.append(f"{p['id']}: {vid} 展示文本未包含 focus")
            # 整句 text 去标点后须能在同一首诗里连续找到：防 focus 之外的串改或异文混入
            full = _plain("".join(
                r[0] for r in conn.execute(
                    "SELECT content FROM verse WHERE poem_id = ? ORDER BY line_no", (row["poem_id"],)
                )
            ))
            if _plain(text) not in full:
                problems.append(f"{p['id']}: {vid} 展示文本与库内诗文不符")
    return problems
