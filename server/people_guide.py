"""人物志「群像探索页」：处境对照、按活法看人物、深读与诗人漫游。

编辑数据（处境 / 活法 / 一句话人生）与实时数据（存诗数、评论数、已收录资料）分开：
- 编辑数据固定在本文件，按可靠史实与通行诗句整理，不靠模型临场生成；
- 存诗数取作者页同口径（`VerseIndex.author_poems` 首句去重后的 total），
  按「库路径 + 文件 mtime/size」落盘 `<db>.people_guide.json`，重导入自动失效；
- 评论数复用首页人物板同一套扫描与缓存（`people_board.board_people`），
  公开评论新增 / 隐藏后自动变化；
- 全库作者数取作者归一映射的规范名数量，给页尾「走进近 N 位诗人」用。

只读接口，匿名可用；不写库、不记录任何用户身份。
"""

from __future__ import annotations

import json
import os
import random
import re
import sqlite3
import threading
from pathlib import Path

from scripts.poetry_search import VerseIndex
from server import people_board
from server.materials import MATERIALS
from server.profiles_data import PROFILES

# 活法筛选项（人物卡按这些标签归类，可多选）。
GUIDE_CHIPS: list[str] = [
    "全部", "被贬", "边塞", "乱世", "隐居", "布衣", "少年成名", "亡国",
]

# 第一屏「同一处境，不同回答」：同一处境下四个人、四句诗、四种气质。
GUIDE_SCENES: list[dict] = [
    {
        "id": "demoted",
        "title": "被贬之后",
        "subtitle": "同样跌到谷底，四种回答",
        "items": [
            {"author": "苏轼", "quote": "一蓑烟雨任平生", "mood": "旷达"},
            {"author": "柳宗元", "quote": "独钓寒江雪", "mood": "孤寒"},
            {"author": "刘禹锡", "quote": "沉舟侧畔千帆过", "mood": "倔强"},
            {"author": "韩愈", "quote": "云横秦岭家何在", "mood": "沉重"},
        ],
    },
    {
        "id": "frontier",
        "title": "边塞风沙",
        "subtitle": "同一个远方，四种目光",
        "items": [
            {"author": "岑参", "quote": "忽如一夜春风来", "mood": "奇峭"},
            {"author": "高适", "quote": "莫愁前路无知己", "mood": "豪迈"},
            {"author": "王昌龄", "quote": "不破楼兰终不还", "mood": "壮烈"},
            {"author": "范仲淹", "quote": "将军白发征夫泪", "mood": "苍凉"},
        ],
    },
    {
        "id": "chaos",
        "title": "乱世之中",
        "subtitle": "时代崩塌时，人怎样自处",
        "items": [
            {"author": "杜甫", "quote": "安得广厦千万间", "mood": "沉郁"},
            {"author": "李清照", "quote": "物是人非事事休", "mood": "凄婉"},
            {"author": "李煜", "quote": "故国不堪回首月明中", "mood": "哀艳"},
            {"author": "文天祥", "quote": "留取丹心照汗青", "mood": "刚烈"},
        ],
    },
    {
        "id": "retreat",
        "title": "退隐山野",
        "subtitle": "离开之后，日子怎么过",
        "items": [
            {"author": "陶渊明", "quote": "采菊东篱下", "mood": "悠然"},
            {"author": "王维", "quote": "行到水穷处", "mood": "清静"},
            {"author": "孟浩然", "quote": "开轩面场圃", "mood": "疏淡"},
            {"author": "林逋", "quote": "疏影横斜水清浅", "mood": "孤高"},
        ],
    },
]

