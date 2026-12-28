#!/usr/bin/env python3
"""发版版本同步：一次改全 VERSION、前端资源戳、更新日志、API 文档与交接文档。

用法：
    python3 scripts/bump_version.py NEW_VERSION --title "标题" [--changes "条目1|条目2"]
    python3 scripts/bump_version.py patch --title "标题"     # 默认 patch+1
    python3 scripts/bump_version.py minor --title "标题"     # minor+1
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def next_version(current: str, spec: str) -> str:
    if spec in ("patch", "minor", "major"):
        major, minor, patch = (int(x) for x in current.split("."))
        if spec == "patch":
            return f"{major}.{minor}.{patch + 1}"
        if spec == "minor":
            return f"{major}.{minor + 1}.0"
        return f"{major + 1}.0.0"
    if not re.fullmatch(r"\d+\.\d+\.\d+", spec):
        raise ValueError(f"版本号应为 X.Y.Z 或 patch/minor/major：{spec}")
    return spec


def replace_once(text: str, old: str, new: str) -> str:
    if old in text:
        return text.replace(old, new, 1)
    return text


def sync(old: str, new: str, title: str, changes: list[str], note: str) -> None:
    today = datetime.date.today().isoformat()

    # 1. VERSION
    (ROOT / "VERSION").write_text(new + "\n", encoding="utf-8")

    # 2. 所有前端资源戳 ?v=OLD（含契约测试里的断言；只替换当前旧版本，不动哨兵版本号）
    for name in ("web/index.html", "web/app.js", "web/share-card.js", "tests/test_web.py"):
        p = ROOT / name
        s = p.read_text(encoding="utf-8")
        s = s.replace(f"?v={old}", f"?v={new}")
        p.write_text(s, encoding="utf-8")

    if new != old:
        # 3. 内置更新日志
        p = ROOT / "server/changelog_data.py"
        s = p.read_text(encoding="utf-8")
        lines = ["    {", f'        "version": "{new}",', f'        "date": "{today}",',
                 f'        "title": {title!r},', '        "changes": [']
        lines += [f"            {c!r}," for c in changes]
        lines += ["        ],", "    },"]
        entry = "\n".join(lines) + "\n"
        s = replace_once(s, "RELEASES = [\n", "RELEASES = [\n" + entry)
        p.write_text(s, encoding="utf-8")

        # 4. API 变更记录
        p = ROOT / "docs/API.md"
        s = p.read_text(encoding="utf-8")
        api_line = f"- `{new}`：{note}\n"
        s = replace_once(s, "## 9. 变更记录\n\n", "## 9. 变更记录\n\n" + api_line)
        p.write_text(s, encoding="utf-8")

    # 5. HANDOFF 当前版本与概要
    p = ROOT / "HANDOFF.md"
    s = p.read_text(encoding="utf-8")
    s = s.replace(f"当前版本 v{old}", f"当前版本 v{new}")
    s = s.replace(f"当前版本：`{old}`", f"当前版本：`{new}`")
    s = s.replace(f"（v{old}，`git archive` 上传）", f"（v{new}，增量同步上传）")
    # 概要行末尾追一条本版摘要（只追一次，紧接在旧版摘要之后）
    marker = "（详见下）。"
    idx = s.find(marker)
    if idx != -1 and f"v{new} " not in s:
        insert_at = idx + len(marker)
        s = s[:insert_at] + f"；v{new} {title}" + s[insert_at:]
    p.write_text(s, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("version", help="X.Y.Z / patch / minor / major")
    parser.add_argument("--title", default="", help="更新日志标题")
    parser.add_argument("--changes", default="", help="更新日志条目，用 | 分隔")
    parser.add_argument("--note", default="", help="API 变更记录摘要")
    args = parser.parse_args()
    old = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    new = next_version(old, args.version)
    title = args.title.strip() or "小改动与体验优化"
    changes = [c.strip() for c in args.changes.split("|") if c.strip()] or [title]
    note = args.note.strip() or title
    sync(old, new, title, changes, note)
    print(f"VERSION {old} -> {new}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
