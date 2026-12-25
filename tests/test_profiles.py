"""人物串诗长文接口与引用完整性测试。"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest

from server.profiles import validate_profiles
from server.profiles_data import PROFILES, profile_lines, profile_people, profile_prose

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "poetry.db"


def test_profiles_briefs(client):
    """已上架人物摘要，匿名可读，供订阅页判断入口。"""
    res = client.get("/api/v1/profiles")
    assert res.status_code == 200
    items = res.json()["items"]
    assert any(it["author"] == "苏轼" for it in items)
    su = next(it for it in items if it["author"] == "苏轼")
    assert su["title"] == "苏轼"
    assert su["subtitle"] == "从眉山到儋州 · 1037—1101"
    assert su["dynasty"] == "宋"


def test_profile_detail(client):
    """完整生平串诗长文：有叙事、有分段、一首一卡、每句可点。"""
    res = client.get("/api/v1/profiles/苏轼")
    assert res.status_code == 200
    data = res.json()
    assert data["author"] == "苏轼"
    assert data["intro"] and data["outro"]
    assert len(data["sections"]) >= 6
    assert all(not b.get("note") for s in data["sections"] for b in s["blocks"])
    assert isinstance(data["linkable_people"], list)
    assert "[[欧阳修]]" in "".join(
        b.get("v", "") for s in data["sections"] for b in s["blocks"]
    )
    lines = profile_lines(data)
    assert len(lines) == 9
    assert any("十年生死两茫茫" in ln["text"] for ln in lines)
    for ln in lines:
        assert ln["verse_id"] and ln["focus"] and ln["text"] and ln["source"]
        assert ln["focus"] in ln["text"]
    # 每张引诗卡只给连贯的一段（source 唯一、lines 恰 1 条）
    cards = [b for s in data["sections"] for b in s["blocks"] if b["t"] == "q"]
    assert all(len(c["lines"]) == 1 for c in cards)
    jiangchengzi = [c for c in cards if "密州出猎" in c["source"]]
    assert len(jiangchengzi) == 1
    assert all("source" not in ln for ln in jiangchengzi[0]["lines"])


def test_profile_shape_is_article_not_card_wall():
    """结构约束：引诗块不超过 10、正文不少于 2000 字、卡片不带注释、章节标题不带评价。"""
    p = PROFILES[0]
    blocks = [b for s in p["sections"] for b in s["blocks"]]
    cards = [b for b in blocks if b["t"] == "q"]
    plain = sum(len(re.sub(r"\[\[(?:v:[^|\]]+\|)?([^\]]+)\]\]", r"\1", b["v"]))
                for b in blocks if b["t"] == "p")
    assert len(cards) <= 10
    assert plain >= 2000
    assert all(not b.get("note") for b in cards)
    for sec in p["sections"]:
        assert not any(w in sec["heading"] for w in ("怕", "不服软", "泥里", "惊动", "少年狂", "评语"))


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


def test_variant_quote_rejected(tmp_path):
    """引到已知异文句即报问题，不再靠 note 注明（卡片不写注释）。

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
            "t": "q", "source": "《卜算子》",
            "lines": [{
                "text": "拣尽寒枝不肯栖，枫落吴江冷。",
                "verse_id": "5e1cff649b5bdc39",
                "focus": "拣尽寒枝不肯栖，枫落吴江冷。",
            }],
        }
        probe = {**base, "sections": [{"heading": "h", "blocks": [block]}]}
        assert any("异文" in msg for msg in validate_profiles(conn, [probe]))
    finally:
        conn.close()


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_every_name_and_quote_is_linked():
    """正文里凡说到人名、诗名、诗句都必须带链接（机器校验不漏链）。"""
    from server.profiles_data import PROFILE_PEOPLE
    from server.profiles import linkable_people

    conn = sqlite3.connect(REAL_DB)
    conn.row_factory = sqlite3.Row
    try:
        linkable = linkable_people(conn)
        assert set(PROFILE_PEOPLE) <= linkable
        assert validate_profiles(conn) == []
        # 苏辙在正文多次出现，每次都带 [[苏辙]]
        su = PROFILES[0]
        text = "".join(profile_prose(su))
        assert text.count("[[苏辙]]") >= 5
        assert "[[程颢]]" in text and "[[张载]]" in text
        assert "[[v:922005c96fee4952|《江城子·乙卯正月二十日夜记梦》]]" in text
        assert "[[v:wen_1c1381e518c981b6|《刑赏忠厚之至论》]]" in text
        celun = conn.execute(
            "SELECT title, author, kind FROM verse WHERE id = ?",
            ("wen_1c1381e518c981b6",),
        ).fetchone()
        assert (celun["title"], celun["author"], celun["kind"]) == (
            "刑赏忠厚之至论", "苏轼", "wen"
        )
    finally:
        conn.close()


