"""人物串诗长文接口与引用完整性测试。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from server.profiles import validate_profiles
from server.profiles_data import PROFILES, profile_lines, profile_people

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
    """完整生平串诗长文：有叙事、有分段、一首一卡、每句可点。"""
    res = client.get("/api/v1/profiles/苏轼")
    assert res.status_code == 200
    data = res.json()
    assert data["author"] == "苏轼"
    assert data["intro"] and data["outro"]
    assert len(data["sections"]) >= 4
    assert isinstance(data["linkable_people"], list)
    assert "[[欧阳修]]" in "".join(
        b.get("v", "") for s in data["sections"] for b in s["blocks"]
    )
    lines = profile_lines(data)
    assert len(lines) >= 20
    for ln in lines:
        assert ln["verse_id"] and ln["focus"] and ln["text"] and ln["source"]
        assert ln["focus"] in ln["text"]
    # 同一首词的多句合并到一个引诗卡，source 只出现一次
    cards = [b for s in data["sections"] for b in s["blocks"] if b["t"] == "q"]
    jiangchengzi = [c for c in cards if "密州出猎" in c["source"]]
    assert len(jiangchengzi) == 1
    assert len(jiangchengzi[0]["lines"]) == 2
    assert all("source" not in ln for ln in jiangchengzi[0]["lines"])


def test_profile_by_id_and_missing(client):
    """按 id 也能取；未上架人物返回 404。"""
    assert client.get("/api/v1/profiles/sushi").status_code == 200
    assert client.get("/api/v1/profiles/张三").status_code == 404


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_profile_quotes_all_traceable():
    """确定性校验：每条引句 verse_id 存在、作者一致、focus 与库内原文逐字相同，人名有作者页。"""
    conn = sqlite3.connect(REAL_DB)
    conn.row_factory = sqlite3.Row
    try:
        assert validate_profiles(conn) == []
        assert len(profile_people(PROFILES[0])) >= 5
        from server.profiles import linkable_people

        linkable = linkable_people(conn)
        assert {"欧阳修", "王安石", "苏辙", "苏洵", "王巩"} <= linkable
    finally:
        conn.close()


def test_web_profile_rendering_contract(client):
    """前端：订阅后置顶入口、阅读页路由、引诗可点、人名可点、顺着读与诗单联动。"""
    app = client.get("/app/app.js").text
    assert "path.startsWith('/profile/')" in app
    assert "await renderProfile(" in app
    assert 'id="profile-entry"' in app
    assert "data-open-profile=" in app
    assert "const followed = new Set([" in app
    assert "profs.filter((p) => followed.has(p.author))" in app
    # 引诗带 verse_id / focus，复用全局「看全文」委托；一首多句共享出处
    assert 'data-verse-id="${esc(ln.verse_id)}"' in app
    assert 'data-focus="${esc(ln.focus)}"' in app
    assert 'disp(b.source || \'\')' in app
    # [[人名]] 渲染为可点链接并跳作者页
    assert "linkable.has(name)" in app
    assert 'data-profile-person="${esc(name)}"' in app
    assert "navigate(`/author/${encodeURIComponent(person.dataset.profilePerson)}`)" in app
    # 篇末「顺着读」与诗单联动
    assert "顺着读 · 文中 ${uniq.length} 句" in app
    assert "data-profile-collection=" in app
    assert "openCollectionSheet(colBtn.dataset.profileCollection)" in app
