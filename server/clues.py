"""内容线索提取：从用户接力正文里识别朝代 / 作者 / 意象 / 情感，作为「自生长」索引点。

设计原则（与前端 chip 形态一致）：
- 数据上区分 kind（dynasty / author / imagery），视觉上统一用淡朱砂 chip，不增加颜色。
- 意象维度刻意做得宽泛：自然物象、地点、节日、季节、情感都归一到意象标签，
  因为「意象本身就是一个非常宽泛的内容」。
- 宁少勿滥：作者只认白名单 + 高频作者（避免 3 万冷门名误命中），
  朝代单字需语境校验，最多返回 4 个，朝代/作者优先、意象殿后。
- 最长匹配优先 + 不重叠区间，避免「明月」被拆成「明（朝代）+ 月（意象）」。
"""

from __future__ import annotations

import json
import sqlite3
import threading

from scripts.poetry_search import AUTHOR_ALIAS_MAP, VerseIndex, clean_title, fold_key
from server.discover import IMAGERY_ANCHORS, IMAGERY_LEXICON, _anchored_verses

# ---------------- 朝代别名 → 库内 dynasty 规范值 ----------------
DYNASTY_ALIASES: dict[str, str] = {
    "唐代": "唐", "唐朝": "唐", "盛唐": "唐", "晚唐": "唐", "初唐": "唐",
    "中唐": "唐", "大唐": "唐", "唐诗": "唐", "唐人": "唐", "李唐": "唐",
    "宋代": "宋", "宋朝": "宋", "北宋": "宋", "南宋": "宋", "两宋": "宋",
    "宋词": "宋", "宋人": "宋", "赵宋": "宋",
    "元代": "元", "元朝": "元", "元曲": "元", "元人": "元",
    "明代": "明", "明朝": "明", "大明": "明", "明人": "明",
    "清代": "清", "清朝": "清", "大清": "清", "清人": "清", "晚清": "清",
    "汉代": "汉", "汉朝": "汉", "西汉": "汉", "东汉": "汉", "汉人": "汉",
    "秦代": "秦", "秦朝": "秦", "隋代": "隋", "隋朝": "隋",
    "金代": "金", "金朝": "金",
    "魏晋": "魏晋", "三国": "三国", "南北朝": "南北朝",
    "五代十国": "五代十国", "五代": "五代", "先秦": "先秦",
    "近现代": "近现代", "近代": "近代", "现代": "现代", "当代": "当代",
    "民国": "民国", "明末清初": "明末清初", "元末明初": "元末明初",
    "清末民国初": "清末民国初", "宋末元初": "宋末元初", "金末元初": "金末元初",
}
# 单字朝代：只有后接「朝/代/诗/词/风/韵/人」或前接「盛/晚/初/中/大/北/南/李/赵」才算数，
# 否则「明白」「明月」「明年」都会误报成朝代。
SINGLE_DYNASTY = set("唐宋元明清汉金隋秦")
DYN_FOLLOW = set("朝代词风韵人诗")