# 按活法看人物：前 8 位是默认首屏（与第一版设计稿一致），其余进换组池。
# life 第一项是卡片主标签，其余参与筛选；oneline 只写史实或公认评价，不编造细节。
GUIDE_PEOPLE: list[dict] = [
    {"author": "苏轼", "dynasty": "宋", "life": ["被贬"], "quote": "一蓑烟雨任平生",
     "oneline": "乌台诗案后贬黄州，把荒坡种成了东坡"},
    {"author": "辛弃疾", "dynasty": "宋", "life": ["被贬", "乱世"], "quote": "醉里挑灯看剑",
     "oneline": "年轻时率五十骑闯金营，一生想着北伐"},
    {"author": "陶渊明", "dynasty": "东晋", "life": ["隐居"], "quote": "采菊东篱下",
     "oneline": "不为五斗米折腰，归园田居"},
    {"author": "岑参", "dynasty": "唐", "life": ["边塞"], "quote": "忽如一夜春风来",
     "oneline": "两度出塞，写尽边地奇寒"},
    {"author": "李清照", "dynasty": "宋", "life": ["乱世"], "quote": "物是人非事事休",
     "oneline": "南渡后国破家亡，词风由清丽转沉痛"},
    {"author": "王勃", "dynasty": "唐", "life": ["少年成名"], "quote": "海内存知己",
     "oneline": "二十几岁写下《滕王阁序》，英年早逝"},
    {"author": "孟浩然", "dynasty": "唐", "life": ["布衣", "隐居"], "quote": "开轩面场圃",
     "oneline": "终身未仕，一生漫游山水"},
    {"author": "李煜", "dynasty": "五代", "life": ["亡国"], "quote": "故国不堪回首月明中",
     "oneline": "亡国之君，把故国之痛写进词"},
    {"author": "李白", "dynasty": "唐", "life": ["布衣", "少年成名"], "quote": "举杯邀明月",
     "oneline": "一生漫游，把月亮写成了故乡"},
    {"author": "杜甫", "dynasty": "唐", "life": ["乱世"], "quote": "安得广厦千万间",
     "oneline": "在安史之乱中流离，把苦难写成了诗史"},
    {"author": "白居易", "dynasty": "唐", "life": ["被贬"], "quote": "同是天涯沦落人",
     "oneline": "贬为江州司马，写出《琵琶行》"},
    {"author": "柳宗元", "dynasty": "唐", "life": ["被贬"], "quote": "独钓寒江雪",
     "oneline": "永贞革新失败，贬谪永州十年"},
    {"author": "刘禹锡", "dynasty": "唐", "life": ["被贬"], "quote": "沉舟侧畔千帆过",
     "oneline": "二十三年贬谪，越贬越硬气"},
    {"author": "韩愈", "dynasty": "唐", "life": ["被贬"], "quote": "云横秦岭家何在",
     "oneline": "谏迎佛骨，一封奏章贬到潮州"},
    {"author": "高适", "dynasty": "唐", "life": ["边塞"], "quote": "莫愁前路无知己",
     "oneline": "前半生潦倒，安史之乱中才得重用"},
    {"author": "王昌龄", "dynasty": "唐", "life": ["边塞", "被贬"], "quote": "不破楼兰终不还",
     "oneline": "七绝圣手，一生辗转边塞与贬所"},
    {"author": "范仲淹", "dynasty": "宋", "life": ["边塞", "被贬"], "quote": "将军白发征夫泪",
     "oneline": "庆历新政失败，贬官路上仍念天下"},
    {"author": "文天祥", "dynasty": "宋", "life": ["亡国", "乱世"], "quote": "留取丹心照汗青",
     "oneline": "宋亡后抗元被俘，从容就义"},
    {"author": "岳飞", "dynasty": "宋", "life": ["乱世"], "quote": "三十功名尘与土",
     "oneline": "一生北伐，以莫须有罪名被害"},
    {"author": "陆游", "dynasty": "宋", "life": ["乱世"], "quote": "王师北定中原日",
     "oneline": "一生念念北伐，临终仍嘱「无忘告乃翁」"},
    {"author": "王维", "dynasty": "唐", "life": ["隐居"], "quote": "行到水穷处",
     "oneline": "半官半隐，在辋川写山水"},
    {"author": "林逋", "dynasty": "宋", "life": ["隐居"], "quote": "疏影横斜水清浅",
     "oneline": "隐居西湖孤山，梅妻鹤子"},
    {"author": "谢灵运", "dynasty": "南朝", "life": ["被贬", "隐居"], "quote": "池塘生春草",
     "oneline": "山水诗鼻祖，恃才傲物"},
    {"author": "曹操", "dynasty": "东汉", "life": ["乱世"], "quote": "对酒当歌，人生几何",
     "oneline": "乱世中逐鹿天下，横槊赋诗"},
    {"author": "曹植", "dynasty": "三国", "life": ["少年成名"], "quote": "捐躯赴国难",
     "oneline": "少年才高，一生受猜忌"},
    {"author": "欧阳修", "dynasty": "宋", "life": ["被贬"], "quote": "醉翁之意不在酒",
     "oneline": "庆历新政被贬，醉翁亭上自号醉翁"},
    {"author": "王安石", "dynasty": "宋", "life": ["隐居"], "quote": "春风又绿江南岸",
     "oneline": "两度罢相，退居江宁半山园"},
    {"author": "柳永", "dynasty": "宋", "life": ["布衣"], "quote": "忍把浮名",
     "oneline": "半生落第，把市井写进词"},
    {"author": "纳兰性德", "dynasty": "清", "life": ["少年成名"], "quote": "人生若只如初见",
     "oneline": "相门公子，三十一岁早逝"},
    {"author": "孟郊", "dynasty": "唐", "life": ["布衣"], "quote": "慈母手中线",
     "oneline": "一生穷困，四十六岁才中进士"},
    {"author": "贾岛", "dynasty": "唐", "life": ["布衣"], "quote": "十年磨一剑",
     "oneline": "半僧半俗，苦吟一生"},
    {"author": "李贺", "dynasty": "唐", "life": ["少年成名"], "quote": "黑云压城城欲摧",
     "oneline": "诗鬼之才，二十七岁早逝"},
    {"author": "骆宾王", "dynasty": "唐", "life": ["少年成名"], "quote": "昔时人已没",
     "oneline": "七岁咏鹅，晚年参与讨武"},
    {"author": "陈子昂", "dynasty": "唐", "life": ["少年成名"], "quote": "前不见古人",
     "oneline": "登幽州台吊古，开盛唐气象"},
    {"author": "温庭筠", "dynasty": "唐", "life": ["布衣"], "quote": "鸡声茅店月",
     "oneline": "花间词鼻祖，才思敏捷"},
    {"author": "秦观", "dynasty": "宋", "life": ["被贬"], "quote": "两情若是久长时",
     "oneline": "苏轼门下，一生屡遭贬谪"},
    {"author": "姜夔", "dynasty": "宋", "life": ["布衣"], "quote": "淮南皓月冷千山",
     "oneline": "终身布衣，靠友人接济漫游"},
    {"author": "晏殊", "dynasty": "宋", "life": ["少年成名"], "quote": "无可奈何花落去",
     "oneline": "十四岁以神童入仕，官至宰相"},
    {"author": "屈原", "dynasty": "战国", "life": ["乱世"], "quote": "路漫漫其修远兮",
     "oneline": "忠而被谤，行吟泽畔"},
    {"author": "杜牧", "dynasty": "唐", "life": ["少年成名"], "quote": "停车坐爱枫林晚",
     "oneline": "二十出头写《阿房宫赋》"},
    {"author": "刘长卿", "dynasty": "唐", "life": ["被贬"], "quote": "柴门闻犬吠",
     "oneline": "自许「五言长城」，两度遭贬"},
]

