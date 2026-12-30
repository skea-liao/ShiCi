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
# 只收完整词/短语，不做单字子串匹配：旧版「月/离/春/秋」会把「下个月」「距离」
# 「离职」「春秋」误判成月亮/送别/季节，所有词条都必须是自然表达里成词的说法。
IMAGERY_LEXICON: dict[str, str] = {
    "月亮": "月", "月色": "月", "月光": "月", "明月": "月", "赏月": "月",
    "望月": "月", "月圆": "月", "月夜": "月", "弯月": "月", "月下": "月",
    "想家": "思乡", "故乡": "思乡", "思乡": "思乡", "家乡": "思乡",
    "回家": "思乡", "归乡": "思乡", "乡愁": "思乡",
    "离别": "送别", "送别": "送别", "告别": "送别", "分别": "送别",
    "离开": "送别", "离愁": "送别", "挥手": "送别",
    "相思": "相思", "想念": "相思", "思念": "相思", "想你": "相思", "牵挂": "相思",
    "喝酒": "酒", "饮酒": "酒", "醉酒": "酒", "美酒": "酒", "举杯": "酒",
    "对饮": "酒", "独酌": "酒", "借酒": "酒", "杯酒": "酒", "酒": "酒",
    "春天": "春", "春日": "春", "春风": "春", "花开": "春", "春色": "春",
    "春意": "春", "春暖": "春",
    "秋天": "秋", "秋风": "秋", "秋叶": "秋", "落叶": "秋", "秋意": "秋", "深秋": "秋",
    "山水": "山水", "旅行": "山水", "远行": "山水", "登高": "山水", "爬山": "山水", "看海": "山水",
    "边塞": "边塞", "从军": "边塞", "大漠": "边塞", "塞外": "边塞",
    "怀古": "怀古", "历史": "怀古", "古迹": "怀古", "古城": "怀古",
    "夫妻": "情", "相伴": "情", "相守": "情", "患难": "情", "一生": "情",
    "相处": "情", "陪伴": "情",
    # v0.102.0：补齐高频处境/季节，避免「失业了」「下雪了」这类真实想法全部落空。
    "下雪": "雪", "雪天": "雪", "白雪": "雪", "飞雪": "雪", "风雪": "雪",
    "寒雪": "雪", "雪景": "雪", "初雪": "雪",
    "失业": "失意", "失意": "失意", "失败": "失意", "挫折": "失意", "迷茫": "失意",
    "低谷": "失意", "落魄": "失意", "难过": "失意", "伤心": "失意", "委屈": "失意",
    "孤独": "孤独", "孤单": "孤独", "寂寞": "孤独", "一个人": "孤独", "独处": "孤独",
    "豁达": "豁达", "释怀": "豁达", "看开": "豁达", "放下": "豁达",
    "顺其自然": "豁达", "平和": "豁达",
    "豪迈": "豪迈", "壮志": "豪迈", "热血": "豪迈", "梦想": "豪迈",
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
    "雪": ["千山鸟飞绝", "晚来天欲雪", "忽如一夜春风来", "窗含西岭千秋雪"],
    "失意": ["长风破浪会有时", "山重水复疑无路", "天生我材必有用", "莫愁前路无知己"],
    "孤独": ["独在异乡为异客", "举杯邀明月", "无言独上西楼", "月落乌啼霜满天"],
    "豁达": ["一蓑烟雨任平生", "也无风雨也无晴", "行到水穷处", "坐看云起时", "莫听穿林打叶声"],
    "豪迈": ["大江东去", "老夫聊发少年狂", "会当凌绝顶", "晴空一鹤排云上", "长风破浪会有时"],
}