# ---------------- 意象 / 情感 / 地点 / 节日 / 季节 → 归一标签 ----------------
# 复用发现层的意象词典（月亮→月、故乡→思乡、边塞→边塞…），再向外扩展。
IMAGERY_TERMS: dict[str, str] = dict(IMAGERY_LEXICON)
IMAGERY_TERMS.update({
    # 自然物象
    "月亮": "月", "月光": "月", "月色": "月", "皓月": "月", "明月": "月",
    "星星": "星", "星辰": "星", "银河": "星",
    "清风": "风", "晚风": "风", "西风": "风", "风": "风",
    "白云": "云", "浮云": "云", "云": "云",
    "落雨": "雨", "细雨": "雨", "夜雨": "雨", "雨": "雨",
    "飞雪": "雪", "白雪": "雪", "雪": "雪", "霜": "霜", "露": "露",
    "落花": "花", "飞花": "花", "桃花": "花", "梅花": "梅", "菊花": "菊",
    "芳草": "草", "青草": "草", "草": "草", "柳": "柳", "杨柳": "柳", "折柳": "柳",
    "大雁": "雁", "归雁": "雁", "鸿雁": "雁", "雁": "雁",
    "江水": "水", "流水": "水", "江河": "水", "江": "水", "河": "水",
    "高山": "山", "青山": "山", "远山": "山", "山": "山",
    "夕阳": "夕阳", "落日": "夕阳", "斜阳": "夕阳", "残阳": "夕阳",
    "孤舟": "舟", "扁舟": "舟", "归舟": "舟", "舟": "舟",
    "烛": "烛", "灯火": "灯", "孤灯": "灯", "灯": "灯",
    "泪": "泪", "泪水": "泪", "眼泪": "泪", "清泪": "泪",
    "梦": "梦", "梦境": "梦", "旧梦": "梦",
    "酒杯": "酒", "举杯": "酒", "饮酒": "酒", "醉": "酒",
    # 地点（宽泛意象）
    "长安": "长安", "故园": "故乡", "家乡": "故乡", "故乡": "故乡",
    "江南": "江南", "洛阳": "洛阳", "阳关": "边塞", "玉门关": "边塞",
    "西湖": "西湖", "赤壁": "怀古", "黄沙": "边塞", "沙场": "边塞",
    # 节日 / 时序
    "中秋": "中秋", "清明": "清明", "重阳": "重阳", "元宵": "元宵",
    "七夕": "七夕", "除夕": "除夕", "春节": "春节",
    "春": "春", "夏": "夏", "秋": "秋", "冬": "冬",
    "清晨": "晨", "黄昏": "暮", "傍晚": "暮", "夜": "夜",
})

# 情感 → 归一标签（标签即展示词，检索时再映射到意象锚点）
EMOTION_TERMS: dict[str, str] = {
    "伤感": "伤感", "悲伤": "伤感", "难过": "伤感", "忧伤": "伤感",
    "惆怅": "伤感", "愁": "伤感", "心酸": "伤感", "凄": "伤感",
    "孤独": "孤独", "孤单": "孤独", "寂寞": "孤独", "孤寂": "孤独",
    "豪迈": "豪迈", "豪放": "豪迈", "壮志": "豪迈", "慷慨": "豪迈", "豪情": "豪迈",
    "喜悦": "喜悦", "开心": "喜悦", "欢喜": "喜悦", "快乐": "喜悦", "欣喜": "喜悦",
    "思念": "思念", "想念": "思念", "怀念": "思念", "牵挂": "思念",
    "悲愤": "悲愤", "愤怒": "悲愤", "不平": "悲愤", "愤懑": "悲愤",
}
# 情感标签 → 检索意象锚点（情感本身无诗句锚点，借意象取回名篇）
EMOTION_TO_TAGS: dict[str, list[str]] = {
    "伤感": ["思乡", "秋", "酒"],
    "孤独": ["月", "秋", "舟"],
    "豪迈": ["边塞", "怀古", "酒"],
    "喜悦": ["春", "酒"],
    "思念": ["相思", "思乡", "月"],
    "悲愤": ["怀古", "边塞"],
}

# 意象/情感触发词 → (kind, 归一标签)。情感先注册，避免「思念」被意象覆盖。
ALL_TERMS: dict[str, tuple[str, str]] = {}
for _word, _tag in IMAGERY_TERMS.items():
    ALL_TERMS[_word] = ("imagery", _tag)
for _word, _tag in EMOTION_TERMS.items():
    ALL_TERMS[_word] = ("imagery", _tag)  # 统一按 imagery 维度展示，形态不杂