# 深读人物：长文主卡 + 年谱 / 小说两张小卡（与第一版设计稿一致）。
GUIDE_DEEP_PROFILE: dict = {
    "author": "苏轼",
    "title": "苏轼：从眉山到儋州",
    "subtitle": "1037—1101 · 从少年登科到儋州北归",
    "excerpt": "黄州团练副使是有职无事的闲官。苏轼把每月的钱分成三十份挂在屋梁上，每天用画叉挑一份下来用。",
}
GUIDE_DEEP_MATERIALS: list[dict] = [
    {
        "kind": "chronicle",
        "label": "年谱",
        "author": "苏轼",
        "slug": "sushi",
        "title": "苏轼一生年谱长卷",
        "sub": "七卷逐年细目",
    },
    {
        "kind": "novel",
        "label": "小说",
        "author": "辛弃疾",
        "slug": "xinqiji",
        "title": "刀与词 · 稼轩自叙",
        "sub": "四卷四十章 · 19.9 万字",
    },
]


def _materials_for(author: str) -> list[str]:
    out: list[str] = []
    if any(p.get("author") == author for p in PROFILES):
        out.append("长文")
    kinds = {
        meta.get("kind")
        for meta in MATERIALS.values()
        if meta.get("profile_author") == author
    }
    if "chronicle" in kinds:
        out.append("年谱")
    if "novel" in kinds:
        out.append("小说")
    return out


_STATS_CACHE: dict[tuple, tuple[dict[str, int], int]] = {}
_STATS_LOCK = threading.Lock()


def _db_fingerprint(db_path: str) -> list[int]:
    """库指纹：文件大小 + poem 行数。

    不用 mtime：服务重启时 SQLite 会把 WAL 落回主库、刷新 mtime，若不避开，
    每次重启后第一次打开群像页都要重算 41 位作者的存诗数（约 7s）。
    导入新数据会改变 poem 行数或库大小，缓存随之失效。
    """
    try:
        size = os.stat(db_path).st_size
    except OSError:
        size = 0
    poems = 0
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            row = conn.execute("SELECT COUNT(*) FROM poem").fetchone()
            poems = int(row[0]) if row else 0
        finally:
            conn.close()
    except sqlite3.Error:
        pass
    return [size, poems]


def _stats_cache_path(db_path: str) -> Path:
    return Path(str(db_path) + ".people_guide.json")


