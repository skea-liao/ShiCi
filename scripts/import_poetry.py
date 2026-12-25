#!/usr/bin/env python3
"""把 chinese-poetry 导入为本地 SQLite 诗句索引。

用法:
    python3 scripts/import_poetry.py \
        --source /tmp/chinese-poetry \
        --out data/poetry.db \
        --sets tang,ci

数据源缺失时会自动做一次稀疏克隆，只拉取需要的目录。
数据库文件默认放在 data/ 下，已被 .gitignore 排除，不进入仓库。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sqlite3
import subprocess
import sys
import unicodedata
from pathlib import Path

try:
    from opencc import OpenCC
except ImportError:  # 允许在未安装 opencc 时仅导入原文
    OpenCC = None

REPO_URL = "https://github.com/chinese-poetry/chinese-poetry.git"
DEFAULT_SOURCE = Path.home() / ".cache" / "shici" / "chinese-poetry"

# key: (目录, 文件模式, kind, dynasty)
SETS = {
    "tang": ("全唐诗", "poet.tang.*.json", "shi", "唐"),
    "song": ("全唐诗", "poet.song.*.json", "shi", "宋"),
    "ci": ("宋词", "ci.song.*.json", "ci", "宋"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS poem (
    id          TEXT PRIMARY KEY,
    dynasty     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    author      TEXT NOT NULL,
    title       TEXT NOT NULL,
    rhythmic    TEXT NOT NULL DEFAULT '',
    paragraphs  TEXT NOT NULL,
    source_id   TEXT NOT NULL DEFAULT '',
    author_simple TEXT NOT NULL DEFAULT '',
    title_simple  TEXT NOT NULL DEFAULT '',
    fame          REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS verse (
    id          TEXT PRIMARY KEY,
    poem_id     TEXT NOT NULL,
    dynasty     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    author      TEXT NOT NULL,
    title       TEXT NOT NULL,
    line_no     INTEGER NOT NULL,
    content     TEXT NOT NULL,
    normalized  TEXT NOT NULL,
    char_len    INTEGER NOT NULL,
    content_simple    TEXT NOT NULL DEFAULT '',
    normalized_simple TEXT NOT NULL DEFAULT '',
    fame              REAL NOT NULL DEFAULT 0
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_verse_normalized ON verse(normalized);
CREATE INDEX IF NOT EXISTS idx_verse_normalized_simple ON verse(normalized_simple);
CREATE INDEX IF NOT EXISTS idx_verse_poem ON verse(poem_id);
CREATE INDEX IF NOT EXISTS idx_verse_author ON verse(author);
CREATE INDEX IF NOT EXISTS idx_verse_title ON verse(title);
CREATE INDEX IF NOT EXISTS idx_verse_dynasty_kind ON verse(dynasty, kind);
CREATE INDEX IF NOT EXISTS idx_poem_author ON poem(author);
CREATE INDEX IF NOT EXISTS idx_poem_author_simple ON poem(author_simple);
CREATE INDEX IF NOT EXISTS idx_poem_title_simple ON poem(title_simple);
CREATE INDEX IF NOT EXISTS idx_poem_dynasty ON poem(dynasty);
"""

PUNCT = re.compile(r"[\s\u3000]")
KEEP = re.compile(r"[^\w\u4e00-\u9fff]", re.UNICODE)


def normalize(text: str) -> str:
    """去掉空白与标点，只保留文字和字母数字，用于检索与去重。"""
    text = unicodedata.normalize("NFKC", text)
    text = PUNCT.sub("", text)
    return KEEP.sub("", text)


def stable_id(*parts: object) -> str:
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def rank_path_for(path: Path) -> Path:
    """把诗词文件映射到 rank 目录下按索引对齐的知名度文件。"""
    stem = path.stem  # 例如 poet.tang.0
    prefix, _, num = stem.rpartition(".")
    rank_name = f"{prefix}.rank.{num}.json"
    sub = "poet" if path.parent.name == "全唐诗" else "ci"
    return path.parent.parent / "rank" / sub / rank_name


def load_ranks(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    try:
        with path.open(encoding="utf-8-sig") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def fame_of(rank: dict | None) -> float:
    """把各搜索引擎结果数取对数后求和，避免大数值碾压。"""
    if not rank:
        return 0.0
    total = 0.0
    for key in ("baidu", "so360", "google", "bing", "bing_en"):
        try:
            value = int(rank.get(key) or 0)
        except (TypeError, ValueError):
            value = 0
        total += math.log10(1 + max(value, 0))
    return round(total, 3)


def ensure_source(source: Path) -> None:
    if (source / "全唐诗").is_dir() or (source / "宋词").is_dir():
        return
    print(f"[source] 未找到数据源，开始稀疏克隆到 {source}")
    source.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
         REPO_URL, str(source)],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(source), "sparse-checkout", "set", "全唐诗", "宋词"],
        check=True,
    )


def iter_files(source: Path, sets: list[str]) -> list[tuple[Path, str, str, str]]:
    jobs: list[tuple[Path, str, str, str]] = []
    for key in sets:
        folder, pattern, kind, dynasty = SETS[key]
        base = source / folder
        if not base.is_dir():
            print(f"[warn] 目录不存在，跳过: {base}")
            continue
        files = sorted(base.glob(pattern))
        if not files:
            print(f"[warn] 未匹配到文件: {base / pattern}")
        jobs.extend((f, kind, dynasty, key) for f in files)
    return jobs


