"""朝代/作者索引：API 结构、名篇优先排序、署名可点前端断言。"""

from __future__ import annotations

import sqlite3

from scripts.poetry_search import VerseIndex


def _add_verse(path, vid, pid, dynasty, author, title, line_no, content):
    conn = sqlite3.connect(path)
    norm = "".join(content.split("，。！？；、"))
    conn.execute(
        """INSERT INTO verse (id, poem_id, dynasty, kind, author, title,
                              line_no, content, normalized, char_len,
                              content_simple, normalized_simple, fame)
           VALUES (?, ?, ?, 'shi', ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
        (vid, pid, dynasty, author, title, line_no, content, norm, len(content), content, norm),
    )
    conn.commit()
    conn.close()


def test_author_endpoint_structure(client):
    """作者页返回 total + items，item 含 verse_id/title/first_line，可取首句看全文。"""
    resp = client.get("/api/v1/authors/李白?offset=0&limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert body["author"] == "李白"
    assert body["total"] >= 1
    assert body["items"]
    first = body["items"][0]
    assert "verse_id" in first and "title" in first and "first_line" in first
    assert first["verse_id"] == "v_test_1"
    assert first["title"] == "静夜思"
    assert isinstance(first["paragraphs"], list) and first["paragraphs"]


def test_author_endpoint_pagination(client, db_file):
    """offset/limit 分页：总数不变，第二页从 offset 开始。"""
    # 再造一首李白的诗
    _add_verse(db_file, "v_li_2", "p_li_2", "唐", "李白", "赠汪伦", 0, "李白乘舟将欲行，忽闻岸上踏歌声。")
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
        "VALUES ('p_li_2','唐','shi','李白','赠汪伦','[\"李白乘舟将欲行。\"]','李白','赠汪伦',0)"
    )
    conn.commit()
    conn.close()

    p1 = client.get("/api/v1/authors/李白?offset=0&limit=1").json()
    p2 = client.get("/api/v1/authors/李白?offset=1&limit=1").json()
    assert p1["total"] == p2["total"] == 2
    assert len(p1["items"]) == 1
    assert len(p2["items"]) == 1
    assert p1["items"][0]["poem_id"] != p2["items"][0]["poem_id"]


def test_dynasty_endpoint_structure(client):
    """朝代页返回 total/poet_count/poets(带 count)/featured。"""
    resp = client.get("/api/v1/dynasties/唐")
    assert resp.status_code == 200
    body = resp.json()
    assert body["dynasty"] == "唐"
    assert body["total"] >= 1
    assert body["poet_count"] >= 1
    assert body["poets"] and "count" in body["poets"][0]
    assert body["featured"]
    assert "verse_id" in body["featured"][0]
    assert isinstance(body["featured"][0]["paragraphs"], list)


def test_famous_firstline_ranks_first():
    """名篇首句命中种子表时排在最前（fame 全 0 的数据下靠种子提权）。"""
    famous = {"title": "静夜思", "content": "床前明月光，疑是地上霜。", "poem_id": "f"}
    obscure = {"title": "雨", "content": "风师挟帝令，", "poem_id": "o"}
    assert VerseIndex._fame_key(famous) < VerseIndex._fame_key(obscure)


def test_fragment_title_deprioritized():
    """辑佚残句（单字题《句》）排在规整诗之后。"""
    frag = {"title": "句", "content": "十五年前，", "poem_id": "f"}
    clean = {"title": "春晓", "content": "春眠不觉晓，处处闻啼鸟。", "poem_id": "c"}
    assert VerseIndex._fame_key(clean) < VerseIndex._fame_key(frag)


def test_author_poems_dedup_by_first_line(client, db_file):
    """同一首多个 verse 只算一首（按 poem_id 取首句），total 去重。"""
    # 给静夜思再插一句 line_no=0 之外的重复 poem_id 句子（已有一句）
    # 现有 v_test_1 (line 0) + v_test_2 (line 1) 同 poem_id，应只算 1 首
    idx = VerseIndex(db_file)
    result = idx.author_poems("李白")
    idx.close()
    ids = [it["poem_id"] for it in result["items"]]
    assert ids.count("p_test_jingyesi") == 1
    assert result["total"] == len(ids)


def test_dedupe_first_rows_by_prefix():
    """同一首诗的完整句版与半句版首句互为前缀，应去重为一条（保留完整版）。"""
    # 模拟 verse 行：只需 content / title / poem_id / author 字段
    rows = [
        {"poem_id": "full", "title": "念奴娇", "content": "大江东去，浪淘尽、千古风流人物。", "author": "苏轼"},
        {"poem_id": "half", "title": "念奴娇 赤壁怀古", "content": "大江东去，", "author": "苏轼"},
        {"poem_id": "other", "title": "水调歌头", "content": "明月几时有，把酒问青天。", "author": "苏轼"},
    ]
    kept = VerseIndex._dedupe_first_rows(rows)
    assert set(kept) == {"full", "other"}       # half 被去重
    assert "大江东去" in kept["full"]["content"]  # 保留首句更完整的版本


def test_web_index_chips_and_routes(client):
    """前端：署名 chip、索引路由、两个索引页渲染函数、诗人榜样式齐备。"""
    app = client.get("/app/app.js").text
    assert "function bylineChips" in app
    assert 'data-idx-kind="dynasty"' in app
    assert 'data-idx-kind="author"' in app
    assert "renderAuthorIndex" in app and "renderDynastyIndex" in app
    assert "path.startsWith('/author/')" in app
    assert "path.startsWith('/dynasty/')" in app
    assert "/authors/${encodeURIComponent(author)}" in app
    assert "/dynasties/${encodeURIComponent(dynasty)}" in app
    styles = client.get("/app/styles.css").text
    assert ".idx-chip" in styles
    assert ".idx-poets" in styles


def test_index_card_uses_tree_card_line_rules(client):
    """索引卡首句与树卡同款合句规则：groupIntoLines + clauseSpans，不再显示半句。"""
    app = client.get("/app/app.js").text
    # idxPoemCard 函数体内应调用 leadLines 取 2~3 句并分句渲染
    fn = app[app.index("function idxPoemCard("):app.index("function indexHead(")]
    assert "leadLines(paras)" in fn
    assert "clauseSpans(line)" in fn
    assert "item.paragraphs" in fn
    # data-focus 仍用原始首句，保证点开弹层高亮定位
    assert "data-focus=" in fn and "first_line_simple" in fn
    styles = client.get("/app/styles.css").text
    assert ".idx-card .vc-line .clause" in styles


def test_index_card_shows_two_to_three_lines(client):
    """索引卡正文取前 2~3 句（leadLines），不再只显示一句。"""
    app = client.get("/app/app.js").text
    fn = app[app.index("function leadLines("):app.index("const MATCH_LABEL")]
    assert "groupIntoLines(paragraphs)" in fn
    assert "i < 3" in fn                    # 最多 3 句
    assert "picked.length >= 2" in fn       # 至少 2 句
    assert "32" in fn                       # 净字数预算，避免长句过长