# ---------------- 作者：白名单 + 高频，排除泛称 ----------------
KNOWN_AUTHORS = {
    "屈原", "曹操", "曹植", "陶渊明", "陶潜", "谢灵运", "嵇康", "蔡文姬",
    "刘邦", "项羽", "李陵", "苏武", "班婕妤",
    "李白", "杜甫", "白居易", "王维", "孟浩然", "王之涣", "王昌龄", "高适",
    "岑参", "李商隐", "杜牧", "韩愈", "柳宗元", "刘禹锡", "元稹", "张若虚",
    "贺知章", "崔颢", "王勃", "杨炯", "卢照邻", "骆宾王", "陈子昂", "张九龄",
    "常建", "刘长卿", "韦应物", "李贺", "贾岛", "孟郊", "温庭筠", "韦庄",
    "罗隐", "杜荀鹤", "王建", "张籍", "薛涛", "鱼玄机",
    "苏轼", "苏辙", "苏洵", "辛弃疾", "李清照", "柳永", "陆游", "黄庭坚",
    "秦观", "周邦彦", "晏殊", "晏几道", "欧阳修", "王安石", "范仲淹",
    "司马光", "梅尧臣", "曾巩", "杨万里", "范成大", "姜夔", "吴文英",
    "张炎", "蒋捷", "文天祥", "岳飞", "叶绍翁", "林逋", "寇准", "朱熹",
    "张孝祥", "陈亮", "刘过", "戴复古", "刘克庄", "李煜", "李璟",
    "马致远", "关汉卿", "白朴", "张可久", "乔吉", "萨都剌", "赵孟頫",
    "高启", "于谦", "杨慎", "汤显祖", "袁宏道", "纳兰性德", "曹雪芹",
    "蒲松龄", "郑板桥", "龚自珍", "梁启超", "王国维", "鲁迅", "毛泽东",
    "陈毅", "叶剑英", "董必武",
}
_AUTHOR_STOP = {"无名氏", "佚名", "失名", "阙名", "作者不详", "无名"}
_MIN_POEM_COUNT = 50  # 高频门槛：知名作者基本都达标，冷门两字名被挡在门外
# 正文线索只收三字及以上的别称：像「山谷」「白石」「放翁」「稼轩」这类两字号
# 在普通句子里可能是地名/物象，放进正文匹配会误报作者；作者页按完整别名查询不受此限。
_CLUE_ALIASES = {k: v for k, v in AUTHOR_ALIAS_MAP.items() if len(k) >= 3}

_CONTEXT_CACHE: dict[str, "ClueContext"] = {}
_CONTEXT_LOCK = threading.Lock()


class ClueContext:
    """一次构建、多次复用的作者/朝代词表，按库路径缓存。"""

    __slots__ = ("authors", "dynasties")

    def __init__(self, authors: frozenset[str], dynasties: frozenset[str]):
        self.authors = authors
        self.dynasties = dynasties


def build_context(db_path: str) -> ClueContext:
    key = str(db_path)
    cached = _CONTEXT_CACHE.get(key)
    if cached is not None:
        return cached
    with _CONTEXT_LOCK:
        cached = _CONTEXT_CACHE.get(key)
        if cached is not None:
            return cached
        authors: set[str] = set(KNOWN_AUTHORS) | set(_CLUE_ALIASES)
        dynasties: set[str] = set()
        conn = sqlite3.connect(key)
        try:
            for (name,) in conn.execute(
                "SELECT author FROM poem WHERE author != '' "
                "GROUP BY author HAVING COUNT(*) >= ?", (_MIN_POEM_COUNT,)
            ):
                if name and name not in _AUTHOR_STOP and len(name) >= 2:
                    authors.add(name)
            for (name,) in conn.execute("SELECT DISTINCT dynasty FROM poem"):
                if name:
                    dynasties.add(name)
        finally:
            conn.close()
        ctx = ClueContext(frozenset(authors), frozenset(dynasties))
        _CONTEXT_CACHE[key] = ctx
        return ctx


def _find_all(text: str, word: str) -> list[int]:
    if not word:
        return []
    out: list[int] = []
    start = 0
    while True:
        pos = text.find(word, start)
        if pos < 0:
            break
        out.append(pos)
        start = pos + 1
    return out


def _single_dynasty_ok(text: str, pos: int) -> bool:
    """单字朝代只在明确语境下命中：后接「朝/代/诗/词/风/韵/人」。

    「盛唐/北宋/南宋/晚清」等已被别名表作为整词覆盖，这里不再靠前导字判断，
    否则「李清照」「冷冷清清」里的「清」会被误判成朝代。
    """
    ch = text[pos]
    if ch not in SINGLE_DYNASTY:
        return False
    return text[pos + 1: pos + 2] in DYN_FOLLOW


