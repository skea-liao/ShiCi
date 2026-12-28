"""首页人物志轮播：自动抓取长文、年谱、小说、公开共建作品中的吸引力片段。

挑选原则：
- 长度适中（45–135 字优先，卡片 4 行内能读完主体），有具体动作、意象、对话或转折；
- 避开纯标题、目录行、过短感叹与年份堆砌的年表流水账；
- 同类型内优先覆盖不同章节 / 人生阶段 / 不同作品，避免连着三段出自同一处；
- 四类严格轮流穿插（长文 → 年谱 → 小说 → 共建，某类暂缺时跳过该类继续轮换）；
- 按日期确定性换批：同一天内顺序稳定，跨天自动换一批新片段。
"""

from __future__ import annotations

import hashlib
import random
import re
import sqlite3
from datetime import date
from functools import lru_cache
from html.parser import HTMLParser

from urllib.parse import quote

from server.materials import MATERIALS, WEB_DIR
from server.profile_notes import block_key_for
from server.profiles_data import PROFILES

# 有画面感 / 情感张力的意象与动作词（命中即加分，上限封顶，避免堆词刷分）
IMAGERY_WORDS = (
    "酒", "月", "雪", "花", "江", "湖", "海", "山", "雨", "风", "剑", "灯", "梦",
    "泪", "笑", "歌", "诗", "词", "归", "别", "愁", "孤", "醉", "病", "耕", "种",
    "赤壁", "黄州", "惠州", "儋州", "杭州", "密州", "江南", "长安", "汴京", "淮河",
    "长江", "西湖", "种田", "东坡", "突围", "擒", "叛", "骑马", "登", "望", "听",
)
DIALOGUE_HINTS = ("：“", "道：", "问：", "曰：", "“", "《", "「")
YEAR_RE = re.compile(r"(?:1[0-2]\d{2}|9\d{2})\s*年")

KIND_LABELS = {
    "profile": "长文",
    "chronicle": "年谱",
    "novel": "小说",
    "work": "共建",
}


