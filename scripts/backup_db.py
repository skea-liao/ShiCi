#!/usr/bin/env python3
"""安全备份 ShiCi 的 SQLite 数据库（诗词库 + 账号 + 树 + 节点）。

用 SQLite 官方在线备份 API（Connection.backup），即使应用正在读写也能得到
一致性快照，比直接 cp 文件安全。默认备份到 data/backups/ 下，文件名带时间戳，
自动保留最近 N 份。

用法:
    python3 scripts/backup_db.py                       # 备份到 data/backups/
    python3 scripts/backup_db.py --out /path/to/bak    # 指定备份文件/目录
    python3 scripts/backup_db.py --keep 7              # 只保留最近 7 份（默认 10）
    python3 scripts/backup_db.py --db data/poetry.db   # 指定源库

可配合定时任务（cron / 平台定时任务）实现自动备份，例如每天 03:00：
    0 3 * * * cd /path/to/ShiCi && .venv/bin/python scripts/backup_db.py --keep 30
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "poetry.db"
DEFAULT_BACKUP_DIR = Path(__file__).resolve().parent.parent / "data" / "backups"


def backup(source: Path, dest: Path) -> None:
    """把 source 一致性快照写入 dest。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(str(dest))
    try:
        # 先清空目标，避免同名文件残留旧数据造成混合
        dst.execute("PRAGMA journal_mode=DELETE")
        src.backup(dst)
        # 校验：目标能通过 integrity_check
        ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            raise RuntimeError(f"备份完整性校验失败: {ok}")
    finally:
        dst.close()
        src.close()


def prune(backup_dir: Path, keep: int) -> None:
    """只保留最近 keep 份备份（按文件名时间戳排序）。"""
    if keep <= 0:
        return
    files = sorted(backup_dir.glob("poetry-*.db"))
    for old in files[:-keep]:
        try:
            old.unlink()
            print(f"[prune] 删除旧备份 {old.name}")
        except OSError as exc:
            print(f"[warn] 删除失败 {old.name}: {exc}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="安全备份 ShiCi SQLite 数据库")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="源数据库路径")
    parser.add_argument("--out", default="", help="备份文件路径或目录（默认 data/backups/）")
    parser.add_argument("--keep", type=int, default=10, help="保留最近 N 份，0 为不清理")
    args = parser.parse_args()

    source = Path(args.db).expanduser().resolve()
    if not source.is_file():
        print(f"[error] 源库不存在: {source}", file=sys.stderr)
        return 1

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if args.out:
        out = Path(args.out).expanduser()
        # 给定目录则补文件名；给定文件则原样使用
        dest = out / f"poetry-{stamp}.db" if out.is_dir() or not out.suffix else out
    else:
        dest = DEFAULT_BACKUP_DIR / f"poetry-{stamp}.db"

    backup(source, dest)
    size_mb = dest.stat().st_size / 1024 / 1024
    print(f"[done] 备份完成: {dest} ({size_mb:.1f} MB)")

    if dest.parent == DEFAULT_BACKUP_DIR:
        prune(DEFAULT_BACKUP_DIR, args.keep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