def _match_authors(text: str, authors: frozenset[str]) -> list[tuple[int, int, str]]:
    """按最长优先在文本里找作者名，返回 (起点, 终点, 名字)。"""
    found: list[tuple[int, int, str]] = []
    n = len(text)
    for i in range(n):
        for length in (5, 4, 3, 2):
            if i + length > n:
                continue
            sub = text[i:i + length]
            if sub in authors:
                found.append((i, i + length, sub))
                break
    return found


def extract_author_mentions(text: str, ctx: ClueContext | None = None) -> list[str]:
    """只提取正文里明确提到的作者名（归一到规范名），供评论按内容归属作者。

    与 extract_clues 的作者规则同源（白名单 + 高频作者 + 字号别名归一），
    但不扫描意象词表，可在评论聚合里快速批量调用。
    """
    text = str(text or "")
    if not text.strip() or ctx is None:
        return []
    out: list[str] = []
    for _start, _end, name in _match_authors(text, ctx.authors):
        canon = AUTHOR_ALIAS_MAP.get(name, name)
        if canon not in out:
            out.append(canon)
    return out


def extract_clues(text: str, ctx: ClueContext | None = None) -> list[dict]:
    """从一段文字里提取线索，命中即收，不设数量上限。

    返回 ``[{"kind": "dynasty"|"author"|"imagery", "value": 标签, "label": 展示词}]``。
    朝代/作者按出现先后、意象按具体度排序，同值去重、重叠位置去重，有多少提取多少。
    """
    text = str(text or "")
    if not text.strip():
        return []

    hits: list[tuple[int, int, int, str]] = []  # (start, end, priority, value)

    # 朝代：别名（多字）+ 单字语境
    for word, dynasty in DYNASTY_ALIASES.items():
        if ctx is not None and dynasty not in ctx.dynasties:
            continue
        for pos in _find_all(text, word):
            if len(word) == 1 and word in SINGLE_DYNASTY and not _single_dynasty_ok(text, pos):
                continue
            hits.append((pos, pos + len(word), 0, dynasty))
    for ch in SINGLE_DYNASTY:
        if ctx is not None and ch not in ctx.dynasties:
            continue
        for pos in _find_all(text, ch):
            if _single_dynasty_ok(text, pos):
                hits.append((pos, pos + 1, 0, ch))

    # 作者：命中别称/字号后归一到规范名，保证「唐伯虎」→「唐寅」、「苏东坡」→「苏轼」，
    # 点开线索 chip 能进同一作者页看到该人全部作品、版图计数也不分裂。
    if ctx is not None:
        for start, end, name in _match_authors(text, ctx.authors):
            hits.append((start, end, 1, AUTHOR_ALIAS_MAP.get(name, name)))

    # 意象 / 情感（统一 imagery 维度）
    for word, (_kind, tag) in ALL_TERMS.items():
        for pos in _find_all(text, word):
            hits.append((pos, pos + len(word), 2, tag))

    # 类别优先（朝代/作者在前）；朝代/作者按出现先后排序，让先提到的诗人
    # 先成为线索——作者名之间无所谓谁更具体，若按词长降序，三字名「王之涣」
    # 会压掉先提到的二字名「杜甫」「王维」。意象仍按词长降序再按位置，
    # 保证「故乡/边塞/豪迈」不被「月/山/云」单字泛词挤掉。
    hits.sort(key=lambda h: (
        h[2],
        h[0] if h[2] <= 1 else -(h[1] - h[0]),
        h[0],
    ))
    occupied: list[tuple[int, int]] = []
    picked_front: list[tuple[str, str]] = []  # (kind, value)：朝代 / 作者
    picked_image: list[str] = []
    for start, end, priority, value in hits:
        if any(not (end <= os or start >= oe) for os, oe in occupied):
            continue
        occupied.append((start, end))
        if priority <= 1:
            kind = "dynasty" if priority == 0 else "author"
            if value not in [v for _, v in picked_front]:
                picked_front.append((kind, value))
        else:
            if value not in picked_image:
                picked_image.append(value)

    result = picked_front + [("imagery", value) for value in picked_image]
    return [{"kind": kind, "value": value, "label": value} for kind, value in result]


