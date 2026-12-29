"""评论按内容归属作者：供作者页评论聚合与首页人物板共用。

一条评论应归属哪些作者，按内容而非只看挂在哪棵树下：

1) 正文明确提到的作者名；
2) 正文真正引用的诗句作者（同一作者引用 ≥2 句或合计 ≥5 字，
   过滤「无人对饮」这类四字巧合误挂；单句名句仍算）；
3) 锚点落在别的诗上时，锚点诗作者（如挂在《题西林壁》树下、
   实际锚在「东临碣石」的评论）。

有以上明确信号时按信号归属；完全没有信号（如「真是生死两隔…」）
才回落到挂靠树根诗的作者。这样《题西林壁》下大谈曹操/杜甫的评论
会归到曹操/杜甫，不再算作苏轼的评论。
"""

from __future__ import annotations

from scripts.poetry_search import fold_key
from server.clues import extract_author_mentions


def comment_attribution(row, links, ctx, canon):
    """一条评论应归属哪些作者（规范名集合）。"""
    explicit: set[str] = set()
    for name in extract_author_mentions(row["content"] or "", ctx):
        explicit.add(canon(name))
    stats: dict[str, list[int]] = {}
    for link in links:
        a = canon(link.get("author") if isinstance(link, dict) else "")
        if not a:
            continue
        chars = len(fold_key((link.get("content") or "") if isinstance(link, dict) else ""))
        stat = stats.setdefault(a, [0, 0])
        stat[0] += 1
        stat[1] += chars
    for a, (count, chars) in stats.items():
        if count >= 2 or chars >= 5:
            explicit.add(a)
    if (
        row["anchor_author"]
        and row["anchor_poem_id"]
        and row["anchor_poem_id"] != row["root_poem_id"]
    ):
        explicit.add(canon(row["anchor_author"]))
    if explicit:
        return explicit
    root_author = canon(row["root_author"])
    return {root_author} if root_author else set()
