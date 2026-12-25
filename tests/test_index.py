"""朝代/作者索引：API 结构、名篇优先排序、署名可点前端断言。"""

from __future__ import annotations

import sqlite3

from scripts.poetry_search import VerseIndex, fold_key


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
    """名篇首句命中公认榜单时排在最前（fame 全 0 的数据下靠榜单提权）。"""
    famous = {"title": "静夜思", "content": "床前明月光，疑是地上霜。", "author": "李白", "poem_id": "f"}
    obscure = {"title": "雨", "content": "风师挟帝令，", "author": "李白", "poem_id": "o"}
    assert VerseIndex._fame_key(famous) < VerseIndex._fame_key(obscure)


def test_famous_rank_folds_traditional_and_checks_author():
    """繁体首句按繁转简归一后能命中，且集句借用他家首句不提权。"""
    assert VerseIndex._famous_rank("國破山河在，城春草木深。", "杜甫") < VerseIndex._FAMOUS_RANK_MISS
    assert VerseIndex._famous_rank("國破山河在，城春草木深。", "某宋人") == VerseIndex._FAMOUS_RANK_MISS
    assert VerseIndex._famous_rank("明月几时有，把酒问青天。", "苏轼") < VerseIndex._famous_rank(
        "莫听穿林打叶声。", "苏轼"
    )


def test_famous_leaderboard_covers_major_poets():
    """公认名篇榜单覆盖主要大家，且组内按知名度顺序。"""
    board = VerseIndex._FAMOUS_BY_AUTHOR
    for author in ("杜甫", "李白", "苏轼", "王维", "白居易", "李清照", "辛弃疾", "陆游"):
        assert board[author]
    assert VerseIndex._famous_rank("国破山河在", "杜甫") < VerseIndex._famous_rank("丞相祠堂何处寻", "杜甫")
    assert VerseIndex._famous_rank("明月几时有", "苏轼") < VerseIndex._famous_rank("横看成岭侧成峰", "苏轼")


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


def test_search_dedupes_whole_and_half_line_versions(client, db_file):
    """检索结果合并整句版/半句版：同一首诗不同 poem_id 只出现一次。"""
    _add_verse(db_file, "v_half", "p_jingyesi_half", "唐", "李白", "静夜思", 0, "床前明月光，")
    resp = client.get("/api/v1/verses/search?q=李白&limit=10")
    assert resp.status_code == 200
    items = resp.json()["items"]
    jingyesi = [it for it in items if it["title"] == "静夜思"]
    assert len(jingyesi) == 1
    assert jingyesi[0]["poem_id"] == "p_test_jingyesi"   # 保留首句更完整的版本
    assert len({it["poem_id"] for it in items}) == len(items)


def test_fold_key_traditional_simplified_same():
    """繁简归一指纹：繁体刻本版与简体整理版应归一为同一键。"""
    assert fold_key("單車欲問邊，屬國過居延。") == fold_key("单车欲问边，属国过居延。")


def test_dedupe_first_rows_traditional_variant():
    """同一首诗的繁简双版本（poem_id 不同）应按归一指纹去重，不重复展示。"""
    rows = [
        {"poem_id": "trad", "title": "使至塞上", "content": "單車欲問邊，屬國過居延。", "author": "王维"},
        {"poem_id": "simp", "title": "使至塞上", "content": "单车欲问边，属国过居延。", "author": "王维"},
        {"poem_id": "other", "title": "凉州词", "content": "黄河远上白云间。", "author": "王之涣"},
    ]
    kept = VerseIndex._dedupe_first_rows(rows)
    assert "other" in kept
    # trad / simp 只保留一个（繁简归一后互为前缀）
    assert ("trad" in kept) != ("simp" in kept)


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
    """v0.62.0 索引卡与全站诗句卡统一为公共树卡版式（poemCard），不再显示半句。"""
    app = client.get("/app/app.js").text
    # idxPoemCard 委托 poemCard，整句补全打头 + 后续句预览
    fn = app[app.index("function idxPoemCard("):app.index("function indexHead(")]
    assert "poemCard(item" in fn
    assert "nextLinesPreview(item, 2)" in fn
    # poemCard 内 data-focus 用补全整句，保证点开弹层高亮定位
    pcard = app[app.index("function poemCard("):app.index("// 兼容薄包装")]
    assert "data-focus=" in pcard and "fullLine(item)" in pcard
    styles = client.get("/app/styles.css").text
    assert ".node .seed{" in styles and "border-bottom:1px dashed var(--line)" in styles


def test_index_card_shows_about_one_line(client):
    """所有索引卡的诗句预览：接近一行、按完整语义句累加、断在完整句边界。"""
    app = client.get("/app/app.js").text
    fn = app[app.index("function leadLines("):app.index("const MATCH_LABEL")]
    assert "groupIntoLines(paragraphs)" in fn
    assert "const LIMIT = 16" in fn              # 接近一行的净字数上限
    assert "for (const line of grouped)" in fn   # 按完整语义句逐个累加（非逗号分句）
    assert "net + step > LIMIT" in fn            # 加下一整句会超行就停
    assert "out += line" in fn                   # 整句拼接，不切断
    assert "clauses" not in fn                   # 不再按逗号级 clause 累加（会停在半句）

    css = client.get("/app/styles.css").text
    assert ".idx-card .vc-line{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}" in css  # 单行兜底
    assert ".poem-sheet-lines" in css  # 弹层看全文，不受单行约束


