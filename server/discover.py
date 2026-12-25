"""发现层：订阅推荐 + 意念匹配。

词典规则驱动、无模型，复用 scripts.poetry_search.VerseIndex 的索引路径，
因此即使生产库近千万句也保持毫秒级响应。
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from scripts.poetry_search import VerseIndex, clean_title, fold_key

# 意象词典：把白话里的常见词映射到诗句意象标签（与 server.themes 的 THEME_RULES 呼应）。
# 命中后用标签作为检索词，命中结果带 reason，供前端解释「为什么想到这首」。
IMAGERY_LEXICON: dict[str, str] = {
    "月亮": "月", "月色": "月", "月光": "月", "明月": "月", "月": "月",
    "想家": "思乡", "故乡": "思乡", "思乡": "思乡", "家乡": "思乡",
    "离别": "送别", "送别": "送别", "告别": "送别", "分别": "送别", "离": "送别",
    "相思": "相思", "想念": "相思", "思念": "相思", "想你": "相思",
    "喝酒": "酒", "饮酒": "酒", "酒": "酒", "醉": "酒",
    "春天": "春", "春": "春", "花开": "春", "春风": "春",
    "秋天": "秋", "秋": "秋", "落叶": "秋",
    "山水": "山水", "旅行": "山水", "远行": "山水",
    "边塞": "边塞", "从军": "边塞",
    "怀古": "怀古", "历史": "怀古",
    "夫妻": "情", "相伴": "情", "相守": "情", "患难": "情", "一生": "情", "相处": "情",
}

# 未订阅 / 匿名时的默认推荐（教材级名家，保证冷启动也有好内容）。
DEFAULT_POETS = ["李白", "苏轼", "杜甫", "白居易"]

# 名家 → 代表作锚点（已验证：author 精确 + normalized_simple 前缀命中）。
# 用于订阅推荐，保证「订阅苏轼」拿到的是《水调歌头》《念奴娇》而非生僻句。
AUTHOR_ANCHORS: dict[str, list[str]] = {
    "苏轼": ["明月几时有", "但愿人长久", "大江东去", "竹杖芒鞋轻胜马", "不识庐山真面目", "欲把西湖比西子"],
    "李白": ["举杯邀明月", "金樽清酒", "天生我材必有用", "飞流直下三千尺", "长风破浪会有时", "床前看月光"],
    "杜甫": ["好雨知时节", "会当凌绝顶", "两个黄鹂鸣翠柳", "无边落木萧萧下", "安得广厦千万间"],
    "白居易": ["同是天涯沦落人", "野火烧不尽", "日出江花红胜火"],
    "王维": ["大漠孤烟直", "西出阳关无故人", "空山新雨后"],
    "辛弃疾": ["醉里挑灯看剑", "众里寻他千百度"],
    "李清照": ["寻寻觅觅", "知否知否", "生当作人杰"],
    "陆游": ["死去元知万事空", "王师北定中原日"],
}

# 意象 → 经典名句锚点（normalized_simple 前缀，已验证存在于全量库）。
# 意念匹配优先用这些锚点取回教材级名篇，避免函数库里大量生僻句的干扰。
IMAGERY_ANCHORS: dict[str, list[str]] = {
    "思乡": ["举头望山月", "低头思故乡", "明月何时照我还", "少小离家老大回", "烽火连三月"],
    "月": ["明月几时有", "举杯邀明月", "海上生明月", "秦时明月汉时关", "二十四桥明月夜"],
    "酒": ["对酒当歌", "金樽清酒", "会须一饮三百杯", "抽刀断水水更流"],
    "春": ["春眠不觉晓", "好雨知时节", "春色满园关不住", "竹外桃花三两枝"],
    "送别": ["西出阳关无故人", "海内存知己", "劝君更尽一杯酒", "桃花潭水"],
    "相思": ["相思相见知何日", "此物最相思", "枝上柳绵吹又少", "天涯何处无芳草"],
    "秋": ["停车坐爱枫林晚", "自古逢秋", "空山新雨后"],
    "边塞": ["大漠孤烟直", "长河落日圆", "醉卧沙场君莫笑", "黄沙百战穿金甲"],
    "山水": ["白日依山尽", "黄河入海流", "欲穷千里目", "飞流直下"],
    "怀古": ["大江东去", "千古江山", "念奴娇"],
    "情": ["在天愿作比翼鸟", "两情若是久长时", "愿得一心人", "曾经沧海难为水", "只愿君心似我心", "结发为夫妻"],
}


def detect_imagery(text: str) -> list[str]:
    """从一段白话里抽出意象标签（去重、保序）。"""
    found: list[str] = []
    for word, tag in IMAGERY_LEXICON.items():
        if word in text and tag not in found:
            found.append(tag)
    return found


def _author_verse(index: VerseIndex, author: str, max_items: int = 3) -> list[dict]:
    """名家代表作：author 精确 + 锚点前缀，每个锚点取一句最完整者，按诗去重。

    同一首名篇在库里常有多个刻本 / 序言变体（如「明月几时有，把酒问青天。」
    与「明月几时有，」），故每锚点只挑最长的一句并跨锚点按 poem_id + 开头去重，
    让不同锚点各自贡献一首不同名篇，而非被同一首的异文占满名额。
    """
    from scripts.poetry_search import like_escape

    from server.clues import _poem_paragraphs

    out: list[dict] = []
    seen_poems: set[str] = set()
    seen_fp: set[str] = set()
    for anchor in AUTHOR_ANCHORS.get(author, []):
        esc = like_escape(anchor)
        rows = index.conn.execute(
            "SELECT id, poem_id, dynasty, author, title, line_no, content, "
            "content_simple, normalized_simple, fame FROM verse WHERE author = ? "
            "AND normalized_simple LIKE ? ESCAPE '\\' ORDER BY line_no, id LIMIT 6",
            (author, f"{esc}%"),
        ).fetchall()
        # 优先取该锚点下最完整（去标点后最长）的一句，避免截断刻本
        rows = sorted(rows, key=lambda r: -len(r["normalized_simple"] or ""))
        for row in rows:
            pid = row["poem_id"]
            if pid in seen_poems:
                continue
            # 同一名篇的不同刻本 / 序言变体 poem_id 不同，用诗文指纹再去重
            fp = fold_key("".join(_poem_paragraphs(index.conn, pid)))[:14]
            if fp and fp in seen_fp:
                continue
            seen_poems.add(pid)
            if fp:
                seen_fp.add(fp)
            out.append({
                "verse_id": row["id"],
                "poem_id": row["poem_id"],
                "dynasty": row["dynasty"],
                "author": row["author"],
                "title": clean_title(row["title"]),
                "line_no": row["line_no"],
                "content": row["content"],
                "content_simple": row["content_simple"],
                "normalized_simple": row["normalized_simple"],
                "fame": row["fame"] or 0.0,
                "match": "author",
                "reason": author,
            })
            break  # 每个锚点只贡献一首，把名额留给后面的不同名篇
        if len(out) >= max_items:
            break
    return out


def recommendations(
    db_path: str,
    subscriptions: list[dict],
    limit: int = 6,
    offset: int = 0,
) -> dict:
    """根据订阅生成「今日为你而选」。

    - 诗人订阅：取该诗人名下干净名篇的首句；
    - 意象订阅：用意象标签做意念匹配；
    - 没有任何订阅：用默认名家兜底，避免空页。
    - `offset` 跳过前若干首，供「换一批」拉取订阅诗人的其他作品。
    返回 `items`（带 reason）与 `sources`（订阅来源，供前端展示）。
    """
    limit = max(1, min(limit, 12))
    offset = max(0, min(offset, 200))
    page_size = limit
    # 候选池放大到覆盖 offset 之后的批次，再从结果里切出本页
    limit = min(limit + offset, 120)
    poets: list[str] = []
    imageries: list[str] = []
    collections: list[str] = []
    for sub in subscriptions:
        kind = sub.get("kind")
        value = (sub.get("value") or "").strip()
        if not value:
            continue
        if kind == "poet" and value not in poets:
            poets.append(value)
        elif kind == "imagery" and value not in imageries:
            imageries.append(value)
        elif kind == "collection" and value not in collections:
            collections.append(value)

    index = VerseIndex(db_path)
    try:
        items: list[dict] = []
        seen: set[str] = set()
        seen_poems: set[str] = set()
        seen_open: set[str] = set()
        seen_lines: set[str] = set()

        def absorb(rows: list[dict], subscribed: bool = False) -> None:
            for row in rows:
                vid = row.get("verse_id")
                pid = row.get("poem_id", "")
                # 兜底句（_anchored_verses/top_verses）可能不带 normalized_simple，
                # 用 content_simple / content 去标点归一兜底，避免同诗开头撞车漏去重。
                norm = (row.get("normalized_simple") or row.get("content_simple")
                        or row.get("content") or "")
                if not row.get("normalized_simple"):
                    norm = re.sub(r"[，。！？；、：,.!?;:\s]", "", norm)
                opening = norm[:5]
                # 同一首诗/同一开头（异文、重复刻本）只取一句。
                # 若新句开头是已选句开头的子串（截断刻本），也视为重复跳过。
                overlap = bool(opening) and any(
                    opening in prior or prior in opening for prior in seen_open
                )
                if not vid or vid in seen or (pid and pid in seen_poems) or overlap:
                    continue
                # 同诗异文（《静夜思》繁简刻本「床前明月光／床前看月光」）poem_id 不同、
                # 开头也不同，但会有整句重合；按句去重视为同一首，避免一屏出现两次。
                lines: list[str] = []
                if pid:
                    lines = [
                        r["normalized_simple"] or ""
                        for r in index.conn.execute(
                            "SELECT normalized_simple FROM verse WHERE poem_id = ? "
                            "ORDER BY line_no LIMIT 12",
                            (pid,),
                        ).fetchall()
                    ]
                if any(
                    ln and len(ln) >= 5 and any(
                        prev and len(prev) >= 5 and (ln == prev or ln in prev or prev in ln)
                        for prev in seen_lines
                    )
                    for ln in lines
                ):
                    continue
                seen.add(vid)
                if pid:
                    seen_poems.add(pid)
                if opening:
                    seen_open.add(opening)
                for ln in lines:
                    if ln and len(ln) >= 5:
                        seen_lines.add(ln)
                # 附上全诗段落，前端诗笺可直接展示，不必二次请求
                poem = index.get_poem(pid)
                item = dict(row)
                item["poem"] = poem
                item["subscribed"] = subscribed
                items.append(item)

        # 诗单订阅优先：按诗单名篇逐份轮转取句，多份订阅不互相挤掉
        if collections:
            from server import collections as cols
            from server.clues import _poem_paragraphs, clean_title
            all_cols = cols.load_collections(index.conn, db_path, collections)
            rows_by_col = []
            for cid in collections:
                members = all_cols.get(cid) or []
                picked = []
                for m in members:
                    paras = m.get("paragraphs") or _poem_paragraphs(index.conn, m["poem_id"])
                    picked.append({
                        "verse_id": m["verse_id"],
                        "poem_id": m["poem_id"],
                        "dynasty": m.get("dynasty") or "",
                        "author": m.get("author") or "",
                        "title": clean_title(m.get("title") or ""),
                        "content": m.get("content") or (paras[0] if paras else ""),
                        "normalized_simple": (paras[0] if paras else ""),
                        "subscribed": True,
                    })
                if picked:
                    rows_by_col.append(picked)
            for i in range(limit):
                for picked in rows_by_col:
                    if i < len(picked):
                        absorb([picked[i]], subscribed=True)
                        if len(items) >= limit:
                            break
                if len(items) >= limit:
                    break

        # 诗人订阅优先：每位订阅诗人轮转取锚点代表作，尽量填满整屏，
        # 不让「月」等通用意象兜底把订阅对象挤掉。
        if poets and len(items) < limit:
            by_poet = {p: _author_verse(index, p, max_items=limit) for p in poets}
            for i in range(limit):
                for p in poets:
                    if i < len(by_poet[p]):
                        absorb([by_poet[p][i]], subscribed=True)
                        if len(items) >= limit:
                            break
                if len(items) >= limit:
                    break
            # 锚点不足的订阅诗人，用其作者专题名篇补足（仍属于订阅对象）。
            # 各诗人的候选交错合并（round-robin），避免某一位诗人占满全部名额、
            # 其余订阅对象一首都轮不到。
            room = limit - len(items)
            if room > 0:
                from server import collections as cols
                from server.clues import _poem_paragraphs, clean_title as _cl
                picked_by_poet: list[list[dict]] = []
                for p in poets:
                    col_id = f"author:{p}"
                    members = cols.load_collections(index.conn, db_path, [col_id]).get(col_id) or []
                    picked = []
                    for m in members:
                        paras = m.get("paragraphs") or _poem_paragraphs(index.conn, m["poem_id"])
                        picked.append({
                            "verse_id": m["verse_id"],
                            "poem_id": m["poem_id"],
                            "dynasty": m.get("dynasty") or "",
                            "author": m.get("author") or p,
                            "title": _cl(m.get("title") or ""),
                            "content": m.get("content") or (paras[0] if paras else ""),
                            "normalized_simple": paras[0] if paras else "",
                        })
                    picked_by_poet.append(picked)
                merged: list[dict] = []
                rounds = max((len(lst) for lst in picked_by_poet), default=0)
                for idx in range(rounds):
                    for lst in picked_by_poet:
                        if idx < len(lst):
                            merged.append(lst[idx])
                for m in merged:
                    if len(items) >= limit:
                        break
                    absorb([m], subscribed=True)
                # 专题也落空且无锚点的诗人，退回按作者直接取句
                room = limit - len(items)
                if room > 0:
                    for p in poets:
                        if p in AUTHOR_ANCHORS or room <= 0:
                            continue
                        absorb(index.by_authors([p], per_author=2)[:room], subscribed=True)
                        room = limit - len(items)

        # 意象订阅：经典锚点 + 泛匹配名篇大池，池子够大才能换一批翻看其他名篇
        if imageries:
            room = limit - len(items)
            if room > 0:
                absorb(_imagery_candidates(index, str(db_path), imageries, room), subscribed=True)

        # 无任何订阅：默认名家名篇 + 经典意象兜底
        if not poets and not imageries and not collections:
            for poet in DEFAULT_POETS[:3]:
                absorb(_author_verse(index, poet, max_items=1)[:1])
            room = limit - len(items)
            if room > 0:
                extra_tags = ["月", "思乡", "酒", "春", "送别", "边塞", "山水", "怀古", "相思", "秋"]
                # 多取一些候选：已选诗与同诗异文会在 absorb 里被跳过，预留损耗才能填满一屏
                absorb(_anchored_verses(
                    index, extra_tags, room + len(seen_poems) + 6, set(seen_poems)
                ))

        # 兜底：锚点全落空（如小样本库 / 冷门订阅）时退回按作者/热门取句
        if not items:
            pool = poets or DEFAULT_POETS[:2]
            absorb(index.by_authors(pool, per_author=2)[:limit])
        if not items:
            for top in index.top_verses(limit):
                absorb([top])

        from server import collections as cols
        source_names = (
            [f"订阅·{cols.collection_info(c)['name']}" for c in collections if cols.collection_info(c)]
            + [f"订阅·{p}" for p in poets]
            + [f"意象·{t}" for t in imageries]
        )
        return {
            "items": items[offset:offset + page_size],
            "sources": source_names or ["为你精选"],
        }
    finally:
        index.close()


# ---------- 意象候选池：泛匹配名篇 + 落盘缓存（支持换一批翻看其他名篇） ----------

IMAGERY_POOL_KEEP = 300        # 每个意象标签保留的名篇句数（足够换几十批）
IMAGERY_POOL_SCAN_CAP = 6000   # 泛匹配扫描采样上限（按库内行序取样后按名篇排序）
_imagery_cache_lock = threading.Lock()


def _imagery_cache_sig(db_path: str) -> str:
    st = Path(db_path).stat()
    return f"{st.st_size}|{int(st.st_mtime)}|v1"


def _imagery_cache_rows(conn, db_path: str, tag: str) -> list[dict]:
    """某个意象标签的泛匹配名篇池，落盘缓存 <db>.imagery.json，按库指纹失效。

    首次构建对 verse 表做一次 LIKE 全表扫描（线上约 1~3s），之后毫秒级；
    启动预热提前算好，用户首次进订阅流不等待。
    """
    cache = Path(str(db_path) + ".imagery.json")
    sig = _imagery_cache_sig(db_path)
    with _imagery_cache_lock:
        try:
            raw = json.loads(cache.read_text(encoding="utf-8"))
            if raw.get("sig") != sig:
                raw = {"sig": sig, "data": {}}
        except (OSError, ValueError):
            raw = {"sig": sig, "data": {}}
        data = raw.setdefault("data", {})
        if tag in data:
            return data[tag]
        esc = tag.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = conn.execute(
            "SELECT id, poem_id, dynasty, author, title, line_no, content, content_simple, "
            "normalized_simple, fame FROM verse WHERE normalized_simple LIKE ? ESCAPE '\\' LIMIT ?",
            (f"%{esc}%", IMAGERY_POOL_SCAN_CAP),
        ).fetchall()
        ranked = sorted(rows, key=VerseIndex._fame_key)[:IMAGERY_POOL_KEEP]
        out = [
            {
                "verse_id": r["id"], "poem_id": r["poem_id"], "dynasty": r["dynasty"],
                "author": r["author"], "title": clean_title(r["title"]),
                "line_no": r["line_no"], "content": r["content"],
                "content_simple": r["content_simple"],
                "normalized_simple": r["normalized_simple"],
                "fame": r["fame"] or 0.0,
            }
            for r in ranked
        ]
        data[tag] = out
        try:
            cache.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return out


def _imagery_candidates(
    index: VerseIndex, db_path: str, tags: list[str], max_items: int
) -> list[dict]:
    """意象订阅候选池：经典锚点排最前，泛匹配名篇补足；跨标签交错合并。

    池子规模远超一屏，配合 offset 即可「换一批」翻看订阅意象的其他名篇。
    """
    from scripts.poetry_search import like_escape

    by_tag: list[list[dict]] = []
    for tag in tags:
        picked: list[dict] = []
        seen: set[str] = set()

        def _push(row, pool: list[dict], seen: set[str], tag: str) -> None:
            if row["poem_id"] in seen:
                return
            seen.add(row["poem_id"])
            pool.append({
                "verse_id": row["id"], "poem_id": row["poem_id"], "dynasty": row["dynasty"],
                "author": row["author"], "title": clean_title(row["title"]),
                "line_no": row["line_no"], "content": row["content"],
                "content_simple": row["content_simple"],
                "normalized_simple": row["normalized_simple"],
                "fame": row["fame"] or 0.0,
                "score": 950, "match": "imagery", "reason": tag,
            })

        for anchor in IMAGERY_ANCHORS.get(tag, []):
            # 锚点命中名篇首句种子时取原篇（如「对酒当歌」→ 曹操《短歌行》）；
            # 未命中再退回归一前缀匹配，按名篇优先/规整度挑最干净的一句。
            row = index.famous_seed_row(anchor)
            if row is None:
                esc = like_escape(anchor)
                rows = index._rows(
                    "normalized_simple LIKE ? ESCAPE '\\'", (f"{esc}%",), 30
                )
                # 非种子锚点：优先完整整联，同长时按名篇/规整度挑最干净的一句
                if rows:
                    row = sorted(
                        rows,
                        key=lambda r: (-len(r["normalized_simple"] or ""), index._fame_key(r)),
                    )[0]
            if row is not None:
                _push(row, picked, seen, tag)
        for r in _imagery_cache_rows(index.conn, db_path, tag):
            if r["poem_id"] in seen:
                continue
            seen.add(r["poem_id"])
            item = dict(r)
            item.update({"score": 950, "match": "imagery", "reason": tag})
            picked.append(item)
        by_tag.append(picked)

    merged: list[dict] = []
    rounds = max((len(x) for x in by_tag), default=0)
    for idx in range(rounds):
        for lst in by_tag:
            if idx < len(lst):
                merged.append(lst[idx])
    return merged[:max_items]


def warm_imagery_pools(db_path: str) -> None:
    """启动预热：把常用意象标签的候选池提前算好（缓存命中时毫秒级）。"""
    try:
        index = VerseIndex(db_path)
    except Exception:
        return
    try:
        for tag in sorted(set(IMAGERY_LEXICON.values()) | set(IMAGERY_ANCHORS)):
            try:
                _imagery_cache_rows(index.conn, db_path, tag)
            except Exception:
                continue
    finally:
        index.close()


def _anchored_verses(
    index: VerseIndex,
    tags: list[str],
    limit: int,
    seen_poems: set[str] | None = None,
) -> list[dict]:
    """按意象的经典锚点（索引前缀）取回名篇，保证联想质量。"""
    from scripts.poetry_search import like_escape

    out: list[dict] = []
    used = seen_poems if seen_poems is not None else set()
    for tag in tags:
        for anchor in IMAGERY_ANCHORS.get(tag, []):
            # 锚点命中名篇首句种子时取种子作者原篇（如「秦时明月汉时关」→
            # 王昌龄《出塞》），不被同句的冷门仿作（《雜曲歌辭 蓋羅縫》）占位；
            # 未命中再退回归一前缀匹配，按名篇优先/规整度挑最干净的一句。
            row = index.famous_seed_row(anchor)
            if row is None:
                esc = like_escape(anchor)
                rows = index._rows(
                    "normalized_simple LIKE ? ESCAPE '\\'", (f"{esc}%",), 30
                )
                # 非种子锚点：优先完整整联，同长时按名篇/规整度挑最干净的一句
                if rows:
                    row = sorted(
                        rows,
                        key=lambda r: (-len(r["normalized_simple"] or ""), index._fame_key(r)),
                    )[0]
            if row is None:
                continue
            pid = row["poem_id"]
            if pid in used:
                continue
            used.add(pid)
            out.append({
                "verse_id": row["id"],
                "poem_id": row["poem_id"],
                "dynasty": row["dynasty"],
                "author": row["author"],
                "title": clean_title(row["title"]),
                "line_no": row["line_no"],
                "content": row["content"],
                "content_simple": row["content_simple"],
                "fame": row["fame"] or 0.0,
                "score": 950,
                "match": "imagery",
                "reason": tag,
            })
            if len(out) >= limit:
                return out
    return out


def associate_text(db_path: str, text: str, limit: int = 6) -> dict:
    """一段想法（未含诗句）→ 联想到的诗句。经典锚点优先，再补意象泛匹配。"""
    index = VerseIndex(db_path)
    try:
        tags = detect_imagery(text)
        items = _anchored_verses(index, tags, limit)
        if len(items) < limit:
            more = index.associate(text, tags, limit=limit - len(items))
            seen = {item["verse_id"] for item in items}
            for item in more:
                if item["verse_id"] not in seen:
                    items.append(item)
                    seen.add(item["verse_id"])
                if len(items) >= limit:
                    break
        # 繁简同句去重：disp() 转简后同一句的两个刻本版本会显示成同一行。
        deduped: list[dict] = []
        seen_open: set[str] = set()
        for item in items:
            opening = fold_key(item.get("content", ""))[:14]
            if opening and opening in seen_open:
                continue
            if opening:
                seen_open.add(opening)
            item["reason_kind"] = "imagery"
            deduped.append(item)
        # 兜底：意象词典没命中（如「夫妻相处」这类白话）也不能让写作无诗可挂，
        # 退回默认名家名篇，保证任何想法都至少联想到一句可作线索的诗。
        if not deduped:
            seen_poems = {item.get("poem_id") for item in deduped}
            for poet in DEFAULT_POETS[:3]:
                for row in _author_verse(index, poet)[:1]:
                    if row["poem_id"] not in seen_poems:
                        row["reason_kind"] = "classic"
                        row["reason"] = "经典"
                        deduped.append(row)
                        seen_poems.add(row["poem_id"])
                    if len(deduped) >= min(limit, 2):
                        break
                if len(deduped) >= min(limit, 2):
                    break
        if not deduped:
            for row in index.top_verses(min(limit, 2)):
                row["reason_kind"] = "classic"
                row["reason"] = "经典"
                deduped.append(row)
        # 附全诗段落：verse.content 是按逗号切分的半句，前端据此补全为完整语义句，
        # 避免出现「国破山河在，」这类半句卡片。按 poem_id 缓存，代价可忽略。
        out = deduped[:limit]
        para_cache: dict[str, list[str]] = {}
        for item in out:
            pid = item.get("poem_id")
            if not pid:
                continue
            if pid not in para_cache:
                poem = index.get_poem(pid)
                para_cache[pid] = poem["paragraphs"] if poem else []
            item["paragraphs"] = para_cache[pid]
        return {"items": out, "imagery": tags}
    finally:
        index.close()
