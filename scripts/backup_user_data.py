"""轻量备份：只导出用户账号与用户产生的数据，不含静态诗词库。

用法：
  python scripts/backup_user_data.py                 # 导出到 data/backups/user-data/
  python scripts/backup_user_data.py --restore <file> # 从备份文件恢复用户数据

静态诗词库（poem / verse / poem_fts* / verse_pick / theme / daily_rank 等）不备份，
主库损坏或迁移时按导入脚本重建即可。用户数据与 token_secret 一起备份，
恢复后已登录用户的令牌仍然有效。
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
DB = DATA / "poetry.db"
OUT_DIR = DATA / "backups" / "user-data"
TOKEN_SECRET = DATA / "token_secret"
KEEP = 7

# 仅用户账号与用户行为产生的表；顺序兼顾恢复时的外键依赖
USER_TABLES = [
    "user",
    "tree",
    "node",
    "theme_tree",
    "subscription",
    "notification",
    "feedback",
    "user_activity",
    "profile_note",
    "profile_work",
    "my_pending",
    "my_link",
]


def backup() -> int:
    if not DB.is_file():
        print(f"[error] 数据库不存在: {DB}", file=sys.stderr)
        return 1
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    schema = {}
    data = {}
    for table in USER_TABLES:
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not row:
            print(f"[error] 缺少表: {table}", file=sys.stderr)
            return 1
        schema[table] = row[0]
        data[table] = [dict(r) for r in conn.execute(f'SELECT * FROM "{table}"')]
    conn.close()

    payload = {
        "kind": "shici-user-data",
        "backup_at": datetime.now().isoformat(timespec="seconds"),
        "tables": USER_TABLES,
        "schema": schema,
        "data": data,
        "token_secret": TOKEN_SECRET.read_text(encoding="utf-8").strip() if TOKEN_SECRET.is_file() else "",
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dest = OUT_DIR / f"user-data-{datetime.now():%Y%m%d-%H%M%S}.json"
    tmp = dest.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    tmp.replace(dest)

    for old in sorted(OUT_DIR.glob("user-data-*.json"))[:-KEEP]:
        old.unlink()
    summary = ", ".join(f"{t}={len(data[t])}" for t in USER_TABLES)
    print(f"[done] {dest} ({dest.stat().st_size / 1024:.1f} KB) {summary}")
    return 0


def restore(path: Path) -> int:
    if not path.is_file():
        print(f"[error] 备份文件不存在: {path}", file=sys.stderr)
        return 1
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("kind") != "shici-user-data":
        print("[error] 不是用户数据备份文件", file=sys.stderr)
        return 1
    if payload.get("tables") != USER_TABLES:
        print("[error] 备份表清单与当前版本不一致", file=sys.stderr)
        return 1
    if not DB.is_file():
        print(f"[error] 数据库不存在: {DB}", file=sys.stderr)
        return 1
    # 恢复前先留存当前用户数据作为回滚点，避免误覆盖不可逆
    if backup() != 0:
        return 1
    conn = sqlite3.connect(str(DB), timeout=10)
    try:
        for table in payload["tables"]:
            rows = payload["data"][table]
            if not rows:
                continue
            cols = list(rows[0].keys())
            sql = 'INSERT OR REPLACE INTO "%s" (%s) VALUES (%s)' % (
                table,
                ", ".join(f'"{c}"' for c in cols),
                ", ".join("?" for _ in cols),
            )
            conn.executemany(sql, [[r[c] for c in cols] for r in rows])
        conn.commit()
    finally:
        conn.close()
    secret = payload.get("token_secret", "")
    if secret and TOKEN_SECRET.is_file():
        TOKEN_SECRET.write_text(secret + "\n", encoding="utf-8")
        os.chmod(TOKEN_SECRET, 0o600)
    print(f"[restored] {path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="ShiCi 用户数据轻量备份")
    parser.add_argument("--restore", type=Path, help="从指定备份文件恢复用户数据")
    args = parser.parse_args()
    return restore(args.restore) if args.restore else backup()


if __name__ == "__main__":
    sys.exit(main())