# 无命中时的推荐池（首句均为公认知名度种子，取自 VerseIndex._FAMOUS_BY_AUTHOR）。
# 返回顺序按输入文本的稳定摘要轮换：同一输入结果稳定、不同输入不会永远同一首。
RECOMMEND_SEEDS: list[str] = [
    "花间一壶酒", "明月几时有", "好雨知时节", "空山新雨后", "春眠不觉晓",
    "白日依山尽", "墙角数枝梅", "千山鸟飞绝", "清明时节雨纷纷", "锦瑟无端五十弦",
    "对酒当歌", "结庐在人境", "醉里挑灯看剑", "寻寻觅觅", "大江东去",
    "莫笑农家腊酒浑", "浔阳江头夜送客", "君自故乡来", "岱宗夫如何", "独在异乡为异客",
    "离离原上草", "春江潮水连海平", "床前明月光", "竹外桃花三两枝", "山光忽西落",
]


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


def _collection_candidates(index: VerseIndex, db_path: str, cid: str) -> list[dict]:
    """一份订阅诗单的全部候选句（按诗单名篇顺序）。"""
    from server import collections as cols
    from server.clues import _poem_paragraphs

    members = cols.load_collections(index.conn, db_path, [cid]).get(cid) or []
    picked: list[dict] = []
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
    return picked


def _poet_candidates(
    index: VerseIndex, db_path: str, poet: str, max_items: int
) -> list[dict]:
    """一位订阅诗人的候选：代表作锚点在前，作者专题名篇补足。"""
    from server import collections as cols
    from server.clues import _poem_paragraphs

    picked = [dict(row) for row in _author_verse(index, poet, max_items=max_items)]
    col_id = f"author:{poet}"
    members = cols.load_collections(index.conn, db_path, [col_id]).get(col_id) or []
    for m in members:
        paras = m.get("paragraphs") or _poem_paragraphs(index.conn, m["poem_id"])
        picked.append({
            "verse_id": m["verse_id"],
            "poem_id": m["poem_id"],
            "dynasty": m.get("dynasty") or "",
            "author": m.get("author") or poet,
            "title": clean_title(m.get("title") or ""),
            "content": m.get("content") or (paras[0] if paras else ""),
            "normalized_simple": paras[0] if paras else "",
        })
    if not picked:
        picked = [dict(row) for row in index.by_authors([poet], per_author=max_items)]
    return picked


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
    ordered_sources: list[tuple[str, str]] = []
    for sub in subscriptions:
        kind = sub.get("kind")
        value = (sub.get("value") or "").strip()
        if not value:
            continue
        if kind == "poet" and value not in poets:
            poets.append(value)
            ordered_sources.append((kind, value))
        elif kind == "imagery" and value not in imageries:
            imageries.append(value)
            ordered_sources.append((kind, value))
        elif kind == "collection" and value not in collections:
            collections.append(value)
            ordered_sources.append((kind, value))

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

        # 所有订阅来源（诗单 / 诗人 / 意象）同权轮转交错：组合订阅时每类都能
        # 在每一屏出现，不会因为诗单候选先把整屏占满而把诗人挤掉；多份诗单、
        # 多位诗人之间也同样交替。按订阅顺序建队列，先订的更靠前。
        queues: list[list[dict]] = []
        for kind, value in ordered_sources:
            if kind == "collection":
                queues.append(_collection_candidates(index, db_path, value))
            elif kind == "poet":
                queues.append(_poet_candidates(index, db_path, value, limit))
            else:
                queues.append(_imagery_candidates(
                    index, str(db_path), [value], max(limit * 2, 12)
                ))
        queues = [q for q in queues if q]
        rounds = max((len(q) for q in queues), default=0)
        for idx in range(rounds):
            for q in queues:
                if idx >= len(q):
                    continue
                absorb([q[idx]], subscribed=True)
                if len(items) >= limit:
                    break
            if len(items) >= limit:
                break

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


def _poem_info(index: VerseIndex, poem_id: str, cache: dict) -> tuple[list, dict | None]:
    """按 poem_id 缓存整诗段落与元数据（同一次联想里多句命中同诗只查一次）。"""
    if poem_id not in cache:
        poem = index.get_poem(poem_id) if poem_id else None
        paras = poem.get("paragraphs") if poem and isinstance(poem.get("paragraphs"), list) else []
        cache[poem_id] = (paras, poem)
    return cache[poem_id]


