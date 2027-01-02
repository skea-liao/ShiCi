#!/usr/bin/env python3
"""诗句检索：精确 / 前缀 / 包含 / 近似（异文）四级匹配。

用法:
    python3 scripts/poetry_search.py "床前明月光" --limit 5
    python3 scripts/poetry_search.py "举头望明月" --json
    python3 scripts/poetry_search.py "相思" --no-fuzzy

设计要点:
- 数据源是繁体，导入时已生成简体检索字段 normalized_simple。
- 常见名句常有异文（床前明月光 vs 床前看月光），精确匹配会落空，
  因此再用「逐字通配」生成近似候选：把查询的每一位换成 '_'，匹配一字之差。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import threading
import unicodedata
from pathlib import Path

try:
    from opencc import OpenCC
except ImportError:
    OpenCC = None

try:
    from server import dynasty_poets as _dynasty_poets
except Exception:  # 脚本被单独执行（sys.path 只有 scripts/）时按文件路径加载
    import importlib.util as _ilu
    _dp_spec = _ilu.spec_from_file_location(
        "dynasty_poets", Path(__file__).resolve().parent.parent / "server" / "dynasty_poets.py"
    )
    _dynasty_poets = _ilu.module_from_spec(_dp_spec)
    _dp_spec.loader.exec_module(_dynasty_poets)

try:
    from server import text_variants as _variants
except Exception:
    import importlib.util as _ilu
    _tv_spec = _ilu.spec_from_file_location(
        "text_variants", Path(__file__).resolve().parent.parent / "server" / "text_variants.py"
    )
    _variants = _ilu.module_from_spec(_tv_spec)
    _tv_spec.loader.exec_module(_variants)

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "poetry.db"

PUNCT = re.compile(r"[\s\u3000]")
KEEP = re.compile(r"[^\w\u4e00-\u9fff]", re.UNICODE)

# 名句异文别名：通行写法 → 数据源刻本写法。
# 只按「整句完全相等」替换，不做词内替换，避免误伤「明月」等常见词。
# 数据源（chinese-poetry 宋本）用「举头望山月」，通行本作「举头望明月」。
VERSE_ALIASES = {
    "举头望明月": "举头望山月",
    "床前看月光": "床前明月光",
    # 通行文本与库内刻本的整句异文（整句规范化后精确对应，不做模糊猜测）
    "画堂新构近孤山": "画堂新创近孤山",
    "画堂新构近孤山曲栏干为谁安": "画堂新创近孤山曲阑干为谁安",
    "欲棹小舟寻旧处人不见水连天": "欲棹小舟寻旧事无处问水连天",
    "料得年年肠断处明月夜短松冈": "料得年年断肠处明月夜短松冈",
    "一千顷都开镜倒碧峰": "一千顷都镜净倒碧峰",
    "共粉泪两簌簌": "共粉泪两蔌蔌",
    "樽前不用翠眉颦": "尊前不用翠眉颦",
    "君看道旁石": "君看道傍石",
    "尽是补天余": "尽是补天馀",
    "君看道旁石尽是补天余": "君看道傍石尽是补天馀",
}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = PUNCT.sub("", text)
    return KEEP.sub("", text)


# 繁简归一指纹：同一首诗在库里常同时存繁体刻本版与简体整理版（poem_id 不同），
# 前端 disp() 会统一转简，若按 normalize() 去重则两版被视为两首，展示时重复。
# 去重键一律先 t2s 转简再归一。OpenCC 实例复用，避免逐次构造。
_T2S_CONVERTER = None


def fold_key(text: str) -> str:
    """去重用指纹：繁转简 + NFKC + 去标点空白。供所有索引去重路径共用。"""
    global _T2S_CONVERTER
    s = unicodedata.normalize("NFKC", text or "")
    if OpenCC:
        if _T2S_CONVERTER is None:
            _T2S_CONVERTER = OpenCC("t2s")
        s = _T2S_CONVERTER.convert(s)
    return KEEP.sub("", PUNCT.sub("", s))


# 作者字号/本名/常用别称：同一人的不同写法合并到同一规范名（组首为库内主署名）。
# 数据源既有以字行（陶潜）也有以号行（陶渊明），繁简双版本又各存一套；
# 用户在接力里又常写「唐伯虎」「苏东坡」这类通行别称。
# 作者页查询与正文线索提取共用这张表，保证点开 `#唐寅` 能看到唐寅的全部作品。
# 只收无歧义的常用别称，且已核对不与库内其他独立作者署名冲突。
AUTHOR_ALIAS_GROUPS: list[tuple[str, ...]] = [
    ("陶渊明", "陶潜", "靖节先生", "五柳先生"),
    ("唐寅", "唐伯虎", "唐解元", "六如居士", "桃花庵主"),
    ("苏轼", "苏东坡", "苏子瞻", "东坡居士"),
    ("李白", "李太白", "青莲居士", "谪仙人"),
    ("杜甫", "杜子美", "少陵野老", "杜工部", "诗圣"),
    ("白居易", "白乐天", "香山居士", "醉吟先生"),
    ("王维", "王摩诘", "摩诘居士", "诗佛"),
    ("李商隐", "玉溪生", "樊南生"),
    ("杜牧", "杜牧之", "樊川居士"),
    ("欧阳修", "欧阳永叔", "六一居士", "醉翁"),
    ("辛弃疾", "辛幼安", "稼轩", "稼轩居士"),
    ("李清照", "李易安", "易安居士"),
    ("王安石", "王介甫", "半山居士"),
    ("陆游", "陆务观", "陆放翁", "放翁"),
    ("黄庭坚", "黄鲁直", "山谷道人", "山谷"),
    ("秦观", "秦少游", "淮海居士"),
    ("柳永", "柳耆卿", "柳三变"),
    ("周邦彦", "周美成", "清真居士"),
    ("晏殊", "晏同叔"),
    ("晏几道", "晏小山"),
    ("范仲淹", "范希文"),
    ("司马光", "司马君实"),
    ("杨万里", "杨廷秀", "诚斋", "诚斋先生"),
    ("范成大", "范致能", "石湖居士"),
    ("姜夔", "姜尧章", "白石道人", "白石"),
    ("吴文英", "吴君特", "梦窗"),
    ("文天祥", "文宋瑞"),
    ("岳飞", "岳鹏举"),
    ("林逋", "林和靖", "和靖先生"),
    ("朱熹", "朱晦庵", "晦翁"),
    ("李煜", "李后主", "南唐后主"),
    ("曹雪芹", "曹霑"),
    ("蒲松龄", "蒲留仙", "聊斋先生"),
    ("郑燮", "郑板桥"),
    ("纳兰性德", "纳兰容若", "容若"),
    ("龚自珍", "龚定庵"),
    ("梁启超", "梁任公", "饮冰室主人"),
    ("王国维", "王静安"),
    ("鲁迅", "周树人"),
    ("屈原", "屈平"),
    ("曹操", "曹孟德"),
    ("曹植", "曹子建"),
    ("嵇康", "嵇叔夜"),
    ("阮籍", "阮嗣宗"),
    ("谢灵运", "谢康乐"),
    ("孟浩然", "孟襄阳"),
    ("王昌龄", "王少伯"),
    ("王之涣", "王季凌"),
    ("高适", "高达夫"),
    ("岑参", "岑嘉州"),
    ("贺知章", "贺监", "四明狂客"),
    ("张九龄", "张曲江"),
    ("陈子昂", "陈伯玉"),
    ("刘长卿", "刘随州"),
    ("韦应物", "韦苏州"),
    ("李贺", "李长吉"),
    ("贾岛", "贾浪仙"),
    ("孟郊", "孟东野"),
    ("温庭筠", "温飞卿"),
    ("韦庄", "韦端己"),
    ("刘禹锡", "刘梦得"),
    ("韩愈", "韩退之", "韩昌黎"),
    ("柳宗元", "柳河东", "柳柳州"),
    ("元稹", "元微之"),
    ("马致远", "马东篱"),
    ("关汉卿", "关已斋"),
    ("于谦", "于廷益"),
    ("杨慎", "杨升庵"),
    ("汤显祖", "汤临川"),
    ("赵孟頫", "赵子昂", "松雪道人"),
    ("颜真卿", "颜鲁公"),
    ("米芾", "米元章"),
]


def _conv(text: str) -> str:
    """繁转简（复用全局 OpenCC 实例），供作者名归一一处调用。"""
    global _T2S_CONVERTER
    if not OpenCC:
        return text
    if _T2S_CONVERTER is None:
        _T2S_CONVERTER = OpenCC("t2s")
    return _T2S_CONVERTER.convert(text)


# 别名/规范名 → 规范显示名（简繁双写都登记），供正文线索提取归一。
_S2T_CONVERTER = None


def _conv_t(text: str) -> str:
    """简转繁（复用全局 OpenCC 实例），把简体别名也登记为繁体写法。"""
    global _S2T_CONVERTER
    if not OpenCC:
        return text
    if _S2T_CONVERTER is None:
        _S2T_CONVERTER = OpenCC("s2t")
    return _S2T_CONVERTER.convert(text)


AUTHOR_ALIAS_MAP: dict[str, str] = {}
for _group in AUTHOR_ALIAS_GROUPS:
    _canon = _group[0]
    for _member in _group:
        for _form in (_member, _conv_t(_member)):
            AUTHOR_ALIAS_MAP[_form] = _canon


# 数据源（chinese-poetry 校勘本）常把「词牌/正题」与「词前小序 / 版本校记」
# 直接拼进 title 字段，例如：
#   桂枝香 寄扬州马观复。时新旧侯交恶，甚思去年中秋泛月，感恨难言
#   別蘇徯（赴湖南幕） / 詠螢（斯五五五）
# 展示前须剥去这些杂质，只留正题。只在读取/展示层清洗，不改原始库。
_TITLE_NOTE_BRACKETS = (
    re.compile(r"（[^（）]*）"),
    re.compile(r"\([^()]*\)"),
    re.compile(r"〖[^〗]*〗"),
    re.compile(r"\[[^\[\]]*\]"),
)


def _strip_title_notes(s: str) -> str:
    """剥去 title 里的括号校记（兼容嵌套），不碰正文。"""
    for _ in range(6):
        prev = s
        for pat in _TITLE_NOTE_BRACKETS:
            s = pat.sub("", s)
        if s == prev:
            break
    return s.strip().strip(" 　")


def split_title(title: str | None) -> tuple[str, str]:
    """把数据源的 title 拆成（正题，词前小序）。

    数据源把「词牌/正题」与「词前小序」拼进一个字段，常见形态：
      定风波 三月七日沙湖道中遇雨。雨具先去……（空格后整段是小序）
      桂枝香 寄扬州马观复。时新旧侯交恶……（空格后是题目，句号后是小序）
    判别：空格后第一段（到首个句号）净字数 ≥ 7 视为小序整体，
    否则视为题目并入正题、句号之后才是小序。
    """
    raw = str(title or "")
    if not raw:
        return "", ""
    s = _strip_title_notes(raw)
    if not s:
        return raw.strip(), ""

    parts = re.split(r"[ 　]+", s, maxsplit=1)
    if len(parts) == 1:
        # 无空格：首个句号前是正题，之后是小序（如「贈雷殿直。」无小序）
        if "。" in s:
            head, tail = s.split("。", 1)
            return head.strip() or raw.strip(), tail.strip()
        return s, ""
    head, rest = parts[0], parts[1]
    first_seg = rest.split("。", 1)[0]
    net = len(re.sub(r"[\s，,、；;：:]", "", first_seg))
    if net >= 7:
        # 空格后整段是小序
        return head.strip(), rest.strip()
    # 空格后是短题目，并入正题；句号后才是小序
    full_head = (head + " " + first_seg).strip()
    if "。" in rest:
        return full_head, rest.split("。", 1)[1].strip()
    return full_head, ""


def clean_title(title: str | None) -> str:
    """返回干净正题（小序与校记均已剥除）。"""
    head, _ = split_title(title)
    return head


def like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ---- 词前小序索引 ----
# 数据源常把同一首词的「带小序版」与「无小序版」存成两条 poem 记录
# （如苏轼《定风波》有 title 带完整小序的版本，也有只有「定风波」的版本）。
# 因此在读取层按「作者 + 首句指纹」建索引，给任何版本补齐小序，不改原始库。
_PROLOGUE_CACHE: dict[str, dict[tuple[str, str], str]] = {}
_PROLOGUE_LOCK = threading.Lock()


def _line_fingerprint(paragraphs) -> str:
    """取正文首句的规范化指纹，用作跨重复版本的对齐键。

    接受 JSON 段落数组、list，或单句字符串（搜索结果只有 content 时用）。
    """
    if isinstance(paragraphs, str):
        try:
            arr = json.loads(paragraphs)
            if not isinstance(arr, list):
                arr = [paragraphs]
        except (ValueError, TypeError):
            arr = [paragraphs]  # 普通单句文本
    elif isinstance(paragraphs, list):
        arr = paragraphs
    else:
        arr = []
    first = ""
    for seg in (arr or []):
        seg = str(seg or "").strip()
        if seg:
            first = seg
            break
    return normalize(first)[:14]


def build_prologue_index(db_path: str | Path) -> dict[tuple[str, str], str]:
    """扫描带小序的 poem，返回 {(author, 首句指纹): 小序}。按库路径缓存。"""
    key = str(db_path)
    cached = _PROLOGUE_CACHE.get(key)
    if cached is not None:
        return cached
    with _PROLOGUE_LOCK:
        cached = _PROLOGUE_CACHE.get(key)
        if cached is not None:
            return cached
        index: dict[tuple[str, str], str] = {}
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT author, title, paragraphs FROM poem "
                "WHERE title LIKE '% %' AND title LIKE '%。%'"
            ).fetchall()
            for row in rows:
                _, prologue = split_title(row["title"])
                if not prologue:
                    continue
                fp = _line_fingerprint(row["paragraphs"])
                if not fp:
                    continue
                idx_key = (row["author"] or "", fp)
                # 同一指纹取更完整的小序
                prev = index.get(idx_key)
                if prev is None or len(prologue) > len(prev):
                    index[idx_key] = prologue
        finally:
            conn.close()
        _PROLOGUE_CACHE[key] = index
        return index


def prologue_for(db_path: str | Path, author: str, paragraphs) -> str:
    """按作者 + 首句指纹查小序；查不到返回空串。"""
    index = build_prologue_index(db_path)
    fp = _line_fingerprint(paragraphs)
    return index.get((author or "", fp), "") if fp else ""


class VerseIndex:
    def __init__(self, db_path: str | Path = DEFAULT_DB):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        # 库扩容到近千万句后，默认的 LIKE 大小写不敏感会让前缀查询无法命中
        # idx_verse_normalized_simple 索引，退化为全表扫描（1s+）。
        # 检索字段只有汉字/数字，无大小写语义，开启后前缀走索引（<1ms）。
        self.conn.execute("PRAGMA case_sensitive_like = ON")
        # v0.74.0 读性能：每个请求独立连接，默认页缓存只有 2MB，5GB 库上
        # 反复随机读会大量换页；给 64MB 页缓存 + 256MB mmap 降低随机 IO。
        try:
            self.conn.execute("PRAGMA cache_size = -65536")
            self.conn.execute("PRAGMA mmap_size = 268435456")
        except sqlite3.Error:
            pass
        # 全局复用 OpenCC 实例，避免每个请求都重新加载词典（约 9ms/次）。
        global _T2S_CONVERTER
        if OpenCC:
            if _T2S_CONVERTER is None:
                _T2S_CONVERTER = OpenCC("t2s")
            self.t2s = _T2S_CONVERTER
        else:
            self.t2s = None
        # 整诗全文 FTS5 索引（跨句/标点不敏感/多字段检索）。缺失时优雅降级。
        # 兼容两种运行方式：作为包导入（server/pytest）与脚本直接运行（CLI）。
        try:
            try:
                from scripts.poem_fts import FTS_TABLE, fts_exists
            except ModuleNotFoundError:
                from poem_fts import FTS_TABLE, fts_exists
            self._fts_table = FTS_TABLE if fts_exists(self.conn) else None
        except Exception:
            self._fts_table = None
        # 推荐句池（scripts/build_search_aux.py 构建）：suggest/top_verses 走小表，
        # 不再扫 992 万行 verse。缺失时退回 verse 表（小库/夹具仍可用）。
        self._pick_table = "verse_pick" if self._table_exists("verse_pick") else None

    def _table_exists(self, name: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
        return row is not None

    def _db_key(self) -> tuple:
        """按「库路径 + 主库文件 mtime/size」做内存缓存键，重新导入后自动失效。"""
        try:
            st = os.stat(self.db_path)
            return (self.db_path, st.st_mtime_ns, st.st_size)
        except OSError:
            return (self.db_path, 0, 0)

    # 作者名归一映射：{任意写法(简/繁/字号) -> (规范显示名, [库内所有等价写法])}
    # 按「库路径+文件 mtime/size」缓存：进程内只建一次（DISTINCT author 约数万行），
    # 库被重建/重新导入后键自动变化，映射不会停在旧快照上。
    _AUTHOR_MAP_CACHE: dict[tuple, dict] = {}

    def _author_map(self) -> dict:
        key = self._db_key()
        cached = VerseIndex._AUTHOR_MAP_CACHE.get(key)
        if cached is not None:
            return cached
        # 磁盘缓存（与 db 同名的 .authors.json，按 db size+mtime 校验）：
        # 冷启动首次读 60ms，替代现场建映射（31k 作者逐条繁转简约 240ms）。
        disk = self._read_author_map_cache(key)
        if disk is not None:
            VerseIndex._AUTHOR_MAP_CACHE[key] = disk
            return disk

        def simple_of(s: str) -> str:
            return self.t2s.convert(s) if self.t2s else (s or "")

        # 从 poem 表（93 万行，有 idx_poem_author 覆盖索引）取作者集合，
        # 不再扫 992 万行 verse 的 DISTINCT author（0.68s → 0.05s）。
        rows = self.conn.execute("SELECT DISTINCT author FROM poem").fetchall()
        authors = sorted({(r[0] or "").strip() for r in rows if (r[0] or "").strip()})
        # 别名组里每个成员的简体写法归一到同一个规范名（取组首）
        canonical_of: dict[str, str] = {}
        for group in AUTHOR_ALIAS_GROUPS:
            canon = group[0]
            for member in group:
                canonical_of[simple_of(member)] = canon
        # 按「简体名」聚合库内所有写法
        by_simple: dict[str, list[str]] = {}
        for a in authors:
            by_simple.setdefault(simple_of(a), []).append(a)
        mapping: dict[str, tuple[str, list[str]]] = {}
        for s, variants in by_simple.items():
            # 规范名默认用简体写法（点繁体也显示简体）；别名组强制用组首
            canon = canonical_of.get(s, s)
            entry = (canon, variants)
            for v in variants:
                mapping[v] = entry
                mapping[simple_of(v)] = entry
        # 别名组里没有出现在库里的写法也登记，保证点「唐伯虎」能展开到「唐寅」；
        # 同时补上每个成员的繁简两写，使繁体刻本署名的作品也能一并命中。
        for group in AUTHOR_ALIAS_GROUPS:
            canon = group[0]
            all_variants = []
            for member in group:
                all_variants.extend(by_simple.get(simple_of(member), []))
                for form in (member, simple_of(member), _conv_t(member), _conv_t(simple_of(member))):
                    all_variants.append(form)
            entry = (canon, sorted(set(all_variants)))
            for member in group:
                for form in (member, simple_of(member), _conv_t(member), _conv_t(simple_of(member))):
                    mapping[form] = entry
        if len(VerseIndex._AUTHOR_MAP_CACHE) > 8:
            VerseIndex._AUTHOR_MAP_CACHE.clear()  # 多库/重建场景下不无限堆积
        VerseIndex._AUTHOR_MAP_CACHE[key] = mapping
        self._write_author_map_cache(key, mapping)
        return mapping

    def _author_map_cache_path(self) -> Path:
        return Path(self.db_path + ".authors.json")

    def _read_author_map_cache(self, key: tuple) -> dict | None:
        try:
            raw = json.loads(self._author_map_cache_path().read_text(encoding="utf-8"))
            if raw.get("size") != key[2] or raw.get("mtime") != key[1]:
                return None
            data = raw.get("map") or {}
            if not isinstance(data, dict) or not data:
                return None
            out: dict[str, tuple[str, list[str]]] = {}
            for k, v in data.items():
                if isinstance(v, list) and len(v) == 2:
                    out[k] = (v[0], v[1] if isinstance(v[1], list) else [])
            return out or None
        except (OSError, ValueError, TypeError, AttributeError):
            return None

    def _write_author_map_cache(self, key: tuple, mapping: dict) -> None:
        try:
            self._author_map_cache_path().write_text(
                json.dumps(
                    {"mtime": key[1], "size": key[2], "map": mapping},
                    ensure_ascii=False, separators=(",", ":"),
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

    def author_variants(self, name: str) -> tuple[str, list[str]]:
        """返回 (规范显示名, 库内等价写法列表)；无记录时原样返回。"""
        name = (name or "").strip()
        if not name:
            return "", []
        entry = self._author_map().get(name) or self._author_map().get(
            self.t2s.convert(name) if self.t2s else name
        )
        if entry:
            return entry
        simple = self.t2s.convert(name) if self.t2s else name
        return simple, [name, simple] if simple != name else [name]

    def exact_author(self, query: str) -> str | None:
        """查询词是否恰好是某位作者的规范名；是则返回规范名，否则 None。

        用于检索页识别「直接搜一个人」：前端据此切到与人物志诗作页完全一致的
        作者页（全部诗作 + 名篇优先 + 关于其诗词的评论），不再走泛化诗句结果流。
        """
        q = self._prepare(query)
        if not q:
            return None
        row = self.conn.execute(
            "SELECT 1 FROM poem WHERE author_simple = ? LIMIT 1", (q,)
        ).fetchone()
        if row is None:
            return None
        canonical, _ = self.author_variants(q)
        return canonical or q

    def close(self) -> None:
        self.conn.close()

    # ---------- 查询准备 ----------

    def _prepare(self, query: str) -> str:
        if self.t2s:
            q = normalize(self.t2s.convert(query))
        else:
            q = normalize(query)
        # 整句命中别名时改写为库内刻本写法，让通行名句也能精确命中
        return VERSE_ALIASES.get(q, q)

    def _rows(self, condition: str, params: tuple, limit: int,
              table: str = "verse") -> list[sqlite3.Row]:
        sql = f"""
            SELECT id, poem_id, dynasty, kind, author, title, line_no,
                   content, content_simple, normalized_simple, fame
            FROM {table}
            WHERE {condition}
            LIMIT ?
        """
        return self.conn.execute(sql, (*params, limit)).fetchall()

    def _variant_patterns(self, query: str) -> list[str]:
        if not (3 <= len(query) <= 12):
            return []
        chars = ["\\_" if ch == "_" else ch for ch in query]
        return [
            "".join(chars[:i]) + "_" + "".join(chars[i + 1:])
            for i in range(len(chars))
        ]

    # ---------- 整诗全文 / 多字段检索（FTS5 trigram） ----------

    def _fts_rows(self, q: str, limit: int) -> list[tuple[str, str, int]]:
        """在整诗 FTS5 索引中查 q，返回 [(poem_id, match_type, rank), ...]。

        分别检索标题/作者/正文三个字段，命中优先级：标题 > 作者 > 全诗正文。
        trigram 支持任意子串，且索引已去标点，标点/跨句不敏感。

        性能（v0.36.0）：从 `column LIKE '%q%'` 改为 MATCH 走 trigram 索引。
        v0.74.0：trigram 仅索引 ≥3 字符，原短查询回退 `dynasty LIKE '%q%'`
        会在 93 万行 FTS 虚表上全表扫描（0.25s/次）；现在 <3 字直接返回空——
        短查询的诗名/作者由 poem 表索引负责，朝代由 _dynasty_names 小集合 +
        idx_poem_dynasty 负责，不再碰 FTS 虚表。
        """
        if not self._fts_table or len(q) < 3:
            return []
        # 短语查询：双引号内的特殊字符需成对转义；trigram 按子串匹配。
        phrase = '"' + q.replace('"', '""') + '"'
        found: dict[str, tuple[str, int]] = {}
        fields = [
            ("title", "title", 3),
            ("author", "author", 2),
            ("content", "fulltext", 0),
        ]
        for column, match_type, rank in fields:
            try:
                rows = self.conn.execute(
                    f"SELECT poem_id FROM {self._fts_table} "
                    f"WHERE {self._fts_table} MATCH ? LIMIT ?",
                    (f"{column}:{phrase}", limit * 4),
                ).fetchall()
            except sqlite3.OperationalError:
                # 极端查询串（如全标点）FTS 语法报错则跳过该字段
                continue
            for row in rows:
                pid = row[0]
                old = found.get(pid)
                if old is None or rank > old[1]:
                    found[pid] = (match_type, rank)
        # 先按字段优先级，再控制总量
        ordered = sorted(found.items(), key=lambda kv: -kv[1][1])
        return [(pid, info[0], info[1]) for pid, info in ordered[:limit]]

    # ---------- 朝代 / 诗名作者索引（小集合缓存 + 索引查询） ----------

    _DYNASTY_CACHE: dict[tuple, list[str]] = {}
    _FAMOUS_CONTAINS_CACHE: dict[tuple, list] = {}
    _SEED_POEM_CACHE: dict[tuple, list[tuple[str, int, str]]] = {}
    _FAMOUS_TITLE_CACHE: dict[tuple, list[tuple[str, str, str]]] = {}
    _ANCHOR_ROW_CACHE: dict[tuple, sqlite3.Row | None] = {}

    def famous_seed_row(self, anchor: str) -> sqlite3.Row | None:
        """锚点属于名篇首句种子时（如「对酒当歌」→ 曹操《短歌行》），按作者校验取回原句。

        只靠 `LIKE 'anchor%' LIMIT 6` 会被同句的冷门仿作/集句占满（张克家
        《新雁过妆楼》），最出名的原篇反而进不了候选；命中种子时优先取种子
        作者的原句，未命中返回 None 由调用方按规例回退。
        """
        key = (self._db_key(), anchor)
        if key in VerseIndex._ANCHOR_ROW_CACHE:
            return VerseIndex._ANCHOR_ROW_CACHE[key]
        found: sqlite3.Row | None = None
        candidates = sorted(
            (rank, seed)
            for seed, (_canon, rank) in VerseIndex._FAMOUS_SEED_RANK.items()
            if seed.startswith(anchor) or anchor.startswith(seed)
        )
        for rank, seed in candidates:
            rows = self.conn.execute(
                "SELECT id, poem_id, dynasty, kind, author, title, line_no, "
                "content, content_simple, normalized_simple, fame FROM verse "
                "WHERE normalized_simple LIKE ? ESCAPE '\\' LIMIT 300",
                (f"{like_escape(seed)}%",),
            ).fetchall()
            matched = [
                row for row in rows
                if self._famous_rank(row["normalized_simple"] or "", row["author"] or "") == rank
            ]
            if matched:
                # 同一原篇常有「半句拆行」与「整联」两种刻本（如《出塞二首 其一》
                # 简体刻本只存「秦时明月汉时关，」，繁体刻本为整联）：优先完整句，
                # 其次标题更短更干净（避开「橫吹曲辭 …」这类乐府分类前缀）。
                matched.sort(key=lambda r: (
                    -len(fold_key(r["normalized_simple"] or "")),
                    len(clean_title(r["title"] or "")),
                ))
                found = matched[0]
                # 有些刻本把一联拆成两行（《短歌行》「对酒当歌，」+「人生几何！」）：
                # 命中半句时补上同诗下一句，卡片展示整联。
                content = found["content"] or ""
                if content.endswith(("，", ",", "、", "；", ";")):
                    nxt = self.conn.execute(
                        "SELECT content, content_simple, normalized_simple FROM verse "
                        "WHERE poem_id = ? AND line_no = ?",
                        (found["poem_id"], found["line_no"] + 1),
                    ).fetchone()
                    if nxt is not None:
                        data = dict(found)
                        data["content"] = content + (nxt["content"] or "")
                        data["content_simple"] = (
                            (found["content_simple"] or content)
                            + (nxt["content_simple"] or nxt["content"] or "")
                        )
                        data["normalized_simple"] = (
                            (found["normalized_simple"] or "")
                            + (nxt["normalized_simple"] or "")
                        )
                        found = data
                break
        if len(VerseIndex._ANCHOR_ROW_CACHE) >= 128:
            VerseIndex._ANCHOR_ROW_CACHE.clear()
        VerseIndex._ANCHOR_ROW_CACHE[key] = found
        return found

    def _seed_poem_rows(self) -> list[tuple[str, int, str]]:
        """名篇种子 → (种子首句, 知名度顺位, poem_id)，按库指纹缓存。

        单字查询无法走 trigram FTS，需要借名篇种子定位整诗；种子仅数百条，
        解析一次后跨查询复用，避免每个短查询都重复 400+ 次前缀探测。
        """
        key = self._db_key()
        cached = VerseIndex._SEED_POEM_CACHE.get(key)
        if cached is not None:
            return cached
        seeds: list[tuple[str, int, str]] = []
        for seed, (_canon, rank) in VerseIndex._FAMOUS_SEED_RANK.items():
            rows = self.conn.execute(
                "SELECT poem_id, normalized_simple, author FROM verse "
                "WHERE normalized_simple LIKE ? ESCAPE '\\' LIMIT 300",
                (f"{like_escape(seed)}%",),
            ).fetchall()
            # 同名句子常被后人仿作/集句（「对酒当歌」有 80+ 条仿作、「明月几时有」
            # 也有王季思的和词），前几条采样很容易漏掉原篇，故放大采样到 300 条；
            # 只认作者与种子作者一致、且能通过 _famous_rank 复核的那条。
            for row in rows:
                if VerseIndex._famous_rank(
                    row["normalized_simple"] or "", row["author"] or ""
                ) == rank:
                    seeds.append((seed, rank, row["poem_id"]))
                    break
        if len(VerseIndex._SEED_POEM_CACHE) >= 16:
            VerseIndex._SEED_POEM_CACHE.clear()
        VerseIndex._SEED_POEM_CACHE[key] = seeds
        return seeds

    def _famous_title_index(self) -> list[tuple[str, str, str]]:
        """名篇种子对应的 (标题, 首句种子, poem_id)，按库指纹缓存。

        词牌 / 同题检索（如「如梦令」有 400 余首）时，诗名索引只取前
        limit*3 条，名篇常被冷门同题诗挤到召回窗口之外。借名篇种子反查
        标题，就能把公认名篇补进候选，再按知名度顺位参与排序。
        """
        key = self._db_key()
        cached = VerseIndex._FAMOUS_TITLE_CACHE.get(key)
        if cached is not None:
            return cached
        pids = sorted({pid for _, _, pid in self._seed_poem_rows()})
        titles: dict[str, str] = {}
        for i in range(0, len(pids), 400):
            chunk = pids[i:i + 400]
            ph = ",".join("?" for _ in chunk)
            for r in self.conn.execute(
                f"SELECT id, title_simple FROM poem WHERE id IN ({ph})", chunk
            ):
                titles[r["id"]] = clean_title(r["title_simple"] or "")
        out = [(titles[pid], seed, pid) for seed, _rank, pid in self._seed_poem_rows() if titles.get(pid)]
        if len(VerseIndex._FAMOUS_TITLE_CACHE) >= 16:
            VerseIndex._FAMOUS_TITLE_CACHE.clear()
        VerseIndex._FAMOUS_TITLE_CACHE[key] = out
        return out

    def _famous_title_rows(self, q: str) -> list[tuple[sqlite3.Row, int]]:
        """标题命中 q 的名篇原句 [(verse_row, poem_score)]，按标题精度给分。"""
        out: list[tuple[sqlite3.Row, int]] = []
        for title, seed, pid in self._famous_title_index():
            if q == title:
                score = 960
            elif title.startswith(q):
                score = 930
            elif q in title:
                score = 880
            else:
                continue
            row = self.conn.execute(
                "SELECT * FROM verse WHERE poem_id = ? AND normalized_simple LIKE ? "
                "ESCAPE '\\' ORDER BY line_no LIMIT 1",
                (pid, f"{like_escape(seed)}%"),
            ).fetchone()
            if row is None:
                row = self._first_verse(pid)
            if row is not None:
                out.append((row, score))
        return out

    def _famous_contains_rows(self, q: str, max_rows: int) -> list[tuple[dict, int]]:
        """短查询（1~2 字）名篇全文补召回：返回 [(verse, 名篇种子顺位)]。

        trigram FTS 只索引 ≥3 字，单字/双字只能靠前缀；名篇里 q 落在非首句时
        （「酒」在《水调歌头》「把酒问青天」、《将进酒》「将进酒，杯莫停」）
        会被《酒》这类短标题诗挤到后面甚至缺席。这里按种子顺位遍历名篇，
        取整诗里整句含 q 的句子；结果按（库指纹, q）缓存，再次查询毫秒级。
        """
        key = (self._db_key(), q)
        cached = VerseIndex._FAMOUS_CONTAINS_CACHE.get(key)
        if cached is not None:
            return cached[:max_rows]
        esc = like_escape(q)
        seeds = [(seed, rank, pid) for seed, rank, pid in self._seed_poem_rows()
                 if q not in seed]  # 首句含 q 的已由步骤 2b 前缀召回
        out: list[tuple[dict, int]] = []
        if seeds:
            pids = [pid for _seed, _rank, pid in seeds]
            ph = ",".join("?" for _ in pids)
            # 只扫名篇这些诗的句子（合计数百行），一条查询取回全部含 q 句
            rows = self.conn.execute(
                f"SELECT id, poem_id, dynasty, kind, author, title, line_no, "
                f"content, content_simple, normalized_simple, fame FROM verse "
                f"WHERE poem_id IN ({ph}) AND normalized_simple LIKE ? ESCAPE '\\' "
                f"ORDER BY poem_id, line_no",
                (*pids, f"%{esc}%"),
            ).fetchall()
            by_pid: dict[str, sqlite3.Row] = {}
            for row in rows:
                by_pid.setdefault(row["poem_id"], row)
            author_used: dict[str, int] = {}
            for _seed, rank, pid in seeds:
                hit = by_pid.get(pid)
                if hit is None:
                    continue
                # 同一诗人最多取 2 条，避免某位名家的多个名篇把首屏占满，
                # 让搜「酒」时苏轼、李白、杜甫、王翰等名家都能出现。
                ak = fold_key(hit["author"] or "")
                if author_used.get(ak, 0) >= 2:
                    continue
                author_used[ak] = author_used.get(ak, 0) + 1
                out.append((dict(hit), rank))
        if len(VerseIndex._FAMOUS_CONTAINS_CACHE) >= 64:
            VerseIndex._FAMOUS_CONTAINS_CACHE.clear()
        VerseIndex._FAMOUS_CONTAINS_CACHE[key] = out
        return out[:max_rows]

    def _dynasty_names(self) -> list[str]:
        """库内全部朝代名（仅数十个），按库缓存；支撑短查询的朝代命中。"""
        key = self._db_key()
        cached = VerseIndex._DYNASTY_CACHE.get(key)
        if cached is not None:
            return cached
        names = [
            r[0] for r in self.conn.execute("SELECT DISTINCT dynasty FROM poem") if r[0]
        ]
        if len(VerseIndex._DYNASTY_CACHE) > 8:
            VerseIndex._DYNASTY_CACHE.clear()
        VerseIndex._DYNASTY_CACHE[key] = names
        return names

    def _poem_index_rows(self, q: str, limit: int) -> list[sqlite3.Row]:
        """诗名/作者精确与前缀命中：走 idx_poem_title_simple / idx_poem_author_simple。

        v0.74.0 前这里是 `title_simple LIKE '%q%' OR author_simple LIKE '%q%'`，
        前导通配在 93 万行 poem 表上每次搜索全表扫描约 0.2s。现在：
        - 精确/前缀（走索引，实测 1.5ms）；
        - 子串（≥3 字）交给步骤 4 的 FTS trigram 标题/作者字段。
        """
        esc = like_escape(q)
        return self.conn.execute(
            """
            SELECT id, dynasty, kind, author, title, author_simple, title_simple
            FROM poem
            WHERE title_simple = ? OR author_simple = ?
               OR title_simple LIKE ? ESCAPE '\\'
               OR author_simple LIKE ? ESCAPE '\\'
            ORDER BY (title_simple = ?) DESC, (author_simple = ?) DESC,
                     LENGTH(title_simple) ASC
            LIMIT ?
            """,
            (q, q, f"{esc}%", f"{esc}%", q, q, limit * 3),
        ).fetchall()

    def _dynasty_poem_rows(self, q: str, limit: int) -> list[sqlite3.Row]:
        """朝代命中：仅数十个朝代名里做包含匹配，再走 idx_poem_dynasty 取诗。"""
        matched = [d for d in self._dynasty_names() if q in d]
        if not matched:
            return []
        ph = ",".join("?" for _ in matched)
        return self.conn.execute(
            f"""
            SELECT id, dynasty, kind, author, title, author_simple, title_simple
            FROM poem WHERE dynasty IN ({ph}) LIMIT ?
            """,
            (*matched, limit * 2),
        ).fetchall()

    def _first_verse(self, poem_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM verse WHERE poem_id = ? ORDER BY line_no LIMIT 1",
            (poem_id,),
        ).fetchone()

    @staticmethod
    def _lcs_len(a: str, b: str) -> int:
        """最长公共连续子串长度（用于跨句片段相关性评分）。"""
        if not a or not b:
            return 0
        prev = [0] * (len(b) + 1)
        best = 0
        for ca in a:
            cur = [0] * (len(b) + 1)
            for j, cb in enumerate(b, 1):
                if ca == cb:
                    cur[j] = prev[j - 1] + 1
                    if cur[j] > best:
                        best = cur[j]
            prev = cur
        return best

    def _poem_carrier(self, poem_id: str, q: str) -> sqlite3.Row | None:
        """挑一句作为展示载体（决定前端标红哪句）。

        优先级：
        1) 完整包含 q 的单句——最精确；
        2) 跨句片段：与 q 最长公共子串最长的句子（平手取靠前句），
           让「兴百姓苦」这类被切句拆散的查询标到「百姓苦，」而非无关首句；
        3) 都没有则回退首句。
        """
        rows = self.conn.execute(
            "SELECT id, poem_id, dynasty, kind, author, title, line_no, "
            "content, content_simple, normalized_simple, fame "
            "FROM verse WHERE poem_id = ? ORDER BY line_no LIMIT 60",
            (poem_id,),
        ).fetchall()
        if not rows:
            return None
        if q:
            for row in rows:
                if q in (row["normalized_simple"] or ""):
                    return row
            best, best_len = None, 1  # 至少 2 字重合才算有意义的相关
            for row in rows:
                n = self._lcs_len(row["normalized_simple"] or "", q)
                if n > best_len:
                    best, best_len = row, n
            if best is not None:
                return best
        return rows[0]

    def _add_fulltext(self, scored: dict[str, dict], q: str, limit: int,
                      add) -> int:
        """把整诗全文命中并入 scored，返回新增条数。"""
        matches = self._fts_rows(q, limit)
        added = 0
        for poem_id, match_type, rank in matches:
            carrier = self._poem_carrier(poem_id, q)
            if not carrier:
                continue
            text = carrier["normalized_simple"] or ""
            # 字段命中分：标题 870 / 作者 860 / 全诗 840，
            # 低于单句前缀(900)、高于普通包含(800)。
            score = {3: 870, 2: 860, 1: 855, 0: 840}.get(rank, 840)
            item = {
                "verse_id": carrier["id"],
                "poem_id": carrier["poem_id"],
                "dynasty": carrier["dynasty"],
                "kind": carrier["kind"],
                "author": carrier["author"],
                "title": clean_title(carrier["title"]),
                "line_no": carrier["line_no"],
                "content": _variants.correct(carrier["content"], carrier["poem_id"]),
                "content_simple": _variants.correct(carrier["content_simple"], carrier["poem_id"]),
                "normalized_simple": text,
                "fame": carrier["fame"] or 0.0,
                "score": score,
                "match": match_type,
            }
            old = scored.get(item["verse_id"])
            if old is None or item["score"] > old["score"]:
                scored[item["verse_id"]] = item
                added += 1
        return added

    # ---------- 检索 ----------

    def search(self, query: str, limit: int = 10, fuzzy: bool = True,
               offset: int = 0) -> list[dict]:
        q = self._prepare(query)
        if not q:
            return []
        offset = max(0, offset)
        page_size = limit
        # 分页：放大召回与排序窗口，最后按 offset 切出本页
        limit = limit + offset

        esc = like_escape(q)
        scored: dict[str, dict] = {}

        def add(rows: list[sqlite3.Row], kind: str, score: int | None = None,
                fame_rank: int | None = None) -> None:
            for row in rows:
                text = row["normalized_simple"] or ""
                if score is not None:
                    final_score = score
                elif kind == "exact":
                    final_score = 1000
                elif kind == "prefix":
                    final_score = 900
                elif kind == "contains":
                    pos = text.find(q)
                    final_score = 800 - (pos if pos >= 0 else 30)
                elif kind == "variant":
                    final_score = 600
                else:  # poem
                    final_score = 400
                item = {
                    "verse_id": row["id"],
                    "poem_id": row["poem_id"],
                    "dynasty": row["dynasty"],
                    "kind": row["kind"],
                    "author": row["author"],
                    "title": clean_title(row["title"]),
                    "line_no": row["line_no"],
                    "content": _variants.correct(row["content"], row["poem_id"]),
                    "content_simple": _variants.correct(row["content_simple"], row["poem_id"]),
                    "normalized_simple": text,
                    "fame": row["fame"] or 0.0,
                    "score": final_score,
                    "match": kind,
                }
                if fame_rank is not None:
                    item["fame_rank"] = fame_rank
                old = scored.get(item["verse_id"])
                if old is None or item["score"] > old["score"]:
                    scored[item["verse_id"]] = item

        # 1. 精确（走索引，极快）
        add(self._rows(
            "normalized_simple = ?", (q,), limit * 3), "exact")
        # 2. 前缀（case_sensitive_like=ON 后走索引，极快）
        add(self._rows(
            "normalized_simple LIKE ? ESCAPE '\\'", (f"{esc}%",), limit * 5), "prefix")

        # 2b. 名篇种子补召回：步骤 2 的前缀 LIMIT 常被「明月。」这类叠句和冷门诗
        #     占满，导致「明月几时有」「床前明月光」等名篇落到截断之外。对包含 q
        #     的名篇首句种子单独按索引取回（种子仅数百条，毫秒级），使意象词
        #     检索也能把教材名篇顶到前排。单字（「酒」「月」）同样适用。
        if len(q) >= 1:
            for seed in self._FAMOUS_FIRSTLINES:
                if q in seed:
                    # 种子原篇有大量同句仿作，直接取前 3 条常被摹作占满
                    # （「对酒当歌」→ 张克家《新雁过妆楼》）；按种子作者取原篇。
                    row = self.famous_seed_row(seed)
                    if row is not None:
                        add([row], "prefix")
                    else:
                        add(self._rows(
                            "normalized_simple LIKE ? ESCAPE '\\'",
                            (f"{like_escape(seed)}%",), 3), "prefix")

        # 3. 诗名/作者（与诗句结果并存）。按匹配精度加权：
        #    完整标题/作者 > 标题前缀 > 子串，确保搜「山坡羊 潼关怀古」
        #    或「潼关怀古」时目标诗排在泛化的近似句之前。
        # 性能（v0.74.0）：原 `title_simple LIKE '%q%' OR author_simple LIKE '%q%'`
        # 前导通配在 93 万行 poem 表上每次全表扫描（0.2s）。改为：
        #   - 精确/前缀走 poem(title_simple)/(author_simple) 索引（1.5ms）；
        #   - ≥3 字的子串交给步骤 4 的 FTS trigram（标题/作者字段）；
        #   - 朝代走小集合 + idx_poem_dynasty。
        for poem in self._poem_index_rows(q, limit):
            first = self._first_verse(poem["id"])
            if not first:
                continue
            title_simple = poem["title_simple"] or ""
            author_simple = poem["author_simple"] or ""
            # 978/968 高于 contains(800)，低于精确句(1000)/前缀(900)需再校准：
            # 让诗名精确命中略高于前缀句，标题前缀次之，纯包含最低。
            if q == title_simple or q == author_simple:
                poem_score = 960
            elif title_simple.startswith(q) or author_simple.startswith(q):
                poem_score = 930
            else:
                poem_score = 880
            add([first], "poem", poem_score)

        # 3c. 词牌 / 共同标题的名篇补召回：步骤 3 的索引窗口只有 limit*3，
        #     「如梦令」这类 400+ 首同题的词牌会被入库顺序占满，李清照两首
        #     《如梦令》根本进不了候选。按名篇种子反查标题，把原篇补进来，
        #     再由 _rank 的名篇顺位顶到前排。
        if len(q) >= 2:
            for row, score in self._famous_title_rows(q):
                add([row], "poem", score)

        # 3a. 朝代（「唐」「宋」等单字/短语）：不再在 FTS 虚表上 LIKE 全表扫，
        #     用缓存的朝代小集合匹配 + idx_poem_dynasty 取诗。
        for poem in self._dynasty_poem_rows(q, limit):
            first = self._first_verse(poem["id"])
            if first:
                add([first], "dynasty", 855)

        # 3b. 精确作者名（如「杜甫」「苏轼」）：库内 fame 全为 0，上面的诗名查询
        #     按 LENGTH(title_simple) ASC 取前 limit*3，只会捞到《闷》《麂》《猿》
        #     这类单字标题冷僻诗，名篇根本进不了候选。此处按作者名精确命中，
        #     用 _fame_key 从该作者全部诗的首句里挑出名篇补进候选，让搜作者名
        #     呈现的是「春望/望岳/春夜喜雨」而非辑佚残句。
        is_exact_author = self.exact_author(query) is not None
        if is_exact_author:
            # 先取该作者简繁写法，再走 idx_verse_author 索引取首句（毫秒级），
            # 避免 poem×verse 关联全表扫描（曾达 3.4s）。
            author_names = [
                r[0] for r in self.conn.execute(
                    "SELECT DISTINCT author FROM poem WHERE author_simple = ?", (q,)
                )
            ]
            if author_names:
                ph = ",".join("?" for _ in author_names)
                author_firsts = self.conn.execute(
                    f"SELECT * FROM verse WHERE author IN ({ph}) AND line_no = 0",
                    author_names,
                ).fetchall()
                add(sorted(author_firsts, key=self._fame_key)[:limit * 3], "poem", 960)

        # 2c. 短查询名篇全文补召回：单字/双字（如「酒」「明月」）走不了 trigram FTS，
        #     名篇里 q 落在非首句时（「酒」在《水调歌头》「把酒问青天」、「酒」在
        #     《将进酒》「将进酒，杯莫停」）只能靠前缀召回，会被《酒》这类一长串
        #     短标题诗挤到后面甚至缺席。这里按名篇种子顺位遍历其诗，取整句含 q
        #     的句子并带上知名度顺位，让教材级名篇稳定排在标题泛匹配之前。
        if (
            1 <= len(q) <= 2
            and not is_exact_author
            and q not in self._dynasty_names()
        ):
            for row, rank in self._famous_contains_rows(q, limit * 3):
                add([row], "fulltext", 900, fame_rank=rank)

        def _dedupe_results(rows: list[dict]) -> list[dict]:
            """合并同一首诗的多个刻本/分段版本，避免检索结果成对重复。

            库内同一作品常并存 UUID 整句版与短 id 半句版两条 poem 记录，首句
            互为前缀（「国破山河在，城春草木深。」/「国破山河在，」）。作者页
            已由 _dedupe_first_rows 合并；检索此前仅按 verse_id 去重，搜作者名
            时同一句会以两个 poem_id 连着出现两次。这里按「同作者 + 首句互为
            前缀」折叠，保留排名最靠前（最完整、最干净）的一条。
            """
            kept: list[dict] = []
            buckets: dict[tuple[str, str], list[str]] = {}
            first_cache: dict[str, str] = {}
            for r in rows:
                pid = r["poem_id"]
                nf = first_cache.get(pid)
                if nf is None:
                    first = r if r["line_no"] == 0 else self._first_verse(pid)
                    nf = fold_key((first or r)["normalized_simple"] or "")
                    first_cache[pid] = nf
                author = self.author_variants(r["author"] or "")[0]
                bk = (author, nf[:2] or "_")
                group = buckets.setdefault(bk, [])
                if any(nf.startswith(cn) or cn.startswith(nf) for cn in group):
                    continue
                group.append(nf)
                kept.append(r)
            return kept

        def _rank(r: dict) -> tuple:
            # 名篇优先 → 匹配精度 → 规整度（剔除残句/校记噪文）。
            # 库内 fame 全 0，旧排序的 -fame 完全失效，等同按入库顺序。
            fk = self._fame_key(r)
            # 短查询名篇全文补召回的行（非首句）自带种子顺位，用它替换 fame 档
            fr = r.get("fame_rank")
            if fr is not None:
                fk = (min(fr, fk[0]),) + fk[1:]
            score = r["score"]
            # 「明月，」「明月。」这类二字叠句 exact 命中得分 1000，会霸榜压过
            # 「明月几时有」等名篇；极短 exact（≤3 字）降权到 poem 档之下。
            if r["match"] == "exact" and len(r["normalized_simple"]) <= 3:
                score = 700
            return (0 if fk[0] < VerseIndex._FAMOUS_RANK_MISS else 1,
                    -score, fk[0], fk[1], fk[2], fk[3], fk[4])

        # 4. 整诗全文 / 多字段（FTS5 trigram）：跨句组合（「兴百姓苦」）、
        #    标点不敏感、按朝代检索的核心。FTS5 子串匹配极快，正常都执行。
        self._add_fulltext(scored, q, limit, add)

        # 强结果（精确/前缀/诗名/整诗字段）任一命中即短路昂贵的 contains/fuzzy。
        has_strong = any(
            r["match"] in ("exact", "prefix", "poem", "title", "author", "dynasty", "fulltext")
            for r in scored.values()
        )
        if has_strong:
            results = _dedupe_results(sorted(scored.values(), key=_rank))
            return results[offset:offset + page_size]

        # 5. 包含：无 FTS5 索引且无任何结果时才做（全表扫描，约 1s/次）。
        #    有 FTS5 时整诗全文已覆盖任意子串，无需再全表扫描 verse。
        if not self._fts_table and not scored:
            add(self._rows(
                "normalized_simple LIKE ? ESCAPE '\\'", (f"%{esc}%",), limit * 8), "contains")

        # 6. 近似（异文）：仅在前置结果仍不足时跑。
        # 性能（v0.36.0）：`LIKE '%..%'` 前缀通配在 992 万行 verse 上是全表
        # 扫描，冷启动单次可达 57s。v0.74.0：有 FTS5 时改用 trigram 分块召回
        # 候选诗再逐句比对（_add_variant_fts），彻底去掉通配 LIKE 全表扫描；
        # 仅无 FTS 的小库/夹具保留旧的逐位通配回退。
        if fuzzy and len(scored) < limit:
            if self._fts_table:
                self._add_variant_fts(scored, q, limit, add)
            else:
                for pattern in self._variant_patterns(q)[:3]:
                    add(self._rows(
                        "normalized_simple LIKE ? ESCAPE '\\'", (f"%{pattern}%",), limit * 2),
                        "variant")
                    if len(scored) >= limit * 2:
                        break

        results = _dedupe_results(sorted(scored.values(), key=_rank))
        return results[offset:offset + page_size]

    def _add_variant_fts(self, scored: dict[str, dict], q: str, limit: int,
                         add) -> None:
        """近似（异文/错一字）：FTS5 trigram 分块召回候选诗，再在诗内逐句比对。

        q 切成重叠三元组，用 OR 短语走 trigram 索引（bm25 优先多块命中的诗），
        只在候选诗的句子里找「等长且仅差一字」的句子。复杂度从扫全库 992 万行
        降到 O(候选数)，线上实测 25–80ms（旧通配 LIKE 每轮约 1s）。
        """
        if len(q) < 4:
            # 3 字查询的「一字通配」需要 2 字连续子串索引，trigram 无能为力；
            # 短查询本身有精确/前缀/FTS 兜底，不做昂贵的全表 LIKE。
            return
        chunks = list(dict.fromkeys(q[i:i + 3] for i in range(len(q) - 2)))
        phrase = " OR ".join('"' + c.replace('"', '""') + '"' for c in chunks)
        try:
            rows = self.conn.execute(
                f"SELECT poem_id FROM {self._fts_table} WHERE {self._fts_table} MATCH ? "
                f"ORDER BY rank LIMIT ?",
                (phrase, max(limit * 4, 16)),
            ).fetchall()
        except sqlite3.OperationalError:
            return
        for row in rows:
            verses = self.conn.execute(
                "SELECT id, poem_id, dynasty, kind, author, title, line_no, "
                "content, content_simple, normalized_simple, fame "
                "FROM verse WHERE poem_id = ? ORDER BY line_no LIMIT 60",
                (row["poem_id"],),
            ).fetchall()
            for v in verses:
                text = v["normalized_simple"] or ""
                if len(text) != len(q):
                    continue
                diff = 0
                for a, b in zip(text, q):
                    if a != b:
                        diff += 1
                        if diff > 1:
                            break
                if diff <= 1:
                    add([v], "variant", 600)
                    break

    def suggest(self, terms: list[str], limit: int = 3) -> tuple[list[dict], list[str]]:
        """按关键词召回候选诗句（供新起点推荐）。

        返回 `(items, matched_terms)`；`items` 按匹配层级 → fame 排序。
        """
        terms = [term for term in terms if term]
        if not terms:
            return [], []
        clauses = " OR ".join(
            "normalized_simple LIKE ? ESCAPE '\\'" for _ in terms
        )
        params = [f"%{like_escape(term)}%" for term in terms]
        # v0.74.0：优先走「推荐句池」verse_pick（名家诗句约 15 万行，
        # 按 fame 索引排序，实测 20ms）；没有该表的小库/夹具退回 verse 全表。
        table = self._pick_table or "verse"
        rows = self.conn.execute(
            f"""
            SELECT id, poem_id, author, title, content, normalized_simple, fame
            FROM {table}
            WHERE {clauses}
            ORDER BY fame DESC
            LIMIT ?
            """,
            (*params, max(limit * 20, 60)),
        ).fetchall()

        matched_terms: list[str] = []
        scored: list[tuple[int, sqlite3.Row]] = []
        for row in rows:
            text = row["normalized_simple"] or ""
            rank = 0
            for term in terms:
                if term not in text:
                    continue
                if term not in matched_terms:
                    matched_terms.append(term)
                if text == term:
                    rank = max(rank, 3)
                elif text.startswith(term):
                    rank = max(rank, 2)
                else:
                    rank = max(rank, 1)
            if rank:
                scored.append((rank, row))

        labels = {3: "exact", 2: "prefix", 1: "contains"}
        scored.sort(key=lambda pair: (-pair[0], -(pair[1]["fame"] or 0.0), pair[1]["id"]))
        items = [
            {
                "verse_id": row["id"],
                "author": row["author"],
                "title": clean_title(row["title"]),
                "content": row["content"],
                "match": labels[rank],
                "fame": row["fame"] or 0.0,
            }
            for rank, row in scored[:limit]
        ]
        return items, matched_terms

    def top_verses(self, limit: int = 3) -> list[dict]:
        """关键词无命中时的兜底：按 fame 返回热门句。

        v0.74.0：走推荐句池 verse_pick（fame 索引），不再对 992 万行 verse
        全表排序（1.1s → 毫秒级）。
        """
        table = self._pick_table or "verse"
        rows = self.conn.execute(
            f"""
            SELECT id, author, title, content, fame
            FROM {table}
            ORDER BY fame DESC, id
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            {
                "verse_id": row["id"],
                "author": row["author"],
                "title": clean_title(row["title"]),
                "content": row["content"],
                "match": "fallback",
                "fame": row["fame"] or 0.0,
            }
            for row in rows
        ]

    # ---------- 文字内诗句识别（多句分别溯源全诗） ----------
    # 一段自由文字里可能直接引用多位诗人的名句，且常嵌在口语里
    # （「他说天生我材必有用」）。按标点切段后在段内滑窗做整句精确
    # 匹配（含异文别名），每句溯源到最可能的一首诗，返回带原文字符
    # 位置的注释，供前端就地着色并点击弹全诗。
    _SEG_SPLIT = re.compile(r"[，。！？、；：,.!?\s\u3000“”‘’「」《》（）()]+")
    _MIN_DETECT_LEN = 4      # 太短的片段易误匹配，跳过
    _MAX_DETECT_LEN = 14     # 滑窗上限，避免长句 O(n²) 爆炸
    _LEAD_FILLER = "念说道曰有是又却但只要更便即则而况嗟乎噫嘻盖夫"  # 常挂在诗句前的口语/虚词
    # 全库 fame 均为 0，改用内置名家优先级：教材/日常名篇作者优先。
    _AUTHOR_RANK = {
        "李白": 100, "杜甫": 100, "苏轼": 100, "白居易": 98, "王维": 97,
        "曹操": 96, "屈原": 96, "辛弃疾": 95, "李清照": 95, "陆游": 94,
        "陶渊明": 93, "李商隐": 92, "杜牧": 92, "王昌龄": 90, "孟浩然": 90,
        "柳永": 90, "李煜": 90, "元稹": 88, "刘禹锡": 88, "岑参": 87,
        "高适": 87, "王之涣": 86, "张养浩": 86, "马致远": 86, "毛泽东": 90,
        "王安石": 89, "黄庭坚": 87, "秦观": 86, "周邦彦": 85, "姜夔": 84,
        "关汉卿": 85, "汤显祖": 84, "曹雪芹": 88, "诗经": 90, "佚名": 10,
    }
    _TITLE_NOISE = re.compile(r"[①②③④⑤⑥⑦⑧⑨⑩]|\b其[一二三四五六七八九十]+\b|\s")

    def _pick_best_verse(self, q: str) -> sqlite3.Row | None:
        """把规范化查询串反查到最可能的一首诗（名家优先、标题干净优先）。"""
        rows = self.conn.execute(
            """
            SELECT v.id AS verse_id, v.poem_id, v.dynasty, v.author,
                   v.title, v.content
            FROM verse v JOIN poem p ON p.id = v.poem_id
            WHERE v.normalized_simple = ?
            """,
            (q,),
        ).fetchall()
        if not rows:
            return None
        def score(row: sqlite3.Row) -> tuple:
            author_rank = self._AUTHOR_RANK.get(row["author"], 50)
            title = row["title"] or ""
            noise = len(self._TITLE_NOISE.findall(title))
            # 标题越短越可能是正题（《将进酒》优于带长序言的变体）
            return (-author_rank, noise, len(title), row["verse_id"])
        return min(rows, key=score)

    def detect(self, text: str, limit: int = 30) -> list[dict]:
        """从一段文字里识别引用的诗句，逐句溯源到全诗。

        返回 `[{start, end, text, verse_id, poem_id, dynasty, author,
        title, content}]`，start/end 是片段在原文中的字符下标（半开区间）。
        """
        if not text:
            return []
        out: list[dict] = []
        # 按标点切段，保留原文位置
        cursor = 0
        segments: list[tuple[int, int, str]] = []
        for sep in self._SEG_SPLIT.finditer(text):
            if sep.start() > cursor:
                segments.append((cursor, sep.start(), text[cursor:sep.start()]))
            cursor = sep.end()
        if cursor < len(text):
            segments.append((cursor, len(text), text[cursor:]))

        for start, end, raw in segments:
            norm_seg = self._prepare(raw)
            # 段内滑窗：优先长匹配，命中后跳过被覆盖的字符，避免「他说XXX」漏检
            i, seg_len = 0, len(norm_seg)
            while i < seg_len:
                best = None  # (j, row, q)
                upper = min(seg_len, i + self._MAX_DETECT_LEN)
                for j in range(upper, i + self._MIN_DETECT_LEN - 1, -1):
                    q = norm_seg[i:j]
                    row = self._pick_best_verse(q) or (
                        self._pick_best_verse(VERSE_ALIASES[q]) if q in VERSE_ALIASES else None
                    )
                    # 前导虚词剥离：连续去掉「又/念/说…」等口语字，取作者排名
                    # 最高的命中。这样「又念对酒当歌」不会被误认作柳永的词句，
                    # 而一路剥离到「对酒当歌」、溯源到曹操《短歌行》。
                    best_q, best_row, best_trim = q, row, 0
                    probe = q
                    while probe and probe[0] in self._LEAD_FILLER and len(probe) > self._MIN_DETECT_LEN:
                        probe = probe[1:]
                        srow = self._pick_best_verse(probe) or (
                            self._pick_best_verse(VERSE_ALIASES[probe])
                            if probe in VERSE_ALIASES else None
                        )
                        if srow is not None:
                            cur_rank = self._AUTHOR_RANK.get(best_row["author"], 50) if best_row else -1
                            if self._AUTHOR_RANK.get(srow["author"], 50) > cur_rank:
                                best_q, best_row, best_trim = probe, srow, len(q) - len(probe)
                    row, q, trim = best_row, best_q, best_trim
                    if row is not None:
                        best = (j, row, q, trim)
                        break
                if best is None:
                    i += 1
                    continue
                j, row, q, trim = best
                out.append({
                    "start": start + i + trim,
                    "end": start + j,
                    "text": raw[i + trim:j],
                    "verse_id": row["verse_id"],
                    "poem_id": row["poem_id"],
                    "dynasty": row["dynasty"],
                    "author": row["author"],
                    "title": clean_title(row["title"]),
                    "content": _variants.correct(row["content"], row["poem_id"]),
                })
                i = j  # 跳过已识别部分
                if len(out) >= limit:
                    return out
        return out

    def by_authors(self, authors: list[str], per_author: int = 2) -> list[dict]:
        """按订阅的诗人取代表作（走 idx_verse_author + idx_verse_poem）。

        fame 全为 0 时无法排序，改用「标题干净 + 句子短」的启发式挑首句，
        保证返回的是名家名下常见名篇，而不是长序言或奇怪的变体。
        """
        out: list[dict] = []
        for author in authors:
            name = (author or "").strip()
            if not name:
                continue
            rows = self.conn.execute(
                """
                SELECT v.id, v.poem_id, v.dynasty, v.author, v.title,
                       v.line_no, v.content, v.content_simple, v.fame
                FROM verse v
                WHERE v.author LIKE ? ESCAPE '\\'
                ORDER BY v.poem_id, v.line_no
                LIMIT 4000
                """,
                (name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",),
            ).fetchall()
            # 每首诗取首句，按「标题短、句子短、标题无噪声」排序，挑前若干首
            first_by_poem: dict[str, sqlite3.Row] = {}
            for row in rows:
                first_by_poem.setdefault(row["poem_id"], row)
            candidates = sorted(
                first_by_poem.values(),
                key=lambda r: (
                    len(self._TITLE_NOISE.findall(r["title"] or "")),
                    len(r["title"] or ""),
                    len(r["content_simple"] or r["content"] or ""),
                    r["poem_id"],
                ),
            )
            for row in candidates[:per_author]:
                out.append({
                    "verse_id": row["id"],
                    "poem_id": row["poem_id"],
                    "dynasty": row["dynasty"],
                    "author": row["author"],
                    "title": clean_title(row["title"]),
                    "line_no": row["line_no"],
                    "content": _variants.correct(row["content"], row["poem_id"]),
                    "content_simple": _variants.correct(row["content_simple"], row["poem_id"]),
                    "fame": row["fame"] or 0.0,
                    "match": "author",
                    "reason": author,
                })
        return out

    # ---------- 朝代 / 作者索引 ----------
    # 库内 fame 字段全为 0，无法按名气排序。这里以「全网公认名篇」为依据：
    # 按小学必背 70 首、初高中必背篇目、唐诗三百首 / 宋词三百首、各大家公开
    # 代表作名录整理有序首句榜单，同作者内按公认知名度先后排列；未入榜作品
    # 再按「规整度」启发式（剔除辑佚残句/空题/带校记缺字）兜底。纯展示层，不改库。

    _FRAGMENT_TITLES = {"句", "句断", "断句", "残句", "佚题", "無題", "无题", ""}

    # 全网公开公认名篇首句（简体通行写法，按作者分组、组内按知名度排序）。
    # 依据：小学生必背古诗 70 首、初高中语文必背篇目、唐诗三百首、宋词三百首/
    # 宋词精选、古诗文网与各大家公开「代表作」词条；首句写法已按库内刻本异文核对，
    # 避免繁简/异体字漏配，也避免按标题匹配误中同名冷门诗。
    _FAMOUS_BY_AUTHOR = {
        "杜甫": [
            "国破山河在", "岱宗夫如何", "风急天高猿啸哀", "好雨知时节", "八月秋高风怒号", "两个黄鹂鸣翠柳",
            "剑外忽传收蓟北", "丞相祠堂何处寻", "昔闻洞庭水", "细草微风岸", "黄四娘家花满蹊", "岐王宅里寻常见",
            "今夜鄜州月", "舍南舍北皆春水", "锦城丝管日纷纷", "玉露凋伤枫树林", "群山万壑赴荆门", "车辚辚马萧萧",
            "三月三日天气新", "人生不相见", "迟日江山丽", "江碧鸟逾白",
        ],
        "李白": [
            "床前明月光", "君不见黄河之水天上来", "日照香炉生紫烟", "朝辞白帝彩云间", "李白乘舟将欲行", "故人西辞黄鹤楼",
            "金樽清酒斗十千", "噫吁嚱", "海客谈瀛洲", "天门中断楚江开", "众鸟高飞尽", "小时不识月",
            "杨花落尽子规啼", "青山横北郭", "炉火照天地", "花间一壶酒", "渡远荆门外", "峨眉山月半轮秋",
            "谁家玉笛暗飞声", "云想衣裳花想容", "长相思在长安", "长安一片月", "明月出天山", "大鹏一日同风起",
            "问余何意栖碧山", "兰陵美酒郁金香",
        ],
        "苏轼": [
            "明月几时有", "大江东去", "莫听穿林打叶声", "十年生死两茫茫", "老夫聊发少年狂", "横看成岭侧成峰",
            "水光潋滟晴方好", "黑云翻墨未遮山", "竹外桃花三两枝", "一别都门三改火", "缺月挂疏桐", "花褪残红青杏小",
            "春未老风细柳斜斜", "人生到处知何似", "春宵一刻值千金", "荷尽已无擎雨盖", "东风袅袅泛崇光", "明月如霜",
            "落日绣帘卷", "似花还似非花", "夜饮东坡醒复醉", "簌簌衣巾落枣花", "细雨斜风作晓寒", "山下兰芽短浸溪",
            "暮云收尽溢清寒", "有情风万里卷潮来", "乳燕飞华屋", "霜降水痕收",
        ],
        # 近现代：毛泽东诗词（首句按库内通行简体写法；按公认知名度排序，
        # 确保作者页与搜「毛泽东」时《沁园春·雪》《沁园春·长沙》《七律·长征》
        # 《忆秦娥·娄山关》《清平乐·六盘山》等名篇稳定排在最前）。
        "毛泽东": [
            "北国风光", "独立寒秋", "红军不怕远征难", "西风烈", "天高云淡",
            "大雨落幽燕", "才饮长沙水", "我失骄杨君失柳", "风雨送春归",
            "钟山风雨起苍黄", "别梦依稀咒逝川", "一山飞峙大江边", "九嶷山上白云飞",
            "飒爽英姿五尺枪", "小小寰球", "雪压冬云白絮飞", "饮茶粤海未能忘",
            "长夜难明赤县天", "茫茫九派流中国", "山下旌旗在望", "正是神都有事时",
            "暮色苍茫看劲松", "东方欲晓", "人生易老天难老", "绿水青山枉自多",
            "春风杨柳万千条", "久有凌云志", "横空出世", "一从大地起风雷",
            "宁化", "漫天皆白", "万木霜天红烂漫",
        ],
        "王维": [
            "空山新雨后", "红豆生南国", "单车欲问边", "渭城朝雨浥轻尘", "独在异乡为异客", "空山不见人",
            "独坐幽篁里", "人闲桂花落", "君自故乡来", "寒山转苍翠", "太乙近天都", "楚塞三湘接",
            "积雨空林烟火迟", "木末芙蓉花", "风劲角弓鸣", "桃红复含宿雨", "万壑树参天",
        ],
        "白居易": [
            "离离原上草", "江南好", "浔阳江头夜送客", "汉皇重色思倾国", "小娃撑小艇", "孤山寺北贾亭西",
            "绿蚁新醅酒", "一道残阳铺水中", "人间四月芳菲尽", "卖炭翁", "田家少闲月", "花非花雾非雾",
            "汴水流",
        ],
        "李清照": [
            "寻寻觅觅", "昨夜雨疏风骤", "常记溪亭日暮", "红藕香残玉簟秋", "薄雾浓云愁永昼", "风住尘香花已尽",
            "蹴罢秋千", "天接云涛连晓雾", "香冷金猊", "萧条庭院", "落日熔金", "暗淡轻黄体性柔",
            "庭院深深深几许", "绣面芙蓉一笑开", "髻子伤春慵更梳",
        ],
        "辛弃疾": [
            "东风夜放花千树", "千古江山", "醉里挑灯看剑", "明月别枝惊鹊", "少年不识愁滋味", "郁孤台下清江水",
            "楚天千里清秋", "更能消几番风雨", "茅檐低小", "绿树听鹈鴂", "一轮秋影转金波", "何处望神州",
            "晚日寒鸦一片愁", "甚矣吾衰矣",
        ],
        "陆游": [
            "死去元知万事空", "莫笑农家腊酒浑", "红酥手", "驿外断桥边", "当年万里觅封侯", "风卷江湖雨暗村",
            "迢迢天汉西南落", "早岁那知世事艰", "僵卧孤村不自哀", "世味年来薄似纱", "家住苍烟落照间",
        ],
        "李商隐": [
            "锦瑟无端五十弦", "相见时难别亦难", "君问归期未有期", "向晚意不适", "云母屏风烛影深", "昨夜星辰昨夜风",
            "宣室求贤访逐臣", "海外徒闻更九州", "猿鸟犹疑畏简书", "深居俯夹城", "本以高难饱", "为有云屏无限娇",
            "竹坞无尘水槛清",
        ],
        "杜牧": [
            "远上寒山石径斜", "清明时节雨纷纷", "千里莺啼绿映红", "烟笼寒水月笼沙", "长安回望绣成堆", "多情却似总无情",
            "胜败兵家事不期", "青山隐隐水迢迢", "自是寻春去校迟",
        ],
        "孟浩然": [
            "春眠不觉晓", "移舟泊烟渚", "故人具鸡黍", "八月湖水平", "木落雁南度", "寂寂竟何待",
            "山光忽西落", "人事有代谢", "北山白云里",
        ],
        "王之涣": [
            "白日依山尽", "黄河远上白云间", "杨柳东风树",
        ],
        "张继": [
            "月落乌啼霜满天",
        ],
        "刘禹锡": [
            "湖光秋月两相和", "九曲黄河万里沙", "巴山楚水凄凉地", "朱雀桥边野草花", "山围故国周遭在", "自古逢秋悲寂寥",
            "杨柳青青江水平", "塞北梅花羌笛吹", "紫陌红尘拂面来",
        ],
        "陶渊明": [
            "结庐在人境", "种豆南山下", "少无适俗韵", "人生无根蒂", "孟夏草木长", "秋菊有佳色",
            "栖栖失群鸟",
        ],
        "王勃": [
            "城阙辅三秦", "滕王高阁临江渚", "九日重阳节", "采莲归",
        ],
        "张若虚": [
            "春江潮水连海平",
        ],
        "岑参": [
            "北风卷地白草折", "故园东望路漫漫", "君不见走马川行雪海边", "塔势如涌出", "联步趋丹陛", "走马西来欲到天",
            "弯弯月出挂城头",
        ],
        "高适": [
            "汉家烟尘在东北",
        ],
        "王安石": [
            "爆竹声中一岁除", "京口瓜洲一水间", "飞来山上千寻塔", "墙角数枝梅", "登临送目", "明妃初出汉宫时",
        ],
        "欧阳修": [
            "庭院深深深几许", "去年元夜时", "群芳过后西湖好", "候馆梅残", "尊前拟把归期说", "把酒祝东风",
        ],
        "柳永": [
            "寒蝉凄切", "东南形胜", "伫倚危楼风细细", "对潇潇暮雨洒江天", "自春来惨绿愁红", "长安古道马迟迟",
            "黄金榜上", "望处雨收云断", "冻云黯淡天气",
        ],
        "岳飞": [
            "怒发冲冠", "昨夜寒蛩不住鸣", "遥望中原", "雄气堂堂贯斗牛",
        ],
        "文天祥": [
            "辛苦遭逢起一经", "几日随风北海游", "草合离宫转夕晖", "梅花南北路",
        ],
        "纳兰性德": [
            "人生若只如初见", "谁念西风独自凉", "一生一代一双人", "辛苦最怜天上月", "谁翻乐府凄凉曲", "纤月黄昏庭院",
        ],
        "李煜": [
            "春花秋月何时了", "无言独上西楼", "帘外雨潺潺", "林花谢了春红", "多少恨", "别来春半",
            "四十年来家国", "昨夜风兼雨", "云一緺",
        ],
        "秦观": [
            "纤云弄巧", "漠漠轻寒上小楼", "雾失楼台", "梅英疏淡", "山抹微云", "西城杨柳弄春柔",
            "碧水惊秋", "晓色云开",
        ],
        "周邦彦": [
            "柳阴直", "燎沉香", "并刀如水", "月皎惊乌栖不定", "章台路", "风老莺雏",
            "怨怀无托",
        ],
        "姜夔": [
            "淮左名都", "旧时月色", "苔枝缀玉", "燕燕轻盈", "庾郎先自吟愁赋", "闹红一舸",
            "渐吹尽枝头香絮",
        ],
        "黄庭坚": [
            "我居北海君南海", "痴儿了却公家事", "春归何处", "断虹霁雨", "黄菊枝头生晓寒", "万里黔中一漏天",
            "诸将说封侯",
        ],
        "陈子昂": [
            "前不见古人",
        ],
        "贺知章": [
            "碧玉妆成一树高", "少小离家老大回", "稽山罢雾郁嵯峨",
        ],
        "王昌龄": [
            "秦时明月汉时关", "青海长云暗雪山", "大漠风尘日色昏", "金井梧桐秋叶黄", "荷叶罗裙一色裁", "醉别江楼橘柚香",
        ],
        "王翰": [
            "葡萄美酒夜光杯",
        ],
        "常建": [
            "清晨入古寺",
        ],
        "刘长卿": [
            "苍苍竹林寺", "日暮苍山远", "三年谪宦此栖迟", "摇落暮天迥",
        ],
        "韦应物": [
            "独怜幽草涧边生", "去年花里逢君别", "怀君属秋夜", "楚江微雨里", "今朝郡斋冷",
        ],
        "柳宗元": [
            "千山鸟飞绝", "渔翁夜傍西岩宿", "城上高楼接大荒",
        ],
        "元稹": [
            "曾经沧海难为水", "秋丛绕舍似陶家", "寥落古行宫", "山水万重书断绝",
        ],
        "韩愈": [
            "天街小雨润如酥", "一封朝奏九重天", "新年都未有芳华", "草树知春不久归", "山石荦确行径微",
        ],
        "贾岛": [
            "松下问童子", "十年磨一剑", "闲居少邻并",
        ],
        "李贺": [
            "黑云压城城欲摧", "吴丝蜀桐张高秋", "老兔寒蟾泣天色", "茂陵刘郎秋风客", "男儿何不带吴钩", "琉璃钟",
        ],
        "温庭筠": [
            "小山重叠金明灭", "晨起动征铎", "梳洗罢", "柳丝长",
        ],
        "范仲淹": [
            "塞下秋来风景异", "碧云天黄叶地", "江上往来人",
        ],
        "晏殊": [
            "一曲新词酒一杯", "槛菊愁烟兰泣露", "金风细细", "小径红稀", "燕子来时新社",
        ],
        "崔颢": [
            "昔人已乘黄鹤去", "君家何处住", "家临九江水", "岧峣太华俯咸京",
        ],
        "王湾": [
            "客路青山外",
        ],
        "张志和": [
            "西塞山前白鹭飞",
        ],
        "张九龄": [
            "海上生明月", "兰叶春葳蕤", "自君之出矣", "万丈洪泉落",
        ],
        "骆宾王": [
            "鹅鹅鹅", "西陆蝉声唱", "此地别燕丹",
        ],
        "孟郊": [
            "慈母手中线", "昔日龌龊不足夸", "秋月颜色冰",
        ],
        "林升": [
            "山外青山楼外楼",
        ],
        "叶绍翁": [
            "萧萧梧叶送寒声",
        ],
        "朱熹": [
            "胜日寻芳泗水滨", "半亩方塘一鉴开", "昨夜江边春水生",
        ],
        "龚自珍": [
            "九州生气恃风雷", "浩荡离愁白日斜",
        ],
        "于谦": [
            "凿开混沌得乌金",
        ],
        "郑燮": [
            "咬定青山不放松",
        ],
        "王冕": [
            "冰雪林中著此身",
        ],
        "袁枚": [
            "白日不到处",
        ],
        "高鼎": [
            "草长莺飞二月天",
        ],
        "胡令能": [
            "蓬头稚子学垂纶",
        ],
        "李绅": [
            "锄禾日当午", "春种一粒粟",
        ],
        "罗隐": [
            "不论平地与山尖", "得即高歌失即休",
        ],
        "卢纶": [
            "月黑雁飞高", "林暗草惊风",
        ],
        "张养浩": [
            "峰峦如聚",
        ],
        "马致远": [
            "枯藤老树昏鸦",
        ],
        "曹操": [
            "东临碣石", "神龟虽寿", "对酒当歌", "关东有义士", "北上太行山",
        ],
        "曹植": [
            "白马饰金羁", "八方各异气", "高树多悲风",
        ],
        "屈原": [
            "帝高阳之苗裔兮", "操吴戈兮被犀甲", "帝子降兮北渚", "余幼好此奇服兮", "后皇嘉树",
        ],
        "李之仪": [
            "我住长江头",
        ],
        "蒋捷": [
            "少年听雨歌楼上", "一片春愁待酒浇",
        ],
        "张孝祥": [
            "洞庭青草", "长淮望断", "霜日明霄水蘸空",
        ],
        "晏几道": [
            "梦后楼台高锁", "彩袖殷勤捧玉钟", "醉别西楼醒不记", "东风又作无情计", "留人不住",
        ],
        "贺铸": [
            "凌波不过横塘路", "重过阊门万事非",
        ],
        "林逋": [
            "众芳摇落独暄妍", "吴山青",
        ],
        "唐寅": [
            "桃花坞里桃花庵", "雨打梨花深闭门", "不炼金丹不坐禅", "头上红冠不用裁",
        ],
        "杨慎": [
            "滚滚长江东逝水",
        ],
        "王观": [
            "水是眼波横",
        ],
        "朱淑真": [
            "去年元夜时",
        ],
        "范成大": [
            "梅子金黄杏子肥", "昼出耘田夜绩麻",
        ],
        "杨万里": [
            "毕竟西湖六月中", "篱落疏疏一径深", "一叶渔船两小童", "梅子留酸软齿牙",
        ],
        "宋祁": [
            "东城渐觉风光好",
        ],
        "张先": [
            "水调数声持酒听", "数声鶗鴂", "伤高怀远几时穷", "双蝶绣罗裙",
        ],
        "吴文英": [
            "何处合成愁", "听风听雨过清明", "残寒正欺病酒",
        ],
        "刘克庄": [
            "湛湛长空黑", "何处相逢", "片片蝶衣轻",
        ],
        "谢灵运": [
            "殷忧不能寐", "昏旦变气候",
        ],
        "阮籍": [
            "夜中不能寐",
        ],
        "鲍照": [
            "泻水置平地",
        ],
        "曹雪芹": [
            "花谢花飞花满天", "秋花惨淡秋草黄",
        ],
    }

    # 扁平有序种子表：检索补召回、朝代名篇精选与作者页排序共用同一份依据。
    # 值为 (作者, 知名度顺位)，顺位越小越知名；同时校验作者，避免集句/和诗
    # 借用「国破山河在」「床前明月光」等名篇首句后被误提权。
    _FAMOUS_SEED_RANK: dict[str, tuple[str, int]] = {}
    for _author, _seeds in _FAMOUS_BY_AUTHOR.items():
        for _seed in _seeds:
            _FAMOUS_SEED_RANK.setdefault(_seed, (_author, len(_FAMOUS_SEED_RANK)))
    _FAMOUS_FIRSTLINES = list(_FAMOUS_SEED_RANK)
    _FAMOUS_SEED_LENS = sorted({len(_s) for _s in _FAMOUS_SEED_RANK}, reverse=True)
    _FAMOUS_AUTHOR_ALIASES: dict[str, set[str]] = {
        grp[0]: {fold_key(x) for x in grp} for grp in AUTHOR_ALIAS_GROUPS
    }
    _FAMOUS_RANK_MISS = 10000

    @staticmethod
    def _famous_rank(first: str, author: str = "") -> int:
        """命中该作者公认名篇首句则返回知名度顺位（越小越知名），否则返回 _FAMOUS_RANK_MISS。

        用 fold_key 繁转简归一，修复旧版 normalize 不转繁简导致唐诗名篇全数漏配的问题。
        按种子长度降序试前缀，避免「白日依山尽」这类完整首句被更短前缀抢先命中。
        """
        nf = fold_key(first)
        if not nf:
            return VerseIndex._FAMOUS_RANK_MISS
        na = fold_key(author)
        for n in VerseIndex._FAMOUS_SEED_LENS:
            hit = VerseIndex._FAMOUS_SEED_RANK.get(nf[:n])
            if hit is not None:
                canon, rank = hit
                if not na or na in VerseIndex._FAMOUS_AUTHOR_ALIASES.get(canon, {canon}):
                    return rank
        return VerseIndex._FAMOUS_RANK_MISS

    @staticmethod
    def _fame_key(row) -> tuple:
        """名篇优先排序键（越小越靠前）。

        库内 fame 全为 0，无法按真实名气排。规则分两级：
        1) 命中全网公认名篇首句者按其知名度顺位最优先；
        2) 其余按「规整度」——剔除辑佚残句/空题/带校记缺字的噪文，
           让标题干净、五七言规整句式、完整句靠前。
        只用展示层字段，不改库。
        """
        title = row["title"] or ""
        first = row["content"] or ""
        clean_title_text, _ = split_title(title)
        norm_title = normalize(clean_title_text)
        author = row["author"] if "author" in row.keys() else ""
        famous = VerseIndex._famous_rank(first, author or "")
        p = 0
        # 硬降权：残句标题（单字/辑佚标记）、首句含缺字方框或校记括号
        if norm_title in VerseIndex._FRAGMENT_TITLES or len(norm_title) <= 1:
            p += 1000
        if "□" in first or "■" in first or "（" in first or "[" in first:
            p += 1000
        # 标题噪声：空格、小序、校记
        p += title.count(" ") * 6 + title.count("　") * 6
        if "。" in title or "（" in title or "[" in title:
            p += 12
        # 首句长度：过短(<4)多为残句，过长(>18)多为散文小序
        flen = len(normalize(first))
        if flen < 4:
            p += 200
        elif flen > 18:
            p += 30
        # 完整句（终止标点结尾）优先
        if first and first.rstrip()[-1] in "。！？":
            p -= 3
        # 标题理想长度 2~6 字
        tlen = len(norm_title)
        if tlen < 2:
            p += 8
        elif tlen > 8:
            p += 6
        return (famous, p, tlen, flen, row["poem_id"])

    @staticmethod
    def _dedupe_first_rows(rows) -> dict:
        """按规范化首句去重，返回保留的 {poem_id: row}。

        同一首诗在库里常存多条 poem_id 不同的记录：完整句版、半句版、带小序版，
        首句互为前缀（「大江东去」/「大江东去浪淘尽千古风流人物」）。仅按 poem_id
        去重无效。这里把首句互为前缀的归为一首，保留首句最完整、标题最简洁的一条。
        按首句前 2 字分桶，避免 O(n²) 全量比较；用 2 字而非 4 字，
        让「江南好」与「江南好风景旧曾谙」这类短半句/完整句同桶合并。
        """
        buckets: dict[str, list] = {}
        for r in rows:
            nf = fold_key(r["content"] or "")
            bk = nf[:2] or "_"
            buckets.setdefault(bk, []).append((nf, r))
        kept: dict = {}
        for members in buckets.values():
            def sk(m):
                nf, r = m
                tt, _ = split_title(r["title"] or "")
                return (-len(nf), len(tt), r["poem_id"])
            members.sort(key=sk)
            chosen: list = []
            for nf, r in members:
                if any(nf.startswith(cn) or cn.startswith(nf) for cn, _ in chosen):
                    continue
                chosen.append((nf, r))
                kept[r["poem_id"]] = r
        return kept

    def _poem_repr(self, row, first_row, paragraphs=None) -> dict:
        """把一首诗的首句行转成索引列表项。

        paragraphs 为该诗开头若干行，供前端用与树卡一致的合句规则渲染
        完整语义句（数据源分段粒度不一，单行常是「国破山河在，」这类半句）。
        """
        title, _ = split_title(row["title"])
        return {
            "verse_id": first_row["id"],
            "poem_id": row["poem_id"],
            "dynasty": row["dynasty"],
            "author": row["author"],
            "title": title,
            "first_line": row["content"],
            "first_line_simple": row["content_simple"],
            "paragraphs": paragraphs if paragraphs is not None else [row["content"]],
        }

    # 作者页/朝代页全量排序结果按 (库状态, 作者/朝代) 进程内缓存：
    # 数据静态，重复打开同一作者/朝代页直接命中（0.25s/0.2s → 毫秒级）。
    _AUTHOR_POEMS_CACHE: dict[tuple, tuple[list[dict], list[str], int]] = {}
    _DYNASTY_OVERVIEW_CACHE: dict[tuple, dict] = {}

    def author_poems(self, author: str, offset: int = 0, limit: int = 30) -> dict:
        """某作者全部诗词，名篇优先排序后分页。返回 total + items。

        作者名按繁简 + 字号别名归一：点「陶渊明」能看到「陶潜」的 151 首诗，
        点「王维」同时合并繁体署名的「王維」，不再把同一人拆成几页。
        """
        name = (author or "").strip()
        if not name:
            return {"author": name, "total": 0, "items": []}
        canonical, variants = self.author_variants(name)
        key = (*self._db_key(), canonical)
        cached = VerseIndex._AUTHOR_POEMS_CACHE.get(key)
        if cached is None:
            placeholders = ",".join("?" for _ in variants)
            rows = self.conn.execute(
                f"""SELECT id, poem_id, dynasty, author, title, line_no,
                           content, content_simple
                    FROM verse WHERE author IN ({placeholders}) ORDER BY poem_id, line_no""",
                tuple(variants),
            ).fetchall()
            # 每首诗取开头若干行（line_no 最小）：数据源分段粒度不一，有的首行
            # 就是完整句、有的只是半句（「细草微风岸，」），多取几行让前端按终止
            # 标点合并成完整语义句，与树卡显示规则一致。
            lead_by_poem: dict[str, list[sqlite3.Row]] = {}
            for r in rows:
                bucket = lead_by_poem.setdefault(r["poem_id"], [])
                if len(bucket) < 8:
                    bucket.append(r)
            # 同一首诗的多条记录（整句版/半句版/带小序版）首句互为前缀，按首句去重
            kept = self._dedupe_first_rows([g[0] for g in lead_by_poem.values()])
            groups = [lead_by_poem[pid] for pid in kept]
            ordered = sorted(groups, key=lambda g: self._fame_key(g[0]))
            all_items = [
                self._poem_repr(g[0], g[0], [x["content"] for x in g])
                for g in ordered
            ]
            cached = (all_items, variants, len(ordered))
            if len(VerseIndex._AUTHOR_POEMS_CACHE) >= 16:
                VerseIndex._AUTHOR_POEMS_CACHE.clear()  # 防止大作者长期占内存
            VerseIndex._AUTHOR_POEMS_CACHE[key] = cached
        all_items, variants, total = cached
        return {
            "author": canonical,
            "aliases": variants if canonical != name else [],
            "total": total,
            "items": all_items[offset: offset + limit],
        }

    def _featured_rows(self, dynasty: str, featured_limit: int) -> list[sqlite3.Row]:
        """朝代名篇精选候选：先取教材名句种子，不足再从该朝代诗表补干净短题作品。

        v0.74.0：原先 `WHERE dynasty=? AND line_no=0` 要取回该朝代全部首句
        （宋 30 万行 SQL 1.2s + Python 排序 3.1s）。改为：
        1) 教材名句首句种子按 normalized_simple 前缀索引命中（再按朝代过滤）；
        2) 仍不足时从 poem 表（idx_poem_dynasty）取 600 首短题诗补选。
        """
        picked: list[sqlite3.Row] = []
        seen_firsts: list[str] = []
        per_author: dict[str, int] = {}

        def take(r) -> None:
            nf = fold_key(r["content"] or "")
            if not nf:
                return
            # 首句互为前缀视为同一首，跳过重复版本（繁简双版本也归一）
            if any(nf.startswith(s) or s.startswith(nf) for s in seen_firsts):
                return
            a, _ = self.author_variants(r["author"] or "")
            if per_author.get(a, 0) >= 2:
                return
            picked.append(r)
            seen_firsts.append(nf)
            per_author[a] = per_author.get(a, 0) + 1

        # 1) 教材名篇首句（前缀走 idx_verse_normalized_simple；不把 dynasty 放进
        #    WHERE，否则优化器会改走 idx_verse_dynasty_kind 扫全朝代诗句）
        seed_rows: list[sqlite3.Row] = []
        for seed in self._FAMOUS_FIRSTLINES:
            rows = self.conn.execute(
                "SELECT id, poem_id, dynasty, author, title, line_no, content, content_simple "
                "FROM verse WHERE normalized_simple LIKE ? ESCAPE '\\' LIMIT 120",
                (f"{like_escape(seed)}%",),
            ).fetchall()
            seed_rows.extend(r for r in rows if r["dynasty"] == dynasty)
        seed_rows.sort(key=self._fame_key)
        for r in seed_rows:
            if len(picked) >= featured_limit:
                break
            take(r)

        # 2) 不足则从该朝代 poem 表补选（只读 600 行，不再扫 30 万行 verse）
        if len(picked) < featured_limit:
            candidates: list[dict] = []
            for p in self.conn.execute(
                "SELECT id, dynasty, author, title, paragraphs FROM poem "
                "WHERE dynasty = ? AND length(title_simple) BETWEEN 2 AND 7 LIMIT 600",
                (dynasty,),
            ):
                try:
                    paras = json.loads(p["paragraphs"])
                except (ValueError, TypeError):
                    continue
                first = str(paras[0]) if paras else ""
                if not first:
                    continue
                candidates.append({
                    "poem_id": p["id"],
                    "dynasty": p["dynasty"],
                    "author": p["author"],
                    "title": p["title"],
                    "content": first,
                })
            candidates.sort(key=self._fame_key)
            for c in candidates:
                if len(picked) >= featured_limit:
                    break
                row = self.conn.execute(
                    "SELECT id, poem_id, dynasty, author, title, line_no, content, content_simple "
                    "FROM verse WHERE poem_id = ? ORDER BY line_no LIMIT 1",
                    (c["poem_id"],),
                ).fetchone()
                if row is not None:
                    take(row)
        return picked[:featured_limit]

    def dynasty_overview(self, dynasty: str, featured_limit: int = 24) -> dict:
        """某朝代概览：诗人榜（按作品数）+ 名篇精选 + 总数。"""
        name = (dynasty or "").strip()
        if not name:
            return {"dynasty": name, "total": 0, "poet_count": 0, "poets": [], "featured": []}
        key = (*self._db_key(), name, featured_limit)
        cached = VerseIndex._DYNASTY_OVERVIEW_CACHE.get(key)
        if cached is not None:
            return cached
        total = self.conn.execute(
            "SELECT COUNT(*) FROM poem WHERE dynasty = ?", (name,)
        ).fetchone()[0]
        poet_rows = self.conn.execute(
            """SELECT author, COUNT(*) AS c FROM poem
               WHERE dynasty = ? AND author IS NOT NULL AND author != ''
               GROUP BY author ORDER BY c DESC, author""",
            (name,),
        ).fetchall()
        # 同一人的繁简双署名/字号按规范名合并计数，避免诗人榜出现「王维」「王維」两行
        poet_count: dict[str, int] = {}
        for r in poet_rows:
            canon, _ = self.author_variants(r["author"])
            poet_count[canon] = poet_count.get(canon, 0) + r["c"]
        # 代表诗人：编辑名单优先（按文学史挑人定序，不让高产僧道/佚名/应酬诗淹没大家）；
        # 名单外的碎片朝代回退「按作品数取前 20」，并剔除「不详」「无名氏」这类非人名署名。
        curated = _dynasty_poets.order_for(name)
        if curated:
            poets = []
            for want in curated:
                canon, _ = self.author_variants(want)
                c = poet_count.get(canon)
                if c:
                    poets.append({"author": canon, "count": c})
            poets_order = "curated"
        else:
            poets = [
                {"author": a, "count": c}
                for a, c in sorted(poet_count.items(), key=lambda x: (-x[1], x[0]))
                if _dynasty_poets.is_person(a)
            ][:20]
            poets_order = "count"
        # 名篇精选：与作者页共用 _fame_key 规整度排序（剔除残句/校记噪文），
        # 按诗人去重（每位诗人最多 2 首，避免一家独占）。
        featured_rows = self._featured_rows(name, featured_limit)
        # 名篇精选同样补上开头若干行，供前端合句（与作者页、树卡一致）
        pids = [r["poem_id"] for r in featured_rows]
        lead_map: dict[str, list[str]] = {}
        if pids:
            marks = ",".join("?" for _ in pids)
            for lr in self.conn.execute(
                f"""SELECT poem_id, content FROM verse
                    WHERE poem_id IN ({marks}) ORDER BY poem_id, line_no""",
                pids,
            ):
                bucket = lead_map.setdefault(lr["poem_id"], [])
                if len(bucket) < 8:
                    bucket.append(lr["content"])
        featured = [
            self._poem_repr(r, r, lead_map.get(r["poem_id"]) or [r["content"]])
            for r in featured_rows
        ]
        result = {
            "dynasty": name,
            "total": total,
            "poet_count": len(poet_rows),
            "poets": poets,
            "poets_order": poets_order,
            "featured": featured,
        }
        if len(VerseIndex._DYNASTY_OVERVIEW_CACHE) >= 32:
            VerseIndex._DYNASTY_OVERVIEW_CACHE.clear()
        VerseIndex._DYNASTY_OVERVIEW_CACHE[key] = result
        return result

    def associate(self, text: str, tags: list[str], limit: int = 6) -> list[dict]:
        """意念匹配：一段白话（未含诗句）按意象标签联想到诗。

        只用规范化后的意象标签（来自词典）作查询，走 exact/prefix/contains
        三条索引路径，**不跑 FTS5 全文与异文模糊**——后者在近千万句库上对
        常见短词需 0.5–1s/次，叠加会到数十秒。意象标签通常是常见字
        （月/酒/春/思乡），contains 命中早、LIMIT 短路，整体保持毫秒级。
        返回项带 `reason`（命中的意象），供前端解释「为什么想到这首」。
        """
        if not tags:
            return []
        limit = max(1, min(limit, 12))
        words = [tag for tag in dict.fromkeys(tags) if tag][:4]

        scored: dict[str, dict] = {}
        # v0.74.0：优先在推荐句池 verse_pick（名家句，147k 行）里联想，
        # contains 前缀通配扫描从 992 万行降到 15 万行（毫秒级），且结果更像名句；
        # 无该池的小库/夹具退回 verse 表。
        table = self._pick_table or "verse"
        # 单字意象（月/酒/春）exact 会命中「月，」一类残句，跳过 exact，
        # 只用 prefix + contains，并在排序时优先常见名句长度（8–20 字）。
        use_exact = all(len(tag) >= 2 for tag in words)
        for priority, word in enumerate(words):
            q = self._prepare(word)
            if not q:
                continue
            esc = like_escape(q)
            paths = []
            if use_exact:
                paths.append(("normalized_simple = ?", (q,), 1000))
            paths += [
                ("normalized_simple LIKE ? ESCAPE '\\'", (f"{esc}%",), 900),
                ("normalized_simple LIKE ? ESCAPE '\\'", (f"%{esc}%",), 800),
            ]
            for condition, params, base in paths:
                for row in self._rows(condition, params, limit * 5, table):
                    vid = row["id"]
                    length = len(row["normalized_simple"] or "")
                    if length < 6 or length > 24:  # 过滤残句与超长乱句
                        continue
                    if vid in scored:
                        continue
                    # 意象越靠前、句子越接近五/七言、作者越名家，得分越高
                    author_rank = self._AUTHOR_RANK.get(row["author"], 50)
                    score = base - priority * 10 - abs(length - 12) + author_rank
                    scored[vid] = {
                        "verse_id": row["id"],
                        "poem_id": row["poem_id"],
                        "dynasty": row["dynasty"],
                        "author": row["author"],
                        "title": clean_title(row["title"]),
                        "line_no": row["line_no"],
                        "content": _variants.correct(row["content"], row["poem_id"]),
                        "content_simple": _variants.correct(row["content_simple"], row["poem_id"]),
                        "fame": row["fame"] or 0.0,
                        "score": score,
                        "match": "imagery",
                        "reason": word,
                    }
                if len(scored) >= limit * 4:
                    break
            if len(scored) >= limit * 4:
                break

        items = sorted(
            scored.values(),
            key=lambda r: (-r["score"], -(r["fame"] or 0.0), r["verse_id"]),
        )
        return items[:limit]

    def get_poem(self, poem_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM poem WHERE id = ?", (poem_id,)).fetchone()
        if not row:
            return None
        return {
            "poem_id": row["id"],
            "dynasty": row["dynasty"],
            "kind": row["kind"],
            "author": row["author"],
            "title": clean_title(row["title"]),
            "author_simple": row["author_simple"],
            "title_simple": clean_title(row["title_simple"]),
            "paragraphs": _variants.correct_lines(json.loads(row["paragraphs"]), row["id"]),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="诗句检索（含异文近似匹配）")
    parser.add_argument("query", help="诗句、片段或诗名")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 路径")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--no-fuzzy", action="store_true", help="关闭近似匹配")
    parser.add_argument("--full", action="store_true", help="显示整首诗")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    index = VerseIndex(args.db)
    try:
        results = index.search(args.query, limit=args.limit, fuzzy=not args.no_fuzzy)
        if args.json:
            for item in results:
                item["poem"] = index.get_poem(item["poem_id"])
            print(json.dumps(results, ensure_ascii=False, indent=2))
            return 0 if results else 1

        if not results:
            print("未找到匹配诗句。")
            return 1

        labels = {"exact": "精确", "prefix": "前缀", "contains": "包含",
                  "variant": "近似", "poem": "诗名", "title": "诗名",
                  "author": "作者", "dynasty": "朝代", "fulltext": "全诗"}
        for i, item in enumerate(results, 1):
            print(f"{i}. [{labels[item['match']]}] {item['author']}《{item['title']}》· {item['dynasty']}")
            print(f"   {item['content']}")
            if args.full:
                poem = index.get_poem(item["poem_id"])
                if poem:
                    for line in poem["paragraphs"]:
                        print(f"     {line}")
            print(f"   poem_id={item['poem_id']}")
        return 0
    finally:
        index.close()


if __name__ == "__main__":
    sys.exit(main())
