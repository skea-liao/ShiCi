#!/usr/bin/env python3
"""主题与日榜离线结算。

用法:
    python3 scripts/settle_daily.py --db data/poetry.db
    python3 scripts/settle_daily.py --db data/poetry.db --date 2026-12-13

规则见 docs/API.md §5.5 / §7 与 docs/PRD.md §6.3：
- 按诗句意象词典聚类，空树（无公开回复）不进主题与日榜；
- 热度 = replies × 0.6 + participants × 0.4；
- 同一日期重复执行结果一致（幂等）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 允许直接以 `python3 scripts/settle_daily.py` 运行。
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.db import DEFAULT_DB  # noqa: E402
from server.themes import settle_daily  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="结算主题与日榜")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径")
    parser.add_argument(
        "--date",
        default=None,
        help="结算日期 YYYY-MM-DD，缺省为 UTC 当天",
    )
    args = parser.parse_args()

    try:
        summary = settle_daily(db_path=args.db, date=args.date)
    except ValueError as exc:
        print(f"[error] 日期格式应为 YYYY-MM-DD（{exc}）", file=sys.stderr)
        return 2

    print(
        "[done] 结算 {date}：{themes} 个主题 / {theme_trees} 条主题-树关系 "
        "（settled_at={settled_at}）".format(**summary)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