def test_quote_card_is_one_contiguous_passage():
    """每张引诗卡只给连贯的一段（lines 恰 1 条），不得把一首诗拆成几段、中间跳句。"""
    for p in PROFILES:
        for sec in p["sections"]:
            for b in sec["blocks"]:
                if b["t"] == "q":
                    assert len(b["lines"]) == 1, b["source"]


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


def test_age_marks_match_year():
    """正文里「（年份），XX岁的[[苏轼]]」须与虚岁口径一致（虚岁=年份-1035，即景祐三年生、1101 年卒年六十六）。"""
    digits = {"十": 10, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}

    def cn_num(s):
        if s == "十":
            return 10
        if "十" in s:
            a, b = s.split("十")
            return (digits[a] if a else 1) * 10 + (digits[b] if b else 0)
        return digits[s]

    prose = "".join(profile_prose(PROFILES[0]))
    marks = re.findall(r"（(\d{4})），([一二三四五六七八九十]+)岁的\[\[苏轼\]\]", prose)
    assert len(marks) >= 3  # 关键转折处标岁数，但不铺满全文
    for year, age in marks:
        assert int(year) - 1035 == cn_num(age), f"{year} 与 {age} 岁不符"
    # 元丰八年(1085)还朝在承接句里标五十岁，同样按虚岁
    assert "五十岁的[[苏轼]]" in prose
    # 原有两处年龄锚点保留，口径一致：熙宁八年(1075)时年四十、建中靖国元年(1101)年六十六
    assert "时年四十" in prose and "年六十六" in prose


def test_web_profile_rendering_contract(client):
    """前端：订阅后置顶入口、阅读页路由、引诗可点、人名可点、顺着读与诗单联动。"""
    app = client.get("/app/app.js").text
    assert "path.startsWith('/profile/')" in app
    assert "await renderProfile(" in app
    assert "path === '/people'" in app
    assert "async function renderPeople(" in app
    assert "async function renderPerson(" in app
    assert "author-profile-entry" in app and "function personMaterialLinks(" in app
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
    # [[v:verse_id|显示文本]] 内联诗句/诗名链接，卡片出处也可点，注释不再渲染
    assert 'v:([^|' in app and 'pf-vlink' in app
    assert 'class="pf-vlink poem-look"' in app
    assert 'class="pf-src poem-look"' in app
    assert "pf-note" not in app
    assert "navigate(`/author/${encodeURIComponent(person.dataset.profilePerson)}`)" in app
    # 篇末不再重复罗列引句；给「看全部诗作」与诗单打卡两个出口
    assert "pf-read-list" not in app
    assert "顺着读" not in app
    assert 'data-profile-author="${esc(data.author)}"' in app
    assert "看${disp(data.author)}全部诗作" in app
    assert "data-profile-collection=" in app
    assert "openCollectionSheet(colBtn.dataset.profileCollection)" in app
    # 作者页也挂人物志入口，并按已收录资料列出长文/年谱互跳链接
    assert "author-profile-entry" in app
    assert "personMaterialLinks(author, briefs, '诗作')" in app
    assert "api('/profiles', { token: '' }).catch" in app