def extract_clues_from_path(text: str, db_path: str) -> list[dict]:
    """便捷入口：按库路径构建上下文后提取（API 预览用）。"""
    return extract_clues(text, build_context(db_path))


def clue_search_terms(value: str) -> list[str]:
    """意象/情感标签 → 检索用意象锚点词。"""
    if value in IMAGERY_ANCHORS:
        return [value]
    if value in EMOTION_TO_TAGS:
        return EMOTION_TO_TAGS[value]
    return [value]


def clue_overview(db_path: str, kind: str, value: str, limit: int = 24) -> dict:
    """意象/情感索引页数据：经典锚点优先，不足再补意象联想，并附全诗段落供前端合句。"""
    terms = clue_search_terms(value)
    index = VerseIndex(db_path)
    try:
        items = _anchored_verses(index, terms, limit)
        seen = {item["verse_id"] for item in items}
        if len(items) < limit:
            for more in index.associate(value, terms, limit=limit - len(items)):
                if more["verse_id"] in seen:
                    continue
                seen.add(more["verse_id"])
                items.append(more)
        # 按前端实际展示的「诗文开头」去重：同一首诗的繁体刻本版与简体整理版
        # poem_id/verse_id 不同，但 disp() 转简后渲染成同一行，属重复卡片。
        # 用 fold_key 归一开头，多取候选补足到 limit，保证精选数量不因去重缩水。
        pool = items
        extra = index.associate(value, terms, limit=limit * 3)
        deduped: list[dict] = []
        seen_open: set[str] = set()
        for item in pool + extra:
            poem = index.get_poem(item.get("poem_id")) if item.get("poem_id") else None
            paragraphs = (poem or {}).get("paragraphs") or [item.get("content", "")]
            opening = fold_key("".join(paragraphs))[:14] or fold_key(item.get("content", ""))[:14]
            if not opening or opening in seen_open:
                continue
            seen_open.add(opening)
            item["paragraphs"] = paragraphs
            item["first_line"] = item.get("content", "")
            item["first_line_simple"] = item.get("content_simple", "") or item.get("content", "")
            deduped.append(item)
            if len(deduped) >= limit:
                break
        return {"kind": kind, "value": value, "total": len(deduped), "items": deduped[:limit]}
    finally:
        index.close()


# ---------------- 我的诗路 · 成就聚合 ----------------

def _poem_paragraphs(conn: sqlite3.Connection, poem_id: str | None) -> list[str]:
    if not poem_id:
        return []
    row = conn.execute("SELECT paragraphs FROM poem WHERE id = ?", (poem_id,)).fetchone()
    if row is None:
        return []
    try:
        data = json.loads(row["paragraphs"])
        return data if isinstance(data, list) else []
    except (ValueError, TypeError):
        return []


def _starter_verses(conn: sqlite3.Connection, limit: int = 4) -> list[dict]:
    """新用户起步诗句：教材级名篇，供「先借一句诗起笔」。

    按 author + normalized_simple 锚点精确命中（走索引、毫秒级），落空则退同作者首句；只读。
    """
    from scripts.poetry_search import like_escape

    picks = [
        ("李白", "举杯邀明月"),
        ("苏轼", "明月几时有"),
        ("杜甫", "好雨知时节"),
        ("白居易", "野火烧不尽"),
    ]
    out: list[dict] = []
    seen_poems: set[str] = set()
    for author, anchor in picks[:limit]:
        esc = like_escape(anchor)
        row = conn.execute(
            "SELECT id, poem_id, dynasty, author, title, content FROM verse "
            "WHERE author = ? AND normalized_simple LIKE ? ESCAPE '\\' ORDER BY line_no, id LIMIT 1",
            (author, f"{esc}%"),
        ).fetchone()
        if not row or row["poem_id"] in seen_poems:
            candidates = conn.execute(
                "SELECT id, poem_id, dynasty, author, title, content FROM verse "
                "WHERE author = ? ORDER BY id LIMIT 12",
                (author,),
            ).fetchall()
            row = next((r for r in candidates if r["poem_id"] not in seen_poems), None)
        if not row or row["poem_id"] in seen_poems:
            continue
        seen_poems.add(row["poem_id"])
        paragraphs = _poem_paragraphs(conn, row["poem_id"])
        out.append({
            "verse_id": row["id"],
            "poem_id": row["poem_id"],
            "dynasty": row["dynasty"],
            "author": row["author"],
            "title": clean_title(row["title"]),
            "content": row["content"],
            "first_line": row["content"],
            "paragraphs": paragraphs,
        })
    return out