def _is_famous_poem(index: VerseIndex, poem_id: str, author: str, cache: dict) -> bool:
    """命中诗句是否出自公认知名度名篇（首句在 _FAMOUS_BY_AUTHOR 榜内）。

    用于 3–6 字短片段（snippet）筛选：片段越短，命中冷门诗句的概率越高
    （如「云淡风轻」→ 虞集《苏武慢》、「海阔天空」→ 黄钧宰《浪淘沙》），
    所以短片段只知名篇；5 字以上的整句精确命中不再受此限制（v0.102.4）。
    """
    if not poem_id:
        return False
    paras, _ = _poem_info(index, poem_id, cache)
    first = paras[0] if paras else ""
    if not first:
        return False
    rank = VerseIndex._famous_rank(first, author or "")
    return rank != VerseIndex._FAMOUS_RANK_MISS


def _row_item(row, match: str, reason: str, score: int) -> dict:
    return {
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
        "score": score,
        "match": match,
        "reason": reason,
        "reason_kind": match,
    }


def _detected_candidates(
    index: VerseIndex, text: str, limit: int, poem_cache: dict
) -> list[dict]:
    """输入里引用了整句/半句诗（≥5 字）→ 精确识别为「识别到诗句」。

    v0.102.4：不再要求命中诗必须出自《_FAMOUS_BY_AUTHOR》名篇表。真实引用常出自
    非名篇或异文（如「人生不满百，常怀千岁忧」在库内见于苏轼、两汉乐府等），
    5 字以上的整句精确匹配已足够可靠；4 字及以下仍交由短片段 / 意象 / 推荐
    （成语与冷门诗句同形的误命中集中在 4 字，如「云淡风轻」）。
    """
    out: list[dict] = []
    seen_poems: set[str] = set()
    for hit in index.detect(text, limit=30):
        # 4 字片段歧义太大（大量成语与冷门诗句同形），交给短片段/词典/推荐。
        if len(fold_key(hit.get("text") or "")) < 5:
            continue
        pid = hit.get("poem_id") or ""
        if not pid or pid in seen_poems:
            continue
        row = index.conn.execute(
            "SELECT id, poem_id, dynasty, author, title, line_no, content, "
            "content_simple, normalized_simple, fame FROM verse WHERE id = ?",
            (hit.get("verse_id"),),
        ).fetchone()
        if row is None:
            continue
        seen_poems.add(pid)
        out.append(_row_item(row, "detect", "识别到诗句", 1000))
        if len(out) >= limit:
            break
    return out


def _snippet_candidates(
    index: VerseIndex, text: str, limit: int, poem_cache: dict
) -> list[dict]:
    """3–6 字诗句片段（如「寒江雪」）→ 在名句池里包含匹配，只取名篇。"""
    from scripts.poetry_search import like_escape

    q = fold_key(text)
    if not (3 <= len(q) <= 6):
        return []
    table = index._pick_table or "verse"
    esc = like_escape(q)
    rows = index.conn.execute(
        f"SELECT id, poem_id, dynasty, author, title, line_no, content, "
        f"content_simple, normalized_simple, fame FROM {table} "
        f"WHERE normalized_simple LIKE ? ESCAPE '\\' LIMIT 400",
        (f"%{esc}%",),
    ).fetchall()
    if not rows:
        return []
    out: list[dict] = []
    seen_poems: set[str] = set()
    for row in sorted(rows, key=VerseIndex._fame_key):
        pid = row["poem_id"]
        if pid in seen_poems:
            continue
        if not _is_famous_poem(index, pid, row["author"] or "", poem_cache):
            continue
        seen_poems.add(pid)
        out.append(_row_item(row, "snippet", "短句匹配", 980))
        if len(out) >= limit:
            break
    return out


