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
    PROFILE_PEOPLE,
    get_profile,
    profile_briefs,
    profile_lines,
    profile_people,
    profile_prose,
)
from server.profile_notes import block_key_for, list_anchors, strip_punct as _plain
from server.readings import reading_counts

# 已知异文句（非通行定本）：文章一律不得引用，直接拦截。
# 只靠「与库一致」验不出这类问题——库里两种文本都在；这张表专拦「把异文当唯一正文」。
# 该 id 对应的重复异文条目（《卜算子》「枫落吴江冷」版）已于 v0.70.1 从诗库移除；
# 映射仍保留：一旦从外部诗源重建诗库、异文句回流，校验立刻重新拦截。
QUOTE_VARIANT_NOTES = {
    "5e1cff649b5bdc39": "《卜算子》末句异文「枫落吴江冷」（通行本作「寂寞沙洲冷」）",
}

# 正文内联标记：[[人名]]（作者页）与 [[v:verse_id|显示文本]]（诗句/诗名开全诗）。
_INLINE_V = re.compile(r"\[\[v:([^|\]]+)\|([^\]]+)\]\]")
_ANY_TAG = re.compile(r"\[\[[^\]]+\]\]")


def list_profiles() -> list[dict]:
    return profile_briefs()


def linkable_people(conn: sqlite3.Connection) -> set[str]:
    """正文中提及且在诗库确有作者页的人名，才渲染为可点链接。"""
    names = set(PROFILE_PEOPLE)
    for p in PROFILES:
        names.update(profile_people(p))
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
    # 给正文段落附稳定 block_key（与 profile_notes.block_key_for 同口径），供前端锚定批注。
    for si, sec in enumerate(data.get("sections", [])):
        for bi, block in enumerate(sec.get("blocks", [])):
            if block.get("t") == "p":
                block["block_key"] = block_key_for(si, bi)
    poem_ids: list[str] = []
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
            if pid and pid not in poem_ids:
                poem_ids.append(pid)
    counts = reading_counts(conn, poem_ids)
    return {
        **data,
        "linkable_people": sorted(linkable_people(conn)),
        "reading_counts": counts,
        "note_anchors": list_anchors(conn, data["id"])["anchors"],
    }


def _poem_full(conn, poem_id: str) -> str:
    """同一首诗全部 verse 原文连拼（去标点），用于核对整句与内联诗句。"""
    return _plain("".join(
        r[0] for r in conn.execute(
            "SELECT content FROM verse WHERE poem_id = ? ORDER BY line_no", (poem_id,)
        )
    ))


def validate_profiles(conn, profiles=None) -> list[str]:
    """返回所有引用与链接问题；空列表表示引文可精确溯源、异文已排除、无漏链。

    校验四层：
    ① 引诗块只给一段（lines 恰一条），focus 与 verse 原文逐字一致（作者相符），
       整句 text 去标点后须能在同一首诗的全部 verse 原文中连续找到——既拦住偷换
       的异文，也拦住把一首诗拆成几段、中间跳句的摘法；
    ② 已知异文句出现即报错，不再容许靠 note 注明；
    ③ 正文里凡是提到 PROFILE_PEOPLE 中的人名，每次都必须写成 [[人名]]；剥掉
       标记后的裸文本里不得残留这些人名，也不得出现未加链接的《篇名》或「诗句」；
    ④ 正文内联 [[v:verse_id|显示文本]] 的 verse_id 须存在，且非《篇名》形式的
       显示文本须能在该诗全文中连续找到。

    边界：仍不保证「库内文本即通行定本」；库本归正属于数据修复，已知异文由
    QUOTE_VARIANT_NOTES 单独把关。
    """
    profiles = PROFILES if profiles is None else profiles
    problems: list[str] = []
    linkable = linkable_people(conn)
    # 同一首诗会被多句引用，整诗全文按 poem_id 缓存，避免每个引句重查一遍 verse。
    full_cache: dict[str, str] = {}

    def poem_full(poem_id: str) -> str:
        if poem_id not in full_cache:
            full_cache[poem_id] = _poem_full(conn, poem_id)
        return full_cache[poem_id]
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
                if len(block.get("lines", [])) != 1:
                    problems.append(
                        f"{p['id']}: 引诗块 {block.get('source')} 应只给连贯的一段（lines 须恰为 1 条）"
                    )
                for line in block.get("lines", []):
                    vid = line.get("verse_id")
                    if vid in QUOTE_VARIANT_NOTES:
                        problems.append(
                            f"{p['id']}: {vid} 引用了异文（{QUOTE_VARIANT_NOTES[vid]}）"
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
            if _plain(text) not in poem_full(row["poem_id"]):
                problems.append(f"{p['id']}: {vid} 展示文本与库内诗文不符")

        # 正文链接完整性：凡是说到人名、诗名、诗句，都必须带链接
        for para in profile_prose(p):
            for name in PROFILE_PEOPLE:
                if name not in linkable:
                    continue
                # 去掉所有 [[...]] 标记后，人名仍出现说明这处漏了链接
                if name in _ANY_TAG.sub("", para):
                    problems.append(f"{p['id']}: 正文出现未加链接的人名 {name}：{para[:40]}")
            bare = _ANY_TAG.sub("", para)
            for mark in ("《", "「", "」"):
                if mark in bare:
                    problems.append(f"{p['id']}: 正文出现未加链接的篇名/诗句（{mark}）：{para[:40]}")
            for vid, label in _INLINE_V.findall(para):
                if vid in QUOTE_VARIANT_NOTES:
                    problems.append(f"{p['id']}: 内联引用了异文 {vid}")
                row = conn.execute(
                    "SELECT poem_id FROM verse WHERE id = ?", (vid,)
                ).fetchone()
                if not row:
                    problems.append(f"{p['id']}: 内联 verse_id 不存在 {vid}")
                    continue
                if not (label.startswith("《") and label.endswith("》")):
                    if _plain(label) not in poem_full(row["poem_id"]):
                        problems.append(
                            f"{p['id']}: 内联诗句「{label}」与 {vid} 所属诗文不符"
                        )
    return problems