def my_overview(conn: sqlite3.Connection, user_id: str, db_path: str,
                recent_limit: int = 6, poems_limit: int = 12,
                imagery_limit: int = 12) -> dict:
    """一次聚合「我的诗路」首页所需数据，不改原始库、只读 user 自己的数据。

    v0.57.0 口径统一：前端只展示两个核心数——written（我写了多少句，
    分枝双节点去重后的独立评论数）与 poems（关联了多少首诗，按诗文开头
    繁简归一去重后的总数）。stats.poems 与全量 poems 严格一致，不再出现
    「显示 55 首、点进去只有 12 首」的错位。nodes/trees 保留供兼容。

    - recent：我写过的全部节点，带所属树根诗名/作者，供「点此续写」。
    - poems：我关联过的全部诗词，去重、带段落供一行化卡片。
    - imagery：从「我写的接力正文」提取的线索聚合计数（朝代/作者/意象）。
    """
    # 我写的有效节点（含我起树之外的接力），按时间倒序。
    nodes = conn.execute(
        """SELECT id, tree_id, anchor_verse_id, content, created_at, verse_links, linked_tree_id
           FROM node
           WHERE author_id = ? AND status != 'deleted'
           ORDER BY created_at DESC, id DESC""",
        (user_id,),
    ).fetchall()

    tree_count = conn.execute(
        "SELECT COUNT(*) FROM tree WHERE owner_id = ?", (user_id,)
    ).fetchone()[0]

    # 树 id → 根诗（title/author/verse_id），供 recent 显示「《诗名》· 作者」。
    tree_meta: dict[str, dict] = {}
    # 我牵涉的诗词：poem_id 去重，记录首个 verse_id/content 与最近互动时间。
    poem_map: dict[str, dict] = {}

    ctx = build_context(db_path)
    imagery_counts: dict[tuple[str, str], int] = {}

    for row in nodes:
        # 意象版图：只取我写的接力正文（不掺诗正文）。
        for clue in extract_clues(row["content"] or "", ctx):
            key = (clue["kind"], clue["value"])
            imagery_counts[key] = imagery_counts.get(key, 0) + 1

        # 树根诗元数据（缓存；我的接力可能落在别人树里）。
        tid = row["tree_id"]
        if tid and tid not in tree_meta:
            root = conn.execute(
                """SELECT v.id AS verse_id, v.title, v.author
                   FROM tree t LEFT JOIN verse v ON v.id = t.root_verse_id
                   WHERE t.id = ?""",
                (tid,),
            ).fetchone()
            tree_meta[tid] = {
                "verse_id": root["verse_id"] if root else "",
                "title": clean_title(root["title"]) if root and root["title"] else "",
                "author": root["author"] if root and root["author"] else "",
            }

        # 牵涉的诗词：anchor + verse_links 两个来源。
        candidates: list[tuple[str | None, str, str]] = []
        anchor_vid = row["anchor_verse_id"]
        if anchor_vid:
            candidates.append((anchor_vid, "", ""))
        try:
            links = json.loads(row["verse_links"] or "[]")
        except (ValueError, TypeError):
            links = []
        if isinstance(links, list):
            for link in links:
                if isinstance(link, dict) and link.get("poem_id"):
                    candidates.append((link.get("verse_id", ""), link.get("content", ""), link["poem_id"]))

        for verse_id, content, poem_id in candidates:
            if not poem_id and verse_id:
                p = conn.execute(
                    "SELECT poem_id FROM verse WHERE id = ?", (verse_id,)
                ).fetchone()
                poem_id = p["poem_id"] if p else None
            if not poem_id:
                continue
            prev = poem_map.get(poem_id)
            if prev is None:
                poem_map[poem_id] = {
                    "verse_id": verse_id or "",
                    "content": content or "",
                    "poem_id": poem_id,
                    "last_at": row["created_at"] or "",
                }
            elif (row["created_at"] or "") > prev["last_at"]:
                prev["last_at"] = row["created_at"] or ""

    # 我最近写的（打头区块）：节点正文 + 所属树根诗。
    # 展示层按正文去重：分枝写作为同一条正文在新树首节点与原树挂接节点各存一份，
    # 只在「接着自己写」里显示一次（优先保留新树主节点），不改原始库。
    def _recent_item(row):
        meta = tree_meta.get(row["tree_id"], {})
        return {
            "node_id": row["id"],
            "tree_id": row["tree_id"],
            "content": row["content"] or "",
            "created_at": row["created_at"] or "",
            "tree_title": meta.get("title", ""),
            "tree_author": meta.get("author", ""),
            "tree_verse_id": meta.get("verse_id", ""),
        }

    # 分枝同一次提交会用同一时间戳在新树写主节点、在原树写挂接节点，
    # 正文也完全相同：按「正文 + 时刻」合并这一对，优先保留主节点，
    # 使「续写」落到这条评论真正所在的树；不误伤不同时刻写的相同文字。
    best_by_key: dict[tuple, dict] = {}
    order: list[tuple] = []
    for row in nodes:
        key = (fold_key((row["content"] or "").strip()), row["created_at"] or "")
        if not key[0]:
            key = (f"__id__{row['id']}", row["created_at"] or "")
        if key not in best_by_key:
            best_by_key[key] = row
            order.append(key)
        else:
            cur = best_by_key[key]
            if cur["linked_tree_id"] and not row["linked_tree_id"]:
                best_by_key[key] = row
    all_recent = [_recent_item(best_by_key[k]) for k in order]
    recent = all_recent[:recent_limit]

    # 牵涉的诗词：按最近互动倒序，附段落供前端合句成一行。
    # 同一首诗的繁简双版本 poem_id 不同，按诗文开头 fold_key 再去重一层。
    # 全量去重后才是「关联了多少首」，展示条数再按 poems_limit 截断，
    # 保证首页数字与「我遇到的诗」完整列表口径一致。
    sorted_poems = sorted(
        poem_map.values(), key=lambda x: x["last_at"], reverse=True
    )
    all_poems = []
    seen_open: set[str] = set()
    for item in sorted_poems:
        pid = item["poem_id"]
        info = conn.execute(
            "SELECT dynasty, author, title FROM poem WHERE id = ?", (pid,)
        ).fetchone()
        paragraphs = _poem_paragraphs(conn, pid)
        opening = fold_key("".join(paragraphs))[:14]
        if not opening or opening in seen_open:
            continue
        seen_open.add(opening)
        all_poems.append({
            "verse_id": item["verse_id"],
            "poem_id": pid,
            "dynasty": info["dynasty"] if info else "",
            "author": info["author"] if info else "",
            "title": clean_title(info["title"]) if info and info["title"] else "",
            "content": item["content"] or (paragraphs[0] if paragraphs else ""),
            "first_line": item["content"] or (paragraphs[0] if paragraphs else ""),
            "paragraphs": paragraphs,
            "last_at": item["last_at"],
        })
    poems = all_poems[:poems_limit]

    # 意象版图：计数降序、稳定按标签名排序。
    imagery = [
        {"kind": kind, "value": value, "count": count}
        for (kind, value), count in sorted(
            imagery_counts.items(), key=lambda kv: (-kv[1], kv[0][1])
        )[:imagery_limit]
    ]

    result = {
        "stats": {
            "written": len(all_recent),  # 我写了多少句（分枝双节点去重后的独立评论）
            "poems": len(all_poems),     # 关联了多少首（与全量 poems 一致）
            "nodes": len(nodes),         # 兼容：有效节点数
            "trees": tree_count,         # 兼容：我起的树数
        },
        "recent": recent,
        "poems": poems,
        "imagery": imagery,
    }
    # 刚注册、还没写过的新用户：附几句名篇供「先借一句诗起笔」，避免灵感页空荡。
    if not all_recent and not all_poems:
        result["starters"] = _starter_verses(conn, 4)
    return result