class _BlockStreamParser(HTMLParser):
    """按文档顺序提取 h2 与 p 文本；<p> 口径与 materials._ParagraphParser 完全一致。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stream: list[tuple[str, str]] = []
        self._buf: list[str] = []
        self._tag = ""
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("style", "script"):
            self._skip += 1
            return
        if self._skip or tag not in ("p", "h2"):
            return
        self._tag = tag
        self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script"):
            self._skip = max(0, self._skip - 1)
            return
        if self._skip or not self._tag:
            return
        if tag == self._tag:
            self.stream.append((tag, "".join(self._buf)))
            self._tag = ""
            self._buf = []

    def handle_data(self, data: str) -> None:
        if not self._skip and self._tag:
            self._buf.append(data)


@lru_cache(maxsize=8)
def material_block_contexts(material_key: str) -> list[dict]:
    """返回 [{block_key, text, chapter, heading}]，与 load_material_blocks 的 bN 严格同序。"""
    meta = MATERIALS.get(material_key)
    if not meta:
        return []
    out: list[dict] = []
    cur_heading = ""
    cur_chapter = 0
    for rel in meta["files"]:
        path = WEB_DIR / rel
        if not path.is_file():
            continue
        parser = _BlockStreamParser()
        parser.feed(path.read_text(encoding="utf-8"))
        parser.close()
        for tag, text in parser.stream:
            if tag == "h2":
                clean = re.sub(r"\s+", " ", text).strip()
                m = re.match(r"^第\s*(\d+)\s*章\s*(.*)$", clean)
                if m:
                    cur_chapter = int(m.group(1))
                    cur_heading = m.group(2).strip() or clean
                else:
                    cur_heading = clean
                continue
            if cur_chapter == 0 and meta["kind"] == "novel":
                cur_chapter = 1
            out.append({
                "block_key": f"b{len(out)}",
                "text": text,
                "chapter": cur_chapter if meta["kind"] == "novel" else 0,
                "heading": cur_heading,
            })
    return out


def clean_prose_markup(text: str) -> str:
    """去掉长文 [[v:id|显示]] 与 [[人名]] 标记，去掉年谱段首项目符号，得到适合卡片展示的干净文本。"""
    t = str(text or "")
    t = re.sub(r"\[\[v:[^|\]]+\|([^\]]+)\]\]", r"\1", t)
    t = re.sub(r"\[\[([^\]]+)\]\]", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = t.lstrip("·•").strip()
    return t


def clean_plain(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def score_text(text: str, kind: str) -> float:
    """吸引力评分：只负责候选排序，非绝对度量。"""
    t = clean_plain(text)
    n = len(t)
    if n < 32:
        return -100.0
    # 纯年份/目录式片段降权
    if len(t) < 55 and t.count("、") >= 4:
        return -20.0

    score = 0.0
    if 48 <= n <= 128:
        score += 24.0
    elif 36 <= n < 48 or 128 < n <= 155:
        score += 14.0
    else:
        score += 5.0

    hits = sum(1 for w in IMAGERY_WORDS if w in t)
    score += min(20.0, hits * 1.8)

    dialogue_hits = sum(t.count(d) for d in DIALOGUE_HINTS)
    if dialogue_hits:
        score += min(8.0, 3.0 + dialogue_hits)

    if "？" in t or "!" in t or "！" in t:
        score += 3.0

    years = len(YEAR_RE.findall(t))
    if years >= 3:
        score -= 12.0
    elif years == 1 and kind != "chronicle":
        score += 1.5

    # 年谱里避免全是官名任免的公文式罗列
    if kind == "chronicle" and sum(t.count(w) for w in ("授", "除", "罢", "迁", "知")) >= 4 and hits <= 3:
        score -= 8.0

    # 稳定微扰：同分候选分散，避免永远选中相邻段落
    digest = hashlib.md5(t[:48].encode("utf-8")).hexdigest()
    score += (int(digest[:4], 16) % 1000) / 1000.0
    return score


def make_excerpt(text: str, limit: int = 104) -> str:
    t = clean_plain(text)
    if len(t) <= limit:
        return t
    cut = t[:limit]
    # 优先在最近的自然句读处收尾，避免半句话悬着
    best = max(cut.rfind(p) for p in ("。", "！", "？", "；"))
    if best >= int(limit * 0.55):
        cut = cut[: best + 1]
    else:
        comma = max(cut.rfind("，"), cut.rfind("、"))
        if comma >= int(limit * 0.6):
            cut = cut[:comma]
        cut = cut.rstrip("，。、；：") + "……"
    if cut.endswith(("……", "。", "！", "？")):
        return cut
    return cut + "……"


def _short_heading(heading: str, title: str) -> str:
    h = str(heading or "").strip()
    if "·" in h:
        parts = [p.strip() for p in h.split("·") if p.strip()]
        if parts:
            h = parts[-1]
    h = h[:12]
    return f"{h}" if h else (title or "")


def _pick_diverse(
    pool: list[dict], group_key: str, take: int, seed: int
) -> list[dict]:
    """在高分池内按日期确定性洗牌，并优先选 group_key 互不相同的片段。"""
    if not pool:
        return []
    rng = random.Random(f"{seed}:{group_key}:{len(pool)}")
    # 高分前若干名作为当日候选池，洗出随机顺序但保留高分优先权重
    ranked = sorted(pool, key=lambda x: (-x["_score"], x["id"]))
    top = ranked[: max(take * 6, 18)]
    rng.shuffle(top)
    chosen: list[dict] = []
    seen_groups: set[str] = set()
    deferred: list[dict] = []
    for item in top:
        g = item.get(group_key, "")
        if g and g in seen_groups:
            deferred.append(item)
            continue
        chosen.append(item)
        if g:
            seen_groups.add(g)
        if len(chosen) >= take:
            return chosen
    for item in deferred + ranked:
        if item in chosen:
            continue
        chosen.append(item)
        if len(chosen) >= take:
            break
    return chosen


def _dedup_items(items: list[dict]) -> list[dict]:
    seen: list[str] = []
    out = []
    for it in items:
        sig = clean_plain(it["text"])[:18]
        if not sig or any(sig[:12] in s or s[:12] in sig for s in seen):
            continue
        seen.append(sig)
        out.append(it)
    return out


def _longform_candidates() -> list[dict]:
    out: list[dict] = []
    for prof in PROFILES:
        author = prof.get("author") or ""
        author_q = quote(author, safe="")
        title = prof.get("title") or ""
        for i, raw in enumerate(prof.get("intro") or []):
            text = clean_prose_markup(raw)
            s = score_text(text, "profile")
            if s > 0:
                out.append({
                    "id": f"profile:{author}:intro:{i}",
                    "kind": "profile",
                    "author": author,
                    "heading": f"{author} · {_short_heading(prof.get('subtitle'), title)}",
                    "sub": title,
                    "group": "intro",
                    "text": text,
                    "block_key": f"intro:{i}",
                    "chapter": 0,
                    "slug": "",
                    "work_id": "",
                    "href": f"#/profile/{author_q}?b=intro%3A{i}",
                    "_score": s,
                })
        for si, sec in enumerate(prof.get("sections") or []):
            sub = _short_heading(sec.get("heading"), title)
            for bi, blk in enumerate(sec.get("blocks") or []):
                if blk.get("t") != "p":
                    continue
                text = clean_prose_markup(blk.get("v") or "")
                s = score_text(text, "profile")
                if s <= 0:
                    continue
                bkey = block_key_for(si, bi)
                out.append({
                    "id": f"profile:{author}:{bkey}",
                    "kind": "profile",
                    "author": author,
                    "heading": f"{author} · {sub}",
                    "sub": sub,
                    "group": sec.get("heading") or bkey,
                    "text": text,
                    "block_key": bkey,
                    "chapter": 0,
                    "slug": "",
                    "work_id": "",
                    "href": f"#/profile/{author_q}?b={quote(bkey, safe='')}",
                    "_score": s,
                })
        for i, raw in enumerate(prof.get("outro") or []):
            text = clean_prose_markup(raw)
            s = score_text(text, "profile")
            if s > 0:
                out.append({
                    "id": f"profile:{author}:outro:{i}",
                    "kind": "profile",
                    "author": author,
                    "heading": f"{author} · 尾声",
                    "sub": title,
                    "group": "outro",
                    "text": text,
                    "block_key": f"outro:{i}",
                    "chapter": 0,
                    "slug": "",
                    "work_id": "",
                    "href": f"#/profile/{author_q}?b=outro%3A{i}",
                    "_score": s,
                })
    return _dedup_items(out)


def _material_candidates(material_key: str, kind: str, slug: str) -> list[dict]:
    meta = MATERIALS.get(material_key) or {}
    author = meta.get("profile_author") or ""
    title = meta.get("title") or ""
    out: list[dict] = []
    for ctx in material_block_contexts(material_key):
        text = clean_prose_markup(ctx["text"])
        s = score_text(text, kind)
        if s <= 0:
            continue
        bkey = ctx["block_key"]
        if kind == "novel":
            label = ctx["heading"] or title
            who = f"{author} · {label[:12]}"
            group = ctx["heading"] or bkey
        else:
            who = f"{author} · 年谱长卷"
            group = (ctx["text"][:8] or bkey)
        href = f"#/{'novel' if kind == 'novel' else 'chronicle'}/{slug}?b={bkey}"
        if kind == "novel":
            href += f"&ch={ctx['chapter'] or 1}"
        out.append({
            "id": f"{kind}:{material_key}:{bkey}",
            "kind": kind,
            "author": author,
            "heading": who,
            "sub": label if kind == "novel" else title,
            "group": group,
            "text": text,
            "block_key": bkey,
            "chapter": ctx["chapter"],
            "slug": slug,
            "work_id": "",
            "href": href,
            "_score": s,
        })
    return _dedup_items(out)


def _work_candidates(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT w.id, w.profile_author, w.title, w.paragraphs, w.summary,
               (SELECT COUNT(*) FROM profile_note n WHERE n.work_id = w.id) AS note_total
        FROM profile_work w
        WHERE w.deleted_at = '' AND w.visibility = 'public'
        ORDER BY w.updated_at DESC, w.id DESC
        LIMIT 200
        """
    ).fetchall()
    import json

    out: list[dict] = []
    for row in rows:
        try:
            paras = json.loads(row["paragraphs"] or "[]")
        except Exception:
            paras = []
        if not isinstance(paras, list):
            continue
        note_total = int(row["note_total"] or 0)
        best_for_work: list[dict] = []
        for idx, text in enumerate(paras):
            text = str(text or "").strip()
            s = score_text(text, "work")
            if s <= 0:
                continue
            # 读者评论热度加成：被划线讨论过的作品优先被看见
            s += min(12.0, note_total * 2.5)
            bkey = f"p{idx}"
            best_for_work.append({
                "id": f"work:{row['id']}:{bkey}",
                "kind": "work",
                "author": row["profile_author"] or "",
                "heading": f"{row['profile_author'] or ''} · {row['title'] or '共建作品'}".strip(" ·"),
                "sub": row["title"] or "共建作品",
                "group": row["id"],
                "text": text,
                "block_key": bkey,
                "chapter": 0,
                "slug": "",
                "work_id": row["id"],
                "note_count": note_total,
                "href": f"#/work/{row['id']}?b={bkey}",
                "_score": s,
            })
        best_for_work.sort(key=lambda x: -x["_score"])
        # 每篇共建作品最多贡献 2 个最佳段落，避免单篇刷屏
        out.extend(best_for_work[:2])
    return _dedup_items(out)