def _recommend_candidates(
    index: VerseIndex, text: str, limit: int, poem_cache: dict
) -> list[dict]:
    """无命中时的推荐：按文本稳定摘要轮换经典名句池，不再所有人固定同一首。"""
    import hashlib

    out: list[dict] = []
    seen_poems: set[str] = set()
    digest = hashlib.sha1((text or "").strip().encode("utf-8")).hexdigest()
    start = int(digest[:8], 16) % len(RECOMMEND_SEEDS)
    for offset in range(len(RECOMMEND_SEEDS)):
        seed = RECOMMEND_SEEDS[(start + offset) % len(RECOMMEND_SEEDS)]
        row = index.famous_seed_row(seed)
        if row is None:
            continue
        pid = row["poem_id"]
        if pid in seen_poems:
            continue
        seen_poems.add(pid)
        out.append(_row_item(row, "recommend", "推荐", 500))
        if len(out) >= limit:
            break
    if out:
        return out
    # 小库 / 夹具库可能没有名篇种子：退回按热度取句，保证仍有可点的推荐。
    for top in index.top_verses(limit):
        row = index.conn.execute(
            "SELECT id, poem_id, dynasty, author, title, line_no, content, "
            "content_simple, normalized_simple, fame FROM verse WHERE id = ?",
            (top.get("verse_id"),),
        ).fetchone()
        if row is None or row["poem_id"] in seen_poems:
            continue
        seen_poems.add(row["poem_id"])
        out.append(_row_item(row, "recommend", "推荐", 500))
        if len(out) >= limit:
            break
    return out


def associate_text(db_path: str, text: str, limit: int = 6) -> dict:
    """一段输入 → 匹配/推荐的诗句。

    意图分流（v0.102.0）：
    1. 引用整句/半句诗（≥5 字）→ 精确识别，`match=detect`；
    2. 3–6 字诗句片段（如「寒江雪」）→ 名句池热门名篇匹配，`match=snippet`；
    3. 白话里的意象/处境词 → 经典锚点 + 意象泛匹配，`match=imagery`；
    4. 都不命中 → 按文本摘要轮换推荐（`match=recommend`），不再固定李白。
    推荐不是命中：前端只展示供点选，用户不点就不挂诗（无主诗提交）。
    """
    text = (text or "").strip()
    limit = max(1, min(int(limit), 12))
    index = VerseIndex(db_path)
    try:
        tags = detect_imagery(text)
        poem_cache: dict = {}
        items: list[dict] = []
        if text:
            items = _detected_candidates(index, text, limit, poem_cache)
            if not items:
                items = _snippet_candidates(index, text, limit, poem_cache)
        if not items and tags:
            items = _anchored_verses(index, tags, limit)
            if len(items) < limit and text:
                more = index.associate(text, tags, limit=limit - len(items))
                seen = {item["verse_id"] for item in items}
                for item in more:
                    if item["verse_id"] not in seen:
                        items.append(item)
                        seen.add(item["verse_id"])
                    if len(items) >= limit:
                        break
        if not items:
            items = _recommend_candidates(index, text, limit, poem_cache)

        # 规范来源字段，并按繁简同句开头去重（同句两个刻本只留一条）。
        deduped: list[dict] = []
        seen_open: set[str] = set()
        for item in items:
            match = item.get("match") or "imagery"
            if match not in {"detect", "snippet", "imagery", "recommend"}:
                match = "imagery"
            item["match"] = match
            item["reason_kind"] = match
            if not item.get("reason"):
                item["reason"] = {
                    "detect": "识别到诗句",
                    "snippet": "短句匹配",
                    "imagery": "意象",
                    "recommend": "推荐",
                }[match]
            opening = fold_key(item.get("content", ""))[:14]
            if opening and opening in seen_open:
                continue
            if opening:
                seen_open.add(opening)
            deduped.append(item)

        out = deduped[:limit]
        for item in out:
            pid = item.get("poem_id")
            if not pid:
                continue
            paras, _ = _poem_info(index, pid, poem_cache)
            item["paragraphs"] = paras
        return {"items": out, "imagery": tags}
    finally:
        index.close()
