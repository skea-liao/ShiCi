"""人物串诗长文接口与引用完整性测试。"""

from __future__ import annotations

import re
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
    assert su["title"] == "他怕过，也嘴硬过"
    assert su["subtitle"] == "读苏轼 · 从眉山到儋州"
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


def test_profile_shape_is_article_not_card_wall():
    """结构约束：引诗块不超过 10、正文不少于 2000 字、注总字数短于正文、单条注不超过 90 字。"""
    p = PROFILES[0]
    blocks = [b for s in p["sections"] for b in s["blocks"]]
    cards = [b for b in blocks if b["t"] == "q"]
    plain = sum(len(re.sub(r"\[\[|\]\]", "", b["v"])) for b in blocks if b["t"] == "p")
    notes = sum(len(b.get("note", "")) for b in cards)
    assert len(cards) <= 10
    assert plain >= 2000
    assert notes < plain
    assert max(len(b.get("note", "")) for b in cards) <= 90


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
        assert {"欧阳修", "梅尧臣", "苏洵", "苏辙", "王安石", "曾巩"} <= linkable
    finally:
        conn.close()


def test_variant_quote_requires_note(tmp_path):
    """校验不止于「与库一致」：引到已知异文句而 note 未写明「异文」即报问题。

    用临时探针库构造该异文句，不依赖真实大库：真实库里重复的异文版《卜算子》
    已于 v0.70.1 移除，但 QUOTE_VARIANT_NOTES 映射保留，防止外部诗源重建后异文回流。
    """
    conn = sqlite3.connect(tmp_path / "probe.db")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE verse (id TEXT PRIMARY KEY, poem_id TEXT, author TEXT, "
        "title TEXT, line_no INTEGER, content TEXT)"
    )
    conn.execute(
        "INSERT INTO verse VALUES (?, ?, ?, ?, ?, ?)",
        ("5e1cff649b5bdc39", "p_probe", "苏轼", "卜算子", 3, "拣尽寒枝不肯栖，枫落吴江冷。"),
    )
    try:
        base = {
            "id": "probe", "author": "苏轼", "dynasty": "宋",
            "title": "测试", "subtitle": "测试", "intro": ["x"], "outro": ["y"],
        }
        block = {
            "t": "q", "source": "《卜算子》", "note": "未注明出处差异",
            "lines": [{
                "text": "拣尽寒枝不肯栖，枫落吴江冷。",
                "verse_id": "5e1cff649b5bdc39",
                "focus": "拣尽寒枝不肯栖，枫落吴江冷。",
            }],
        }
        probe = {**base, "sections": [{"heading": "h", "blocks": [block]}]}
        assert any("异文" in msg for msg in validate_profiles(conn, [probe]))

        noted = {**block, "note": "末句为异文「枫落吴江冷」，通行本作「寂寞沙洲冷」。"}
        fixed = {**base, "sections": [{"heading": "h", "blocks": [noted]}]}
        assert not any("异文" in msg for msg in validate_profiles(conn, [fixed]))
    finally:
        conn.close()


def test_quote_text_must_match_poem(tmp_path):
    """整句 text 去标点后必须能在同一首诗里连续找到：focus 之外的偷换/异文也要报。"""
    conn = sqlite3.connect(tmp_path / "probe.db")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE verse (id TEXT PRIMARY KEY, poem_id TEXT, author TEXT, "
        "title TEXT, line_no INTEGER, content TEXT)"
    )
    conn.execute(
        "INSERT INTO verse VALUES (?, ?, ?, ?, ?, ?)",
        ("v1", "p_probe", "苏轼", "定风波", 0, "莫听穿林打叶声。"),
    )
    try:
        base = {
            "id": "probe", "author": "苏轼", "dynasty": "宋",
            "title": "测试", "subtitle": "测试", "intro": ["x"], "outro": ["y"],
        }
        block = {
            "t": "q", "source": "《定风波》", "note": "元丰五年（1082）作。",
            "lines": [{
                "text": "莫听穿林打叶声。何妨吟啸且徐行。",
                "verse_id": "v1",
                "focus": "莫听穿林打叶声。",
            }],
        }
        probe = {**base, "sections": [{"heading": "h", "blocks": [block]}]}
        assert any("展示文本与库内诗文不符" in msg for msg in validate_profiles(conn, [probe]))

        ok = {**block, "lines": [{**block["lines"][0], "text": "莫听穿林打叶声。"}]}
        fixed = {**base, "sections": [{"heading": "h", "blocks": [ok]}]}
        assert not any("展示文本" in msg for msg in validate_profiles(conn, [fixed]))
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
    # 人物志入口对所有读者可见（不再按订阅过滤）；订阅者只在卡上加「已订阅」小标
    assert "profs.filter((p) => followed.has(p.author))" not in app
    assert "pf-entry-tag" in app
    assert "人物志" in app
    # 引诗从卡片改回引用块，共读收成 meta 行小角标
    assert '<blockquote class="pf-quote">' in app
    assert "pf-meta" in app
    # 引诗带 verse_id / focus，复用全局「看全文」委托；一首多句共享出处
    assert 'data-verse-id="${esc(ln.verse_id)}"' in app
    assert 'data-focus="${esc(ln.focus)}"' in app
    assert 'disp(b.source || \'\')' in app
    # [[人名]] 渲染为可点链接并跳作者页
    assert "linkable.has(name)" in app
    assert 'data-profile-person="${esc(name)}"' in app
    assert "navigate(`/author/${encodeURIComponent(person.dataset.profilePerson)}`)" in app
    # 篇末不再重复罗列引句；给「看全部诗作」与诗单打卡两个出口
    assert "pf-read-list" not in app
    assert "顺着读" not in app
    assert 'data-profile-author="${esc(data.author)}"' in app
    assert "看${disp(data.author)}全部诗作" in app
    assert "data-profile-collection=" in app
    assert "openCollectionSheet(colBtn.dataset.profileCollection)" in app
    # 作者页也挂人物志入口（从搜索/索引进作者页即可读到长文）
    assert "author-profile-entry" in app
    assert "api('/profiles').catch" in app
    assert "data-open-profile" in app
