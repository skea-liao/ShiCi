"""首页「查诗词」热搜：记录真实检索词，并按近 7 天热度（时间衰减）排序。

- 只记归一化后的检索词与当日次数，不记用户身份、不记 IP；同一词一天一行。
- 只统计像「关键词」的检索（2–8 字，繁转简 + 去标点空白），长句 / 单字不参与，
  避免一句诗或常用单字把热搜刷成句子列表。
- 排行取最近 7 天：当天权重 1，每早一天乘 0.72，昨日热度衰减，新词更容易上来。
- 真实数据不足时用 FALLBACK_WORDS 补齐，冷启动首页也不空着；补齐项 hits 为 0。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from scripts.poetry_search import fold_key
from server.ids import now_iso

CN_TZ = timezone(timedelta(hours=8))
HOT_WINDOW_DAYS = 7
HOT_LIMIT = 5
HOT_MAX_LIMIT = 10
HOT_MIN_LEN = 2
HOT_MAX_LEN = 8
HOT_DECAY = 0.72

# 冷启动 / 数据不足时的默认热搜词（原首页「试试」固定词，v0.101.14 起补足 10 个，
# 首页热搜可排两排）。
FALLBACK_WORDS: tuple[str, ...] = (
    "明月", "相思", "苏轼", "如梦令", "长江",
    "李白", "春风", "江南", "故人", "西湖",
)


def _cn_day(moment: datetime | None = None) -> str:
    """按北京时间取日期键（YYYY-MM-DD），热搜的「今天」与用户体感一致。"""
    current = moment or datetime.now(CN_TZ)
    if current.tzinfo is None:
        current = current.replace(tzinfo=CN_TZ)
    return current.astimezone(CN_TZ).strftime("%Y-%m-%d")


def normalize_word(q: str) -> str:
    """检索词归一：繁转简、去标点空白；只保留 2–8 字的关键词，其余返回空串。"""
    word = fold_key(q or "")
    if not (HOT_MIN_LEN <= len(word) <= HOT_MAX_LEN):
        return ""
    return word


def record_search(
    conn: sqlite3.Connection,
    q: str,
    now: datetime | None = None,
) -> bool:
    """记一次成功检索；失败不影响搜索主流程（写库异常在此吞掉）。"""
    word = normalize_word(q)
    if not word:
        return False
    day = _cn_day(now)
    try:
        conn.execute(
            """
            INSERT INTO search_hot (word, day, hits, updated_at)
            VALUES (?, ?, 1, ?)
            ON CONFLICT(word, day)
            DO UPDATE SET hits = hits + 1, updated_at = excluded.updated_at
            """,
            (word, day, now_iso()),
        )
        conn.commit()
    except sqlite3.Error:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        return False
    return True


def hot_searches(
    conn: sqlite3.Connection,
    limit: int = HOT_LIMIT,
    window_days: int = HOT_WINDOW_DAYS,
    now: datetime | None = None,
) -> dict:
    """最近 window_days 天的热搜词，按时间衰减热度降序，不足用默认词补齐。"""
    limit = max(1, min(HOT_MAX_LIMIT, int(limit or HOT_LIMIT)))
    days = [
        _cn_day((now or datetime.now(CN_TZ)) - timedelta(days=offset))
        for offset in range(window_days)
    ]
    age = {day: offset for offset, day in enumerate(days)}
    try:
        rows = conn.execute(
            "SELECT word, day, hits FROM search_hot WHERE day >= ? AND day <= ?",
            (days[-1], days[0]),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []

    scores: dict[str, float] = {}
    totals: dict[str, int] = {}
    latest: dict[str, int] = {}
    for row in rows:
        word, day, hits = str(row[0] or ""), str(row[1] or ""), int(row[2] or 0)
        if not word or hits <= 0 or day not in age:
            continue
        offset = age[day]
        scores[word] = scores.get(word, 0.0) + hits * (HOT_DECAY ** offset)
        totals[word] = totals.get(word, 0) + hits
        if word not in latest or offset < latest[word]:
            latest[word] = offset

    ranked = sorted(
        scores,
        key=lambda word: (-scores[word], -totals[word], latest[word], word),
    )
    items = [{"word": word, "hits": totals[word]} for word in ranked[:limit]]
    seen = {item["word"] for item in items}
    for word in FALLBACK_WORDS:
        if len(items) >= limit:
            break
        if word not in seen:
            items.append({"word": word, "hits": 0})
            seen.add(word)
    return {"items": items, "window_days": window_days}