def _read_stats_cache(db_path: str, fp: list[int], authors: list[str]) -> tuple[dict[str, int], int] | None:
    try:
        raw = json.loads(_stats_cache_path(db_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if raw.get("size") != fp[0] or raw.get("poems") != fp[1]:
        return None
    counts = raw.get("counts") or {}
    total = int(raw.get("author_total") or 0)
    if total <= 0 or any(a not in counts for a in authors):
        return None
    return {a: int(counts[a]) for a in authors}, total


def _guide_stats(db_path: str, authors: list[str]) -> tuple[dict[str, int], int]:
    """作者页同口径存诗数 + 全库作者数；内存 + `<db>.people_guide.json` 双缓存。"""
    fp = _db_fingerprint(db_path)
    key = (db_path, fp[0], fp[1])
    with _STATS_LOCK:
        cached = _STATS_CACHE.get(key)
    if cached is not None:
        return cached
    disk = _read_stats_cache(db_path, fp, authors)
    if disk is not None:
        with _STATS_LOCK:
            if len(_STATS_CACHE) >= 8:
                _STATS_CACHE.clear()
            _STATS_CACHE[key] = disk
        return disk

    index = VerseIndex(db_path)
    try:
        counts = {author: index.author_poems(author, 0, 1).get("total", 0) for author in authors}
        author_total = len({v[0] for v in index._author_map().values()})
    finally:
        index.close()
    payload = {
        "size": fp[0],
        "poems": fp[1],
        "author_total": author_total,
        "counts": counts,
    }
    try:
        _stats_cache_path(db_path).write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        pass
    result = (counts, author_total)
    with _STATS_LOCK:
        if len(_STATS_CACHE) >= 8:
            _STATS_CACHE.clear()
        _STATS_CACHE[key] = result
    return result


def _comment_counts(conn: sqlite3.Connection, db_path: str) -> dict[str, int]:
    """与首页人物板同口径的评论数；不在板内的人物评论数必为 0（有评论就会被提及入池）。"""
    board = people_board.board_people(conn, db_path)
    return {it["author"]: int(it.get("comment_count") or 0) for it in board.get("items", [])}


def guide_payload(conn: sqlite3.Connection, db_path: str) -> dict:
    authors = [p["author"] for p in GUIDE_PEOPLE]
    counts, author_total = _guide_stats(db_path, authors)
    comments = _comment_counts(conn, db_path)
    by_author = {p["author"]: p for p in GUIDE_PEOPLE}

    people: list[dict] = []
    for p in GUIDE_PEOPLE:
        name = p["author"]
        people.append({
            "author": name,
            "dynasty": p["dynasty"],
            "life": list(p["life"]),
            "quote": p["quote"],
            "oneline": p["oneline"],
            "poem_count": int(counts.get(name, 0)),
            "comment_count": int(comments.get(name, 0)),
            "materials": _materials_for(name),
        })

    scenes: list[dict] = []
    for scene in GUIDE_SCENES:
        items = []
        for it in scene["items"]:
            peer = by_author.get(it["author"], {})
            items.append({
                "author": it["author"],
                "dynasty": peer.get("dynasty", ""),
                "quote": it["quote"],
                "mood": it["mood"],
            })
        scenes.append({
            "id": scene["id"],
            "title": scene["title"],
            "subtitle": scene["subtitle"],
            "items": items,
        })

    return {
        "scenes": scenes,
        "chips": list(GUIDE_CHIPS),
        "people": people,
        "deep": {
            "profile": dict(GUIDE_DEEP_PROFILE),
            "materials": [dict(m) for m in GUIDE_DEEP_MATERIALS],
        },
        "author_total": int(author_total),
    }


_NAME_RE = re.compile(r"^[\u4e00-\u9fff·]{2,6}$")


def random_author(db_path: str) -> dict:
    """随机遇见一位不在策展名单里的诗人（只取有作品的规范名）。"""
    index = VerseIndex(db_path)
    try:
        amap = index._author_map()
        names: set[str] = set()
        # idx_poem_author 覆盖索引去重，5GB 库约 0.1s；避免用到含别名幽灵的 author_map 键
        for (raw,) in index.conn.execute("SELECT DISTINCT author FROM poem"):
            entry = amap.get(raw)
            canon = entry[0] if entry else raw
            if canon:
                names.add(str(canon))
        curated = {p["author"] for p in GUIDE_PEOPLE}
        pool = sorted(n for n in names if n not in curated and _NAME_RE.match(n))
        if not pool:
            pool = sorted(n for n in names if _NAME_RE.match(n))
        if not pool:
            return {"author": "", "dynasty": ""}
        name = random.choice(pool)
        dynasty = ""
        for sql, arg in (
            ("SELECT dynasty FROM poem WHERE author_simple = ? GROUP BY dynasty "
             "ORDER BY COUNT(*) DESC LIMIT 1", name),
            ("SELECT dynasty FROM poem WHERE author = ? GROUP BY dynasty "
             "ORDER BY COUNT(*) DESC LIMIT 1", name),
        ):
            row = index.conn.execute(sql, (arg,)).fetchone()
            if row and row[0]:
                dynasty = str(row[0])
                break
        return {"author": name, "dynasty": dynasty}
    finally:
        index.close()
