#!/usr/bin/env python3
"""统一诗词导入引擎：把外部数据集导入到 ShiCi 的 SQLite 库。

支持三种输入：
  1) --builtin werneror  —— 从 GitHub 拉取 Werneror/Poetry（85 万首，简体，含近现代/毛泽东）
  2) --file poems.csv     —— 自定义 CSV（列：题目,朝代,作者,内容）
  3) --file poems.json    —— 自定义 JSON（数组，每项含 title/dynasty/author/content）

设计要点（保证不冲突、不重复、不动已有数据）：
  - 复用 import_poetry 的 normalize / stable_id / SCHEMA / INDEXES，verse_id 算法完全一致；
  - 统一用 OpenCC 转简体，生成 content_simple / normalized_simple；
  - INSERT OR IGNORE 按主键追加：已存在的 id 自动跳过，已建树的 anchor 引用不受影响；
  - 内容按中文句读切成句（paragraphs），与现库 verse 粒度一致。

用法:
    python3 scripts/import_poems.py --builtin werneror --out data/poetry.db
    python3 scripts/import_poems.py --file my_poems.csv --out data/poetry.db
    python3 scripts/import_poems.py --file mao.json --dynasty 近现代 --out data/poetry.db
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from scripts import import_poetry as base  # 复用同库的算法与 schema

try:
    from opencc import OpenCC
except ImportError:
    OpenCC = None

WERNEROR_REPO = "https://github.com/Werneror/poetry.git"
WERNEROR_CACHE = Path.home() / ".cache" / "shici" / "werneror-poetry"

# 中文句读：句末/句内停顿都作为切句点，保留标点在句尾
SENT_SPLIT = re.compile(r"(?<=[。！？；，、])")


def ensure_werneror(dest: Path) -> None:
    """稀疏拉取 Werneror/Poetry 的 CSV 到缓存目录。"""
    csvs = list(dest.glob("*.csv"))
    if csvs:
        print(f"[source] 使用已缓存的 Werneror 数据: {dest}（{len(csvs)} 个 CSV）")
        return
    print(f"[source] 拉取 Werneror/Poetry 到 {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
         WERNEROR_REPO, str(dest)], check=True,
    )
    subprocess.run(["git", "-C", str(dest), "sparse-checkout", "disable"], check=True)


def split_paragraphs(content: str) -> list[str]:
    """把整首内容按中文句读切成句子列表。"""
    content = (content or "").strip()
    if not content:
        return []
    # 先按换行，再按中文标点切；去掉空片段
    parts: list[str] = []
    for line in content.splitlines():
        for seg in SENT_SPLIT.split(line):
            seg = seg.strip()
            if seg:
                parts.append(seg)
    return parts or [content]


def iter_builtin_werneror(dest: Path, only: list[str] | None = None):
    """产出 (题目, 朝代, 作者, 内容) 四元组。"""
    for path in sorted(dest.glob("*.csv")):
        dynasty_hint = path.stem
        # 文件名如 唐 / 宋_1 / 近现代 —— 去掉 _数字 后缀
        dynasty_hint = re.sub(r"_\d+$", "", dynasty_hint)
        if only and dynasty_hint not in only:
            continue
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            next(reader, None)  # 跳过表头
            for row in reader:
                if len(row) < 4:
                    continue
                yield row[0].strip(), (row[1].strip() or dynasty_hint), row[2].strip(), row[3].strip()


def iter_file(path: Path, default_dynasty: str):
    """读取自定义 CSV/JSON，统一产出 (题目, 朝代, 作者, 内容)。"""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                title = (row.get("题目") or row.get("title") or "").strip()
                dynasty = (row.get("朝代") or row.get("dynasty") or default_dynasty).strip()
                author = (row.get("作者") or row.get("author") or "").strip()
                content = (row.get("内容") or row.get("content") or "").strip()
                if title or content:
                    yield title, dynasty, author, content
    elif suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            data = data.get("items") or data.get("poems") or []
        for item in data:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or item.get("题目") or "").strip()
            dynasty = str(item.get("dynasty") or item.get("朝代") or default_dynasty).strip()
            author = str(item.get("author") or item.get("作者") or "").strip()
            content = str(item.get("content") or item.get("内容") or "").strip()
            if title or content:
                yield title, dynasty, author, content
    else:
        raise ValueError(f"不支持的文件格式: {suffix}（仅 .csv / .json）")


def import_rows(rows, out: Path, kind: str = "shi", fame: float = 0.0) -> dict:
    """把四元组行导入数据库，返回统计。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(out)
    conn.executescript(base.SCHEMA)
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")

    t2s = OpenCC("t2s") if OpenCC else None
    poem_rows: list[tuple] = []
    verse_rows: list[tuple] = []
    added_poems = added_verses = 0
    seen_poem_ids: set[str] = set()

    def flush() -> None:
        nonlocal poem_rows, verse_rows
        if poem_rows:
            conn.executemany("INSERT OR IGNORE INTO poem VALUES (?,?,?,?,?,?,?,?,?,?,?)", poem_rows)
        if verse_rows:
            conn.executemany("INSERT OR IGNORE INTO verse VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", verse_rows)
        conn.commit()
        poem_rows.clear()
        verse_rows.clear()

    for title, dynasty, author, content in rows:
        paragraphs = split_paragraphs(content)
        if not paragraphs:
            continue
        author_simple = t2s.convert(author) if t2s else ""
        title_simple = t2s.convert(title) if t2s else ""

        # poem_id 用内容指纹：与 import_poetry 的 stable_id 规则一致（无源 id 时）
        poem_id = base.stable_id(dynasty, kind, author, title, json.dumps(paragraphs, ensure_ascii=False))
        if poem_id in seen_poem_ids:
            continue
        seen_poem_ids.add(poem_id)

        poem_rows.append((
            poem_id, dynasty, kind, author, title, "",
            json.dumps(paragraphs, ensure_ascii=False), "",
            author_simple, title_simple, fame,
        ))
        added_poems += 1

        for line_no, line in enumerate(paragraphs):
            norm = base.normalize(line)
            if not norm:
                continue
            content_simple = t2s.convert(line) if t2s else ""
            verse_rows.append((
                base.stable_id(dynasty, author, title, line_no, norm),
                poem_id, dynasty, kind, author, title, line_no,
                line, norm, len(norm),
                content_simple, base.normalize(content_simple) if content_simple else "",
                fame,
            ))
            added_verses += 1

        if len(poem_rows) >= 4000 or len(verse_rows) >= 40000:
            flush()

    flush()
    conn.executescript(base.INDEXES)
    conn.commit()
    total_poems = conn.execute("SELECT COUNT(*) FROM poem").fetchone()[0]
    total_verses = conn.execute("SELECT COUNT(*) FROM verse").fetchone()[0]
    conn.close()
    return {
        "submitted_poems": added_poems,
        "submitted_verses": added_verses,
        "total_poems": total_poems,
        "total_verses": total_verses,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="统一诗词导入引擎")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--builtin", choices=["werneror"], help="内置数据源")
    src.add_argument("--file", help="自定义 CSV/JSON 文件")
    parser.add_argument("--out", default="data/poetry.db", help="目标 SQLite 路径")
    parser.add_argument("--dynasty", default="", help="CSV 缺少朝代列时的默认值")
    parser.add_argument("--only", default="", help="仅导入指定朝代（逗号分隔，内置源用）")
    parser.add_argument("--kind", default="shi", help="体裁: shi/ci")
    args = parser.parse_args()

    if args.builtin == "werneror":
        ensure_werneror(WERNEROR_CACHE)
        only = [s.strip() for s in args.only.split(",") if s.strip()] or None
        rows = iter_builtin_werneror(WERNEROR_CACHE, only)
    else:
        path = Path(args.file).expanduser()
        if not path.is_file():
            print(f"[error] 文件不存在: {path}", file=sys.stderr)
            return 1
        rows = iter_file(path, args.dynasty or "近现代")

    stats = import_rows(rows, Path(args.out), kind=args.kind)
    print(f"[done] 本次提交 {stats['submitted_poems']} 首 / {stats['submitted_verses']} 句（重复项已自动跳过）")
    print(f"[done] 库累计 {stats['total_poems']} 首 / {stats['total_verses']} 句 -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
