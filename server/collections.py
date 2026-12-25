"""诗单（Collection）：一份具名诗词集合，同时承担「订阅」与「打卡挑战」。

设计要点：
- 一份诗单 = 一组 poem_id（配代表 verse_id 与段落），成员按繁简归一的
  诗文开头指纹 fold_key("".join(paragraphs))[:14] 与「我遇到的诗」对齐，
  写评论牵涉到某首诗即自动点亮进度，不增加任何额外动作。
- 订阅某份诗单 → 诗库「我的订阅」从这份诗单取诗喂给我；
  同一份诗单 → 「打卡挑战」显示 已遇 N / 共 M，还差多少。
- 只读原始库；成员解析走 (author, normalized_simple LIKE 'anchor%') 索引，
  结果按诗单定义签名缓存在 <db>.collections.json，不写回 poetry.db。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from server.clues import _poem_paragraphs, clean_title
from scripts.poetry_search import AUTHOR_ALIAS_GROUPS, fold_key, like_escape


# ── 诗单目录 ────────────────────────────────────────────────────────────
# 每条诗单：id / name / group / desc / picks[(author, 首句锚点)]。
# picks 是通行选本/教材里最有代表性的篇目首句片段，按作者精确 + 首句前缀走索引。
# 分母 = 实际匹配到的诗数（如实标注「精选 X 首」，不虚构 300 的整数）。

COLLECTION_DATA = Path(__file__).with_name("collections_data.json")
COLLECTION_DEFS: list[dict] = json.loads(COLLECTION_DATA.read_text(encoding="utf-8"))

# 可一键挑战的作者（动态取该作者名篇前 N 首；全集太大的取规整名篇，曹操这类小全集全覆盖）。
FEATURED_AUTHORS = [
    "苏轼", "李白", "杜甫", "白居易", "王维", "辛弃疾", "李清照", "陆游",
    "曹操", "屈原", "陶渊明", "李商隐", "杜牧", "柳永", "岳飞", "文天祥",
    "王安石", "欧阳修", "王昌龄", "刘禹锡", "张养浩", "马致远", "唐寅",
]


def _display_name(col: dict) -> str:
    return col["name"]


def collection_info(col_id: str) -> dict | None:
    """id -> 定义；author:<名> 形式动态生成作者诗单。"""
    for c in COLLECTION_DEFS:
        if c["id"] == col_id:
            return c
    if col_id.startswith("author:"):
        name = col_id[len("author:"):].strip()
        if name:
            return {"id": col_id, "name": f"{name}诗词",
                    "group": "作者专题", "desc": f"{name} · 名篇打卡", "picks": [], "author": name}
    return None


def _member_fingerprint(paragraphs: list[str]) -> str:
    return fold_key("".join(paragraphs))[:14]


_OPENCC_CACHE: dict[str, object] = {}
_AUTHOR_ALIAS_INDEX = {
    name: group for group in AUTHOR_ALIAS_GROUPS for name in group
}


def _author_variants(name: str) -> list[str]:
    """库内作者名繁简并存、名号并存（陶渊明/陶潜），查索引时把常见写法都带上。

    OpenCC 实例构造约 40ms/次，按转换方向缓存复用，避免每个锚点重复加载词典。
    """
    from scripts.poetry_search import OpenCC

    base_names = _AUTHOR_ALIAS_INDEX.get(name, (name,))
    out = list(dict.fromkeys(base_names))
    if OpenCC:
        for conv in ("s2t", "t2s"):
            cc = _OPENCC_CACHE.get(conv)
            if cc is None:
                cc = OpenCC(conv)
                _OPENCC_CACHE[conv] = cc
            for alias in base_names:
                v = cc.convert(alias)
                if v and v not in out:
                    out.append(v)
    return out


def _resolve_def(conn: sqlite3.Connection, col: dict, author_limit: int = 60) -> list[dict]:
    """把一份诗单定义解析成成员列表（verse_id + poem_id + 段落 + 指纹）。"""
    from scripts.poetry_search import VerseIndex, like_escape

    out: list[dict] = []
    seen_poems: set[str] = set()
    seen_fp: set[str] = set()
    author_variants_cache: dict[str, list[str]] = {}

    def variants(name: str) -> list[str]:
        if name not in author_variants_cache:
            author_variants_cache[name] = _author_variants(name)
        return author_variants_cache[name]

    def absorb(row) -> None:
        pid = row["poem_id"]
        if pid in seen_poems:
            return
        paras = _poem_paragraphs(conn, pid)
        fp = _member_fingerprint(paras)
        if not fp or fp in seen_fp:
            return
        seen_poems.add(pid)
        seen_fp.add(fp)
        out.append({
            "verse_id": row["id"],
            "poem_id": pid,
            "dynasty": row["dynasty"],
            "author": row["author"],
            "title": clean_title(row["title"]) if row["title"] else "",
            "content": row["content"],
            "paragraphs": paras,
            "fp": fp,
        })

    for author, anchor in col.get("picks", []):
        esc = like_escape(anchor)
        if author:
            vs = variants(author)
            ph = ",".join("?" for _ in vs)
            sql = (f"SELECT id, poem_id, dynasty, author, title, content FROM verse "
                   f"WHERE author IN ({ph}) AND normalized_simple LIKE ? ESCAPE '\\' "
                   f"ORDER BY (normalized_simple = ?) DESC, line_no, id LIMIT 1")
            params = (*vs, f"{esc}%", anchor)
        else:
            # 空作者：元曲等作者名写法纷杂，按首句锚点直接定位名篇
            sql = ("SELECT id, poem_id, dynasty, author, title, content FROM verse "
                   f"WHERE normalized_simple LIKE ? ESCAPE '\\' "
                   f"ORDER BY (normalized_simple = ?) DESC, line_no, id LIMIT 1")
            params = (f"{esc}%", anchor)
        row = conn.execute(sql, params).fetchone()
        # 锚点落空即跳过，不回退到该作者首句（否则会塞进无关冷僻诗）
        if row:
            absorb(row)

    # 作者诗单：按规整度（_fame_key 启发式）取该作者名篇前 N 首。
    if col.get("author"):
        vs = variants(col["author"])
        ph = ",".join("?" for _ in vs)
        rows = conn.execute(
            f"SELECT id, poem_id, dynasty, author, title, content, normalized_simple "
            f"FROM verse WHERE author IN ({ph}) ORDER BY line_no, id",
            tuple(vs),
        ).fetchall()
        rows.sort(key=lambda r: (VerseIndex._fame_key(r), r["id"]))
        for row in rows:
            absorb(row)
            if len(out) >= author_limit:
                break
    return out


def _cache_path(db_path: str) -> str:
    return f"{db_path}.collections.json"


def _cache_sig() -> str:
    """诗单成员缓存签名：仅取决于诗单定义与推荐作者，不看 db mtime。

    用户写树、发评论、打卡等高频业务写入都会更新 poetry.db 的 mtime，但不会
    改动 poem/verse 表；旧版按 mtime 失效会让每次写入后首次进「打卡挑战」都
    重跑 ~5s 的 247 个锚点解析，页面一直转圈。定义变更时签名自动变；若日后
    重建诗词库，删掉 <db>.collections.json 即可强制刷新。
    """
    h = hashlib.sha256()
    h.update(COLLECTION_DATA.read_bytes())
    h.update("|".join(FEATURED_AUTHORS).encode("utf-8"))
    return h.hexdigest()[:16]


def load_collections(conn: sqlite3.Connection, db_path: str,
                     ids: list[str] | None = None) -> dict[str, list[dict]]:
    """按需解析指定诗单成员，按定义签名缓存在 <db>.collections.json。

    只解析本次请求的 ids（缺省为预置目录 + 推荐作者），逐份增量落盘，
    避免冷启动一次性解析全部诗单拖慢首屏。
    """
    import threading

    cache = _cache_path(db_path)
    sig = _cache_sig()
    if ids is None:
        ids = [c["id"] for c in COLLECTION_DEFS] + [
            f"author:{a}" for a in FEATURED_AUTHORS
        ]

    lock = getattr(load_collections, "_lock", None)
    if lock is None:
        lock = threading.Lock()
        load_collections._lock = lock

    with lock:
        try:
            raw = json.loads(Path(cache).read_text(encoding="utf-8"))
            if raw.get("sig") != sig:
                raw = {"sig": sig, "data": {}}
        except (OSError, ValueError):
            raw = {"sig": sig, "data": {}}
        data: dict[str, list[dict]] = raw.setdefault("data", {})
        dirty = False
        for cid in ids:
            if cid in data:
                continue
            col = collection_info(cid)
            if not col:
                continue
            data[cid] = _resolve_def(conn, col)
            dirty = True
        if dirty:
            try:
                Path(cache).write_text(
                    json.dumps({"sig": sig, "data": data}, ensure_ascii=False),
                    encoding="utf-8",
                )
            except OSError:
                pass
        return {cid: data.get(cid, []) for cid in ids}


def my_encounter_fps(conn: sqlite3.Connection, user_id: str) -> set[str]:
    """「我遇到的诗」的指纹集合：写评论牵涉到的每首诗（繁简归一）。"""
    rows = conn.execute(
        "SELECT anchor_verse_id, verse_links FROM node "
        "WHERE author_id = ? AND status != 'deleted'",
        (user_id,),
    ).fetchall()
    poem_ids: set[str] = set()
    for row in rows:
        vid = row["anchor_verse_id"]
        if vid:
            p = conn.execute("SELECT poem_id FROM verse WHERE id = ?", (vid,)).fetchone()
            if p:
                poem_ids.add(p["poem_id"])
        try:
            links = json.loads(row["verse_links"] or "[]")
        except (ValueError, TypeError):
            links = []
        if isinstance(links, list):
            for link in links:
                if isinstance(link, dict) and link.get("poem_id"):
                    poem_ids.add(link["poem_id"])
    fps: set[str] = set()
    for pid in poem_ids:
        paras = _poem_paragraphs(conn, pid)
        fp = _member_fingerprint(paras)
        if fp:
            fps.add(fp)
    return fps


def challenge_overview(conn: sqlite3.Connection, user_id: str, db_path: str,
                       subscriptions: list[dict]) -> dict:
    """一次返回订阅项与挑战进度（同一套诗单）。"""
    # 已订阅：poet -> author:<名>；collection -> 原 id；imagery 保留兼容但不作挑战
    sub_ids: list[str] = []
    for s in subscriptions:
        kind, value = s.get("kind"), s.get("value")
        cid = f"author:{value}" if kind == "poet" else (value if kind == "collection" else "")
        if cid and cid not in sub_ids:
            sub_ids.append(cid)
    # 只解析「已订阅 + 预置目录」，不解析全部推荐作者，控制冷启动
    need = list(dict.fromkeys(sub_ids + [c["id"] for c in COLLECTION_DEFS]))
    all_cols = load_collections(conn, db_path, need)
    enc = my_encounter_fps(conn, user_id)

    def pack(cid: str) -> dict | None:
        col = collection_info(cid)
        members = all_cols.get(cid)
        if not col or not members:
            return None
        done = sum(1 for m in members if m["fp"] in enc)
        return {
            "id": cid,
            "name": col["name"],
            "group": col["group"],
            "desc": col["desc"],
            "total": len(members),
            "done": done,
            "remaining": len(members) - done,
            "subscribed": cid in sub_ids,
            "sample": [
                {"verse_id": m["verse_id"], "title": m["title"],
                 "author": m["author"], "content": m["content"],
                 "paragraphs": m["paragraphs"], "fp": m["fp"]}
                for m in members[:3]
            ],
        }

    subscribed = [x for cid in sub_ids if (x := pack(cid))]
    # 推荐挑战：预置诗单里未订阅的 + 推荐作者诗单（按已遇进度降序）
    catalog_ids = [c["id"] for c in COLLECTION_DEFS
                   if c["id"] not in sub_ids] + [
        f"author:{a}" for a in FEATURED_AUTHORS if f"author:{a}" not in sub_ids
    ]
    catalog = [x for cid in catalog_ids if (x := pack(cid))]
    catalog.sort(key=lambda x: (-x["done"] / max(1, x["total"]), -x["done"]))
    return {"subscribed": subscribed, "catalog": catalog}


def collection_poems(conn: sqlite3.Connection, db_path: str, col_id: str,
                     user_id: str = "") -> dict | None:
    """取一份诗单的全部诗词，附是否点亮，供订阅流与挑战详情共用。"""
    col = collection_info(col_id)
    if not col:
        return None
    data = load_collections(conn, db_path, [col_id])
    members = data.get(col_id) or _resolve_def(conn, col)
    enc = my_encounter_fps(conn, user_id) if user_id else set()
    items = [
        {
            "verse_id": m["verse_id"], "poem_id": m["poem_id"],
            "dynasty": m["dynasty"], "author": m["author"],
            "title": m["title"], "content": m["content"],
            "paragraphs": m["paragraphs"], "done": m["fp"] in enc,
        }
        for m in members
    ]
    done = sum(1 for it in items if it["done"])
    return {
        "id": col_id, "name": col["name"], "group": col["group"],
        "desc": col["desc"], "total": len(items), "done": done,
        "remaining": len(items) - done, "items": items,
    }