def load_poems(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig") as fh:
        data = json.load(fh)
    return data if isinstance(data, list) else []


def main() -> int:
    parser = argparse.ArgumentParser(description="导入 chinese-poetry 到 SQLite")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE), help="数据源目录")
    parser.add_argument("--out", default="data/poetry.db", help="输出 SQLite 路径")
    parser.add_argument("--sets", default="tang,ci", help="导入集合: tang,song,ci")
    parser.add_argument("--max-files", type=int, default=0, help="每个集合最多处理文件数，0 为不限")
    args = parser.parse_args()

    source = Path(args.source).expanduser()
    out = Path(args.out)
    sets = [s.strip() for s in args.sets.split(",") if s.strip()]
    unknown = [s for s in sets if s not in SETS]
    if unknown:
        print(f"[error] 未知集合: {unknown}，可选: {list(SETS)}")
        return 1

    ensure_source(source)

    jobs = iter_files(source, sets)
    if args.max_files > 0:
        kept, seen = [], {}
        for job in jobs:
            n = seen.get(job[3], 0)
            if n < args.max_files:
                kept.append(job)
                seen[job[3]] = n + 1
        jobs = kept
    if not jobs:
        print("[error] 没有可导入的文件")
        return 1

    out.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(out)
    conn.executescript(SCHEMA)
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")

    poem_rows: list[tuple] = []
    verse_rows: list[tuple] = []
    total_poems = total_verses = 0
    seen_poem_ids: set[str] = set()
    t2s = OpenCC("t2s") if OpenCC else None
    if t2s is None:
        print("[warn] 未安装 opencc，简体检索字段将为空；pip install opencc-python-reimplemented")

    for idx, (path, kind, dynasty, key) in enumerate(jobs, 1):
        try:
            items = load_poems(path)
        except Exception as exc:  # 单个文件坏了不影响整体
            print(f"[warn] 解析失败 {path.name}: {exc}")
            continue

        local_poems = local_verses = 0
        ranks = load_ranks(rank_path_for(path))
        for item_index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            author = str(item.get("author") or "").strip()
            title = str(item.get("title") or item.get("rhythmic") or "").strip()
            rhythmic = str(item.get("rhythmic") or "").strip()
            paragraphs = item.get("paragraphs") or []
            if isinstance(paragraphs, str):
                paragraphs = [paragraphs]
            if not isinstance(paragraphs, list):
                continue
            fame = fame_of(ranks[item_index]) if item_index < len(ranks) else 0.0

            poem_id = str(item.get("id") or "").strip()
            if not poem_id:
                poem_id = stable_id(dynasty, kind, author, title, json.dumps(paragraphs, ensure_ascii=False))
            if poem_id in seen_poem_ids:
                continue

            poem_rows.append((
                poem_id, dynasty, kind, author, title, rhythmic,
                json.dumps(paragraphs, ensure_ascii=False), str(item.get("id") or ""),
                t2s.convert(author) if t2s else "",
                t2s.convert(title) if t2s else "",
                fame,
            ))
            seen_poem_ids.add(poem_id)
            local_poems += 1

            for line_no, line in enumerate(paragraphs):
                content = str(line).strip()
                norm = normalize(content)
                if not norm:
                    continue
                content_simple = t2s.convert(content) if t2s else ""
                verse_rows.append((
                    stable_id(dynasty, author, title, line_no, norm),
                    poem_id, dynasty, kind, author, title, line_no,
                    content, norm, len(norm),
                    content_simple, normalize(content_simple) if content_simple else "",
                    fame,
                ))
                local_verses += 1

        total_poems += local_poems
        total_verses += local_verses
        print(f"[{idx}/{len(jobs)}] {path.name}: +{local_poems} 首 / +{local_verses} 句")

        if len(poem_rows) >= 5000 or len(verse_rows) >= 50000:
            conn.executemany(
                "INSERT OR IGNORE INTO poem VALUES (?,?,?,?,?,?,?,?,?,?,?)", poem_rows)
            conn.executemany(
                "INSERT OR IGNORE INTO verse VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", verse_rows)
            conn.commit()
            poem_rows.clear()
            verse_rows.clear()

    if poem_rows or verse_rows:
        conn.executemany(
            "INSERT OR IGNORE INTO poem VALUES (?,?,?,?,?,?,?,?,?,?,?)", poem_rows)
        conn.executemany(
            "INSERT OR IGNORE INTO verse VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", verse_rows)
        conn.commit()

    print("[index] 建立索引…")
    conn.executescript(INDEXES)
    conn.commit()

    cur = conn.execute("SELECT COUNT(*) FROM poem")
    poem_count = cur.fetchone()[0]
    cur = conn.execute("SELECT COUNT(*) FROM verse")
    verse_count = cur.fetchone()[0]
    print(f"[done] 本次处理 {total_poems} 首 / {total_verses} 句")
    print(f"[done] 数据库累计 {poem_count} 首 / {verse_count} 句 -> {out}")

    cur = conn.execute(
        "SELECT dynasty, kind, COUNT(*) FROM poem GROUP BY dynasty, kind ORDER BY COUNT(*) DESC")
    for dynasty, kind, count in cur:
        print(f"  - {dynasty} {kind}: {count} 首")

    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