def test_lead_lines_breaks_at_complete_sentence(client):
    """行为测试：直接执行 leadLines，验证停在完整语义句而非逗号半句（用户反馈场景）。"""
    import json
    import subprocess

    app = client.get("/app/app.js").text
    netlen = app[app.index("const netLen ="):app.index("function groupIntoLines(")]
    grouped = app[app.index("function groupIntoLines("):app.index("function clauseSpans(")]
    lead = app[app.index("function leadLines("):app.index("const MATCH_LABEL")]
    script = netlen + grouped + lead + r"""
const cases = {
  half: ['行歌春满路，','坐歌春满园。','花前人自乐，','林下自忘归。'],
  five: ['国破山河在，','城春草木深。','感时花溅泪，','恨别鸟惊心。'],
  seven: ['莫听穿林打叶声，','何妨吟啸且徐行。','竹杖芒鞋轻胜马，','谁怕？','一蓑烟雨任平生。'],
};
const out = {};
for (const k of Object.keys(cases)) out[k] = leadLines(cases[k]);
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout)
    # 用户图场景：必须停在两句完整句，结尾是句号，不能是「花前人自乐，」半句
    assert out["half"] == "行歌春满路，坐歌春满园。"
    assert not out["half"].endswith("，")
    for key in ("half", "five", "seven"):
        assert out[key], key
        assert out[key][-1] in "。！？", (key, out[key])  # 都收在完整语义句边界


def test_imagery_card_shows_author(client):
    """v0.62.0 统一公共树卡：署名行一律带作者，索引页不再区分维度。"""
    app = client.get("/app/app.js").text
    assert "idxPoemCard(it, true)" in app       # 意象页仍传 withAuthor（兼容签名）
    assert "items.map((it) => idxPoemCard(it))" in app
    assert "featured.map((it) => idxPoemCard(it))" in app
    pcard = app[app.index("function poemCard("):app.index("// 兼容薄包装")]
    assert "item.author" in pcard and "disp(byline)" in pcard


def test_author_alias_merges_courtesy_name(client, db_file):
    """v0.34.2：点「陶渊明」能合并「陶潜」的作品，不再只显示 1 篇散文。"""
    # 夹具库默认只有李白；给「陶潜」补两首，模拟真实库以字行署名
    _add_verse(db_file, "v_taoqian_1", "p_tao_1", "魏晋", "陶潜", "归园田居", 0, "种豆南山下，草盛豆苗稀。")
    _add_verse(db_file, "v_taoqian_2", "p_tao_2", "魏晋", "陶潜", "饮酒", 0, "结庐在人境，而无车马喧。")
    # 补一篇以号行署名的散文（复现用户看到的「陶渊明 共1首」）
    _add_verse(db_file, "v_taoyuanming", "p_tao_3", "魏晋", "陶渊明", "桃花源记", 0, "晋太元中，武陵人捕鱼为业。")

    resp = client.get("/api/v1/authors/%E9%99%B6%E6%B8%8A%E6%98%8E")  # 陶渊明
    assert resp.status_code == 200
    body = resp.json()
    assert body["author"] == "陶渊明"
    # 陶潜 2 首 + 陶渊明 1 首，共 3 首（不再只有 1 首）
    assert body["total"] == 3
    titles = {it["title"] for it in body["items"]}
    assert {"归园田居", "饮酒", "桃花源记"} <= titles

    # 从「陶潜」进入也归一到同一规范名、同样 3 首
    resp2 = client.get("/api/v1/authors/%E9%99%B6%E6%BD%9C")  # 陶潜
    assert resp2.json()["total"] == 3
    assert resp2.json()["author"] == "陶渊明"


def test_author_alias_merges_traditional(client, db_file):
    """v0.34.2：繁简双署名（王维/王維）合并到同一作者页，显示简体规范名。"""
    _add_verse(db_file, "v_wang_s", "p_wang_1", "唐", "王维", "山居秋暝", 0, "空山新雨后，天气晚来秋。")
    _add_verse(db_file, "v_wang_t", "p_wang_2", "唐", "王維", "相思", 0, "紅豆生南國，春來發幾枝。")

    # 从简体进入
    r = client.get("/api/v1/authors/%E7%8E%8B%E7%BB%B4").json()  # 王维
    assert r["author"] == "王维"
    assert r["total"] == 2
    # 从繁体进入
    r2 = client.get("/api/v1/authors/%E7%8E%8B%E7%B6%AD").json()  # 王維
    assert r2["author"] == "王维"
    assert r2["total"] == 2


def test_author_map_uses_t2s_not_s2t(client, db_file):
    """繁体查询走 t2s 归一到简体规范名，返回数据不依赖猜测繁体写法。"""
    idx = VerseIndex(db_file)
    try:
        canon, variants = idx.author_variants("劉禹錫")
        assert canon == "刘禹锡"
        assert "刘禹锡" in variants and "劉禹錫" in variants
    finally:
        idx.close()


def test_search_author_name_prefers_famous_poems(db_file):
    """v0.64.0：搜作者名时名篇优先，不再被单字标题冷僻诗霸榜。

    库内 fame 全 0，原诗名查询按 LENGTH(title_simple) ASC 取前 N，
    只捞到《闷》《麂》这类单字标题辑佚诗；3b 分支按 _fame_key
    补入作者名篇首句，让「春望/春夜喜雨」排在冷僻诗之前。
    """
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
        "VALUES ('p_dufu_men','唐','shi','杜甫','闷','[\"瘴疠浮三蜀，\"]','杜甫','闷',0)"
    )
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
        "VALUES ('p_dufu_chunwang','唐','shi','杜甫','春望','[\"国破山河在，\"]','杜甫','春望',0)"
    )
    conn.commit()
    conn.close()
    _add_verse(db_file, "v_dufu_men", "p_dufu_men", "唐", "杜甫", "闷", 0, "瘴疠浮三蜀，")
    _add_verse(db_file, "v_dufu_chunwang", "p_dufu_chunwang", "唐", "杜甫", "春望", 0, "国破山河在，")

    idx = VerseIndex(db_file)
    try:
        hits = idx.search("杜甫", limit=10, fuzzy=True)
        assert hits and hits[0]["title"] == "春望", "名篇《春望》应排在《闷》之前"
    finally:
        idx.close()


def test_search_short_exact_refrain_not_on_top(db_file):
    """v0.64.0：二字叠句 exact 命中（如「明月。」）不压过名篇/诗名命中。"""
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
        "VALUES ('p_diaoling','宋','ci','曹勋','明月词','[\"明月。\"]','曹勋','明月词',0)"
    )
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
        "VALUES ('p_shui','宋','ci','苏轼','水调歌头','[\"明月几时有，\"]','苏轼','水调歌头',0)"
    )
    conn.commit()
    conn.close()
    _add_verse(db_file, "v_diaoling", "p_diaoling", "宋", "曹勋", "明月词", 0, "明月。")
    _add_verse(db_file, "v_shui", "p_shui", "宋", "苏轼", "水调歌头", 0, "明月几时有，")

    idx = VerseIndex(db_file)
    try:
        hits = idx.search("明月", limit=10, fuzzy=True)
        assert hits and hits[0]["title"] != "明月词", "「明月。」叠句不应霸榜"
    finally:
        idx.close()


def test_search_imagery_recovers_famous_verses(db_file):
    """v0.64.0：搜意象词「明月」时，名篇首句种子补召回让名句进入候选。

    前缀 LIMIT 易被叠句/冷门诗占满，2b 分支对包含 q 的名篇种子单独取回，
    使「明月几时有」等教材名篇不至于落到截断之外。
    """
    conn = sqlite3.connect(db_file)
    for pid, title, content in [
        ("p_mingyue", "明月词", "明月。"),
        ("p_shuidiao", "水调歌头", "明月几时有，把酒问青天。"),
    ]:
        conn.execute(
            "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
            "VALUES (?,?,?,?,?,?,?,?,0)",
            (pid, "宋", "ci", "苏轼", title, f'["{content}"]', "苏轼", title),
        )
    conn.commit()
    conn.close()
    _add_verse(db_file, "v_mingyue", "p_mingyue", "宋", "苏轼", "明月词", 0, "明月。")
    _add_verse(db_file, "v_shuidiao", "p_shuidiao", "宋", "苏轼", "水调歌头", 0, "明月几时有，把酒问青天。")

    idx = VerseIndex(db_file)
    try:
        hits = idx.search("明月", limit=10, fuzzy=True)
        titles = [h["title"] for h in hits]
        assert "水调歌头" in titles, "名篇「明月几时有」应被补召回进候选"
    finally:
        idx.close()


def test_search_offset_pagination_no_overlap(client, db_file):
    """v0.89.8：搜索支持 offset 分页，「加载更多」与上一页不重复。"""
    first = client.get("/api/v1/verses/search?q=测试诗句&limit=5&offset=0").json()["items"]
    second = client.post(
        "/api/v1/verses/search", json={"q": "测试诗句", "limit": 5, "offset": 5}
    ).json()["items"]
    assert len(first) == 5 and len(second) == 5
    assert not ({i["poem_id"] for i in first} & {i["poem_id"] for i in second})


def test_famous_seed_row_requires_author_match(db_file):
    """v0.89.8：锚点名句（如「对酒当歌」）优先取种子作者原篇，不被仿作挤掉。"""
    from scripts.poetry_search import VerseIndex

    index = VerseIndex(db_file)
    try:
        row = index.famous_seed_row("床前明月光")
        assert row is not None and row["author"] == "李白" and row["poem_id"] == "p_test_jingyesi"
    finally:
        index.close()
