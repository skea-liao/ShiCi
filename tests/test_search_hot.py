"""首页「查诗词」热搜：检索词累计、时间衰减、兜底与前端契约。"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from server import search_hot

CN = timezone(timedelta(hours=8))


def _hot(client, limit=None):
    params = {"limit": limit} if limit else None
    resp = client.get("/api/v1/search/hot", params=params)
    assert resp.status_code == 200
    return resp.json()


def test_hot_empty_falls_back_to_defaults(client):
    """冷启动没有检索记录：返回默认 5 词，hits 均为 0。"""
    data = _hot(client)
    assert data["window_days"] == 7
    assert [it["word"] for it in data["items"]] == ["明月", "相思", "苏轼", "如梦令", "长江"]
    assert all(it["hits"] == 0 for it in data["items"])


def test_hot_limit_ten_fills_two_rows(client):
    """首页热搜可一次取 10 词（两排），兜底词也随之补齐到 10 个。"""
    data = _hot(client, limit=10)
    assert len(data["items"]) == 10
    assert [it["word"] for it in data["items"]] == list(search_hot.FALLBACK_WORDS)
    assert len(search_hot.FALLBACK_WORDS) == 10
    assert all(it["hits"] == 0 for it in data["items"])


def test_real_searches_are_recorded_and_ranked(client):
    """真实搜索累计次数并排在兜底词前；作者搜索也计入。"""
    client.post("/api/v1/verses/search", json={"q": "李白", "limit": 5})
    client.post("/api/v1/verses/search", json={"q": "李白", "limit": 5})
    client.post("/api/v1/verses/search", json={"q": "明月", "limit": 5})

    data = _hot(client)
    assert [it["word"] for it in data["items"][:2]] == ["李白", "明月"]
    assert data["items"][0]["hits"] == 2
    assert data["items"][1]["hits"] == 1
    assert len(data["items"]) == 5
    # 其余位置仍由默认词补齐
    assert all(it["hits"] == 0 for it in data["items"][2:])


def test_query_word_normalization():
    """繁体 / 空白 / 标点归一到简体关键词；单字与长句不参与热搜。"""
    assert search_hot.normalize_word(" 蘇軾 ") == "苏轼"
    assert search_hot.normalize_word("明月，") == "明月"
    assert search_hot.normalize_word("月") == ""
    assert search_hot.normalize_word("床前明月光疑是地上霜") == ""


def test_noise_and_internal_lookups_are_not_recorded(client):
    """长句 / 单字 / 翻页 / track=false / 无结果 都不计入热搜。"""
    client.post("/api/v1/verses/search", json={"q": "床前明月光疑是地上霜", "limit": 5})
    client.post("/api/v1/verses/search", json={"q": "月", "limit": 5})
    client.post("/api/v1/verses/search", json={"q": "明月", "limit": 5, "track": False})
    client.post("/api/v1/verses/search", json={"q": "相思", "limit": 5, "offset": 1})
    client.post("/api/v1/verses/search", json={"q": "zzzzzz", "limit": 5})
    data = _hot(client)
    assert all(it["hits"] == 0 for it in data["items"])


def test_time_decay_prefers_recent_searches(client, db_file):
    """近 7 天按天衰减：今天 2 次 > 5 天前 6 次 > 2 天前 1 次。"""
    now = datetime(2026, 12, 30, 10, 0, tzinfo=CN)
    conn = sqlite3.connect(db_file)
    try:
        for _ in range(6):
            search_hot.record_search(conn, "旧词", now=now - timedelta(days=5))
        for _ in range(2):
            search_hot.record_search(conn, "新词", now=now)
        search_hot.record_search(conn, "中词", now=now - timedelta(days=2))

        data = search_hot.hot_searches(conn, limit=3, now=now)
        assert [it["word"] for it in data["items"]] == ["新词", "旧词", "中词"]
        assert data["items"][0]["hits"] == 2
        assert data["items"][1]["hits"] == 6
    finally:
        conn.close()


def test_home_hot_search_frontend_contract(client):
    """首页：试试改为热搜，先兜底渲染，再拉真实热搜替换；内部联动搜索不计入。"""
    app = client.get("/app/app.js").text
    assert '<span class="hot-lead">热搜</span>' in app
    assert "api(`/search/hot?limit=${HOME_HOT_BATCH}`, { token: '' })" in app
    assert "hotBox.onclick = (event) =>" in app
    assert "event.target.closest('[data-home-hot]')" in app
    assert "body: { q, limit: 20, include: 'poem', track: false }" in app
    assert "body: { q, limit: 8, include: 'poem', track: false }" in app
