"""人物串诗长文接口与引用完整性测试。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from server.profiles import validate_profiles
from server.profiles_data import PROFILES, profile_quotes

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "poetry.db"


def test_profiles_briefs(client):
    """已上架人物摘要，匿名可读，供订阅页判断入口。"""
    res = client.get("/api/v1/profiles")
    assert res.status_code == 200
    items = res.json()["items"]
    assert any(it["author"] == "苏轼" for it in items)
    su = next(it for it in items if it["author"] == "苏轼")
    assert su["title"] == "一蓑烟雨任平生"
    assert su["dynasty"] == "宋"


def test_profile_detail(client):
    """完整生平串诗长文：有叙事、有分段、有可点引诗。"""
    res = client.get("/api/v1/profiles/苏轼")
    assert res.status_code == 200
    data = res.json()
    assert data["author"] == "苏轼"
    assert data["intro"] and data["outro"]
    assert len(data["sections"]) >= 4
    quotes = profile_quotes(data)
    assert len(quotes) >= 20
    for q in quotes:
        assert q["verse_id"] and q["focus"] and q["text"] and q["source"] and q["note"]
        assert q["focus"] in q["text"]


def test_profile_by_id_and_missing(client):
    """按 id 也能取；未上架人物返回 404。"""
    assert client.get("/api/v1/profiles/sushi").status_code == 200
    assert client.get("/api/v1/profiles/张三").status_code == 404


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_profile_quotes_all_traceable():
    """确定性校验：每条引诗的 verse_id 真实存在、作者一致、focus 与库中原文逐字相同。"""
    conn = sqlite3.connect(REAL_DB)
    conn.row_factory = sqlite3.Row
    try:
        assert validate_profiles(conn) == []
    finally:
        conn.close()


def test_web_profile_rendering_contract(client):
    """前端：订阅后置顶入口、阅读页路由、引诗可点、顺着读与诗单联动。"""
    app = client.get("/app/app.js").text
    assert "path.startsWith('/profile/')" in app
    assert "await renderProfile(" in app
    assert 'id="profile-entry"' in app
    assert "data-open-profile=" in app
    assert "const followed = new Set([" in app
    assert "profs.filter((p) => followed.has(p.author))" in app
    # 引诗带 verse_id / focus，复用全局「看全文」委托；篇末「顺着读」与诗单联动
    assert 'data-verse-id="${esc(b.verse_id)}"' in app
    assert 'data-focus="${esc(b.focus)}"' in app
    assert "顺着读 · 文中 ${uniq.length} 句" in app
    assert "data-profile-collection=" in app
    assert "openCollectionSheet(colBtn.dataset.profileCollection)" in app