def list_people_featured(conn: sqlite3.Connection, per_kind: int = 3, today: date | None = None) -> dict:
    """四类各取至多 per_kind 条高分片段，按 长文→年谱→小说→共建 轮流穿插。"""
    today = today or date.today()
    seed = int(today.strftime("%Y%m%d"))
    pools = {
        "profile": _longform_candidates(),
        "chronicle": _material_candidates("chronicle:sushi", "chronicle", "sushi"),
        "novel": _material_candidates("novel:xinqiji", "novel", "xinqiji"),
        "work": _work_candidates(conn),
    }
    picked = {
        kind: _pick_diverse(pool, "group", per_kind, seed)
        for kind, pool in pools.items()
    }
    order = ["profile", "chronicle", "novel", "work"]
    items: list[dict] = []
    for round_idx in range(per_kind):
        for kind in order:
            bucket = picked.get(kind) or []
            if round_idx >= len(bucket):
                continue
            raw = bucket[round_idx]
            item = {k: v for k, v in raw.items() if k not in ("_score", "group")}
            item["kind_label"] = KIND_LABELS[kind]
            item["excerpt"] = make_excerpt(raw["text"])
            item["char_count"] = len(clean_plain(raw["text"]))
            items.append(item)
    return {"date": today.isoformat(), "total": len(items), "items": items}
