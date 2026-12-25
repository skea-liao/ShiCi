"""整诗全文 / 多字段模糊检索（FTS5 trigram）验收测试。

覆盖用户反馈的三类问题：
- 跨句组合：「兴百姓苦」这类被切句拆散的词组要能命中整诗。
- 标点不敏感：「兴，百姓苦」与「兴百姓苦」等价。
- 多字段：按诗名、作者、朝代都能查到。
"""

from __future__ import annotations

import sqlite3


def _build_fts(db_file):
    from scripts import poem_fts

    conn = sqlite3.connect(str(db_file))
    try:
        # 夹具是简体，无需 t2s；rebuild 会去标点并把全诗连写。
        poem_fts.rebuild(conn, t2s=None, progress=None)
    finally:
        conn.close()


def test_fulltext_cross_line(db_file):
    """跨句组合：单句里不连续，整诗连写后连续，应命中。"""
    from scripts.poetry_search import VerseIndex

    _build_fts(db_file)
    index = VerseIndex(db_file)
    try:
        # 「地上霜举头望」跨两句（床前明月光疑是地上霜 | 举头望明月低头思故乡）
        hits = index.search("地上霜举头望", limit=3)
        assert hits, "跨句组合应命中整诗"
        assert hits[0]["poem_id"] == "p_test_jingyesi"
        assert hits[0]["match"] == "fulltext"
    finally:
        index.close()


def test_fulltext_punctuation_insensitive(db_file):
    """标点不敏感：带标点的查询与不带标点的查询命中一致。"""
    from scripts.poetry_search import VerseIndex

    _build_fts(db_file)
    index = VerseIndex(db_file)
    try:
        a = index.search("地上霜，举头望", limit=3)
        b = index.search("地上霜举头望", limit=3)
        assert a and b
        assert [x["verse_id"] for x in a] == [x["verse_id"] for x in b]
    finally:
        index.close()


def test_multifield_author_dynasty_title(db_file):
    """按作者、朝代、诗名都能查到（多字段检索）。"""
    from scripts.poetry_search import VerseIndex

    _build_fts(db_file)
    index = VerseIndex(db_file)
    try:
        author = index.search("李白", limit=3)
        assert author and author[0]["poem_id"] == "p_test_jingyesi"
        assert author[0]["match"] in ("author", "poem")

        dynasty = index.search("唐", limit=3)
        assert dynasty and dynasty[0]["poem_id"] == "p_test_jingyesi"
        assert dynasty[0]["match"] in ("dynasty", "fulltext")

        title = index.search("静夜思", limit=3)
        assert title and title[0]["poem_id"] == "p_test_jingyesi"
        assert title[0]["match"] in ("title", "poem")
    finally:
        index.close()


def test_fulltext_via_api(client, db_file):
    """API 层：POST /verses/search 也能走整诗全文检索。"""
    _build_fts(db_file)
    body = client.post(
        "/api/v1/verses/search",
        json={"q": "地上霜举头望", "limit": 3, "include": "poem"},
    ).json()
    assert body["items"]
    assert body["items"][0]["poem"]["poem_id"] == "p_test_jingyesi"


def test_cross_line_carrier_is_relevant_not_first_line(db_file):
    """跨句命中标红须落到相关句，不能误标到无关首句（用户反馈：兴百姓苦→峰峦如聚）。"""
    import json
    import sqlite3

    from scripts.poetry_search import VerseIndex

    pid = "p_test_shanpo"
    title = "山坡羊 潼关怀古"
    paras = ["峰峦如聚，兴，百姓苦，亡，百姓苦。"]

    def verse(vid, line_no, content, normalized):
        return (
            vid, pid, "元", "qu", "张养浩", title, line_no,
            content, normalized, len(normalized), content, normalized, 0.9,
        )

    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """INSERT INTO poem (id, dynasty, kind, author, title, paragraphs,
                             author_simple, title_simple, fame)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (pid, "元", "qu", "张养浩", title, json.dumps(paras, ensure_ascii=False),
         "张养浩", title, 0.9),
    )
    conn.executemany(
        """INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no,
                              content, normalized, char_len, content_simple,
                              normalized_simple, fame)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            verse("v_sp1", 0, "峰峦如聚，", "峰峦如聚"),
            verse("v_sp2", 1, "兴，", "兴"),
            verse("v_sp3", 2, "百姓苦，", "百姓苦"),
        ],
    )
    conn.commit()
    conn.close()

    _build_fts(db_file)
    index = VerseIndex(db_file)
    try:
        hits = index.search("兴百姓苦", limit=3)
        assert hits, "跨句组合应命中整诗"
        assert hits[0]["poem_id"] == pid
        assert hits[0]["match"] == "fulltext"
        # 核心：展示载体（决定标红）应是相关句「百姓苦，」，而非无关首句「峰峦如聚，」
        assert hits[0]["content"] != "峰峦如聚，"
        assert "百姓苦" in hits[0]["content"]
    finally:
        index.close()


def test_fts_uses_match_for_speed():
    """性能回归（v0.36.0 + v0.74.0）：搜索全程不得有全表 LIKE / 通配扫描。

    - FTS 检索用 MATCH 走 trigram 索引，短查询不再回退 FTS 虚表 LIKE；
    - 诗名/作者精确与前缀走 poem 索引，子串交给 FTS；
    - 异文近似走 trigram 分块召回，不再用 `%pattern%` 全表扫 992 万行；
    - suggest/top_verses 优先走推荐句池 verse_pick。
    """
    import inspect
    from scripts.poetry_search import VerseIndex

    fts_src = inspect.getsource(VerseIndex._fts_rows)
    assert "MATCH ?" in fts_src, "FTS 检索必须用 MATCH 走 trigram 索引"
    assert "len(q) < 3" in fts_src, "短查询需识别 trigram 无法匹配的边界"
    assert "LIKE ?" not in fts_src, "不得在 FTS 虚表上做 LIKE 全表扫描"

    poem_src = inspect.getsource(VerseIndex._poem_index_rows)
    assert "title_simple = ?" in poem_src and "LIKE ? ESCAPE" in poem_src
    assert "%{" not in poem_src, "诗名/作者不得用前导通配 LIKE 全表扫描"

    variant_src = inspect.getsource(VerseIndex._add_variant_fts)
    assert "MATCH ?" in variant_src and "ORDER BY rank" in variant_src
    search_src = inspect.getsource(VerseIndex.search)
    assert "_add_variant_fts" in search_src, "有 FTS 时异文走 trigram 召回"
    assert "_poem_index_rows" in search_src and "_dynasty_poem_rows" in search_src

    suggest_src = inspect.getsource(VerseIndex.suggest)
    top_src = inspect.getsource(VerseIndex.top_verses)
    assert "self._pick_table" in suggest_src and "self._pick_table" in top_src


def test_variant_search_via_trigram(db_file):
    """v0.74.0：异文/错一字查询走 FTS trigram 分块召回，不再通配 LIKE 全表扫描。"""
    from scripts.poetry_search import VerseIndex

    _build_fts(db_file)
    index = VerseIndex(db_file)
    try:
        # 与「床前明月光疑是地上霜」仅差一字，且不是前缀/精确命中
        hits = index.search("床前明月光疑是地上雪", limit=3)
        assert hits, "差一字应经 trigram 近似召回"
        assert hits[0]["match"] == "variant"
        assert hits[0]["poem_id"] == "p_test_jingyesi"
    finally:
        index.close()


def test_suggest_and_top_use_pick_pool(db_file):
    """v0.74.0：有 verse_pick 推荐句池时，suggest/top_verses 走小表而非扫 verse。"""
    import sqlite3
    from scripts.poetry_search import VerseIndex

    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """CREATE TABLE verse_pick (
            id TEXT PRIMARY KEY, poem_id TEXT NOT NULL, dynasty TEXT NOT NULL,
            author TEXT NOT NULL, title TEXT NOT NULL, line_no INTEGER NOT NULL,
            content TEXT NOT NULL, content_simple TEXT NOT NULL DEFAULT '',
            normalized_simple TEXT NOT NULL DEFAULT '', fame REAL NOT NULL DEFAULT 0
        )"""
    )
    conn.execute(
        "INSERT INTO verse_pick VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("v_pick", "p_pick", "宋", "苏轼", "水调歌头", 0, "明月几时有，", "明月几时有，", "明月几时有", 0.5),
    )
    conn.commit()
    conn.close()

    index = VerseIndex(db_file)
    try:
        items, matched = index.suggest(["明月"], limit=2)
        assert items and items[0]["verse_id"] == "v_pick"
        assert matched == ["明月"]
        top = index.top_verses(2)
        assert top and top[0]["verse_id"] == "v_pick"
    finally:
        index.close()


def test_health_db_counts_cached():
    """v0.36.0：health 的诗/句总数按 db 缓存，不再每次 COUNT(*) 扫 992 万行。"""
    import inspect
    from server import main

    assert hasattr(main, "_db_counts"), "应有缓存的计数函数"
    src = inspect.getsource(main._db_counts)
    assert "lru_cache" in inspect.getsource(main) or "lru_cache" in src
    health_src = inspect.getsource(main.health)
    assert "_db_counts" in health_src
    assert "SELECT COUNT(*)" not in health_src, "health 内不应有直接 COUNT(*)"


def test_health_counts_disk_cache_survives_restart(db_file, monkeypatch):
    """v0.40.0：冷启动（清进程内 lru_cache）后从磁盘缓存读计数，不再全表 COUNT。"""
    import sqlite3
    from server import main

    path = str(db_file)
    # 先真实算一次，落盘
    main._db_counts.cache_clear()
    counts = main._db_counts(path)
    assert counts == (41, 82)
    cache_file = main._count_cache_path(path)
    assert cache_file.exists(), "计数应落盘"

    # 模拟全新进程：清 lru_cache，并让 sqlite3.connect 一调用就失败；
    # 若仍走 COUNT 则会抛错，命中磁盘缓存则应直接返回。
    main._db_counts.cache_clear()

    def boom(*a, **k):
        raise AssertionError("命中磁盘缓存时不应连接数据库做 COUNT(*)")

    monkeypatch.setattr(sqlite3, "connect", boom)
    assert main._db_counts(path) == counts


def test_health_counts_disk_cache_invalidated_on_size_change(db_file, monkeypatch):
    """v0.40.0：库文件大小变化（重新导入数据）后缓存失效并重新 COUNT。"""
    import sqlite3
    from server import main

    path = str(db_file)
    main._db_counts.cache_clear()
    assert main._db_counts(path) == (41, 82)
    cache_file = main._count_cache_path(path)
    raw = __import__("json").loads(cache_file.read_text(encoding="utf-8"))
    assert raw["size"] == __import__("os").path.getsize(path)

    # 篡改缓存里的 size，模拟库已变化
    raw["size"] += 1
    cache_file.write_text(__import__("json").dumps(raw), encoding="utf-8")
    main._db_counts.cache_clear()

    # 失效后必须重新 COUNT（这里 sqlite3.connect 恢复真实实现）
    assert main._db_counts(path) == (41, 82)


def _insert_poem(conn, pid, author, title, lines):
    import json

    from scripts.poetry_search import fold_key

    conn.execute(
        "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, "
        "source_id, author_simple, title_simple) VALUES (?, '宋', 'ci', ?, ?, ?, '', ?, ?)",
        (pid, author, title, json.dumps(lines, ensure_ascii=False), author, title),
    )
    for n, line in enumerate(lines):
        norm = fold_key(line)
        conn.execute(
            "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, "
            "content, normalized, char_len, content_simple, normalized_simple) "
            "VALUES (?, ?, '宋', 'ci', ?, ?, ?, ?, ?, ?, ?, ?)",
            (f"v_{pid}_{n}", pid, author, title, n, line, norm, len(norm), line, norm),
        )
    conn.commit()


def test_single_char_famous_poem_not_buried_by_title_hits(db_file):
    """v0.89.4：搜单字「酒」时，正文含字的名篇排在《酒》类短标题诗之前。"""
    import sqlite3

    from scripts.poetry_search import VerseIndex

    conn = sqlite3.connect(str(db_file))
    try:
        _insert_poem(conn, "p_test_wine", "张三", "酒", ["美酒一杯人自醉。"])
        _insert_poem(
            conn, "p_test_shuidiao", "苏轼", "水调歌头",
            ["明月几时有，把酒问青天。", "不知天上宫阙，今夕是何年。"],
        )
    finally:
        conn.close()

    index = VerseIndex(db_file)
    try:
        hits = index.search("酒", limit=5)
        pids = [h["poem_id"] for h in hits]
        assert "p_test_shuidiao" in pids, "正文含「酒」的名篇应被召回"
        assert pids[0] == "p_test_shuidiao", "名篇应排在《酒》类标题诗之前"
        assert "p_test_wine" in pids, "标题命中的诗仍应保留在结果中"
        assert hits[0]["content"].find("把酒问青天") >= 0
    finally:
        index.close()


def test_famous_seed_prefers_author_original_complete_couplet(db_file):
    """v0.92.2：「秦时明月汉时关」取王昌龄《出塞》整句，不被冷门仿作与半句占位。"""
    from scripts.poetry_search import VerseIndex

    conn = sqlite3.connect(str(db_file))
    try:
        _insert_poem(
            conn, "p_gaishan", "不詳", "雜曲歌辭 蓋羅縫 一",
            ["秦時明月漢時關，萬里征人尚未還。"],
        )
        _insert_poem(
            conn, "p_chusai_full", "王昌齡", "出塞二首 一",
            ["秦時明月漢時關，萬里長征人未還。"],
        )
        _insert_poem(
            conn, "p_chusai_half", "王昌龄", "出塞二首 其一",
            ["秦时明月汉时关，", "万里长征人未还。"],
        )
    finally:
        conn.close()

    index = VerseIndex(db_file)
    try:
        row = index.famous_seed_row("秦时明月汉时关")
        assert row is not None
        assert row["poem_id"] == "p_chusai_full"
        assert row["author"] in ("王昌齡", "王昌龄")
        assert "長征人未還" in row["content"] or "长征人未还" in row["content"]
    finally:
        index.close()


def test_anchored_imagery_moon_uses_wang_changling_chusai(db_file):
    """v0.92.2：未订阅冷启动「月」意象里，秦时明月汉时关是王昌龄《出塞》。"""
    from server.discover import _anchored_verses
    from scripts.poetry_search import VerseIndex, fold_key

    conn = sqlite3.connect(str(db_file))
    try:
        _insert_poem(
            conn, "p_gaishan", "不詳", "雜曲歌辭 蓋羅縫 一",
            ["秦時明月漢時關，萬里征人尚未還。"],
        )
        _insert_poem(
            conn, "p_chusai_full", "王昌齡", "出塞二首 一",
            ["秦時明月漢時關，萬里長征人未還。"],
        )
        _insert_poem(
            conn, "p_chusai_half", "王昌龄", "出塞二首 其一",
            ["秦时明月汉时关，", "万里长征人未还。"],
        )
    finally:
        conn.close()

    index = VerseIndex(db_file)
    try:
        rows = _anchored_verses(index, ["月"], 10)
    finally:
        index.close()
    hit = [r for r in rows if "秦时明月汉时关" in fold_key(r["content"] or "")]
    assert hit, "「月」锚点应包含秦时明月汉时关"
    assert hit[0]["poem_id"] == "p_chusai_full"
    assert hit[0]["author"] in ("王昌齡", "王昌龄")
    assert hit[0]["title"].startswith("出塞")


def test_famous_seed_completes_half_line_couplet(db_file):
    """v0.92.3：半句拆行刻本（曹操《短歌行》「对酒当歌，」）补全成整联。"""
    from scripts.poetry_search import VerseIndex

    conn = sqlite3.connect(str(db_file))
    try:
        _insert_poem(
            conn, "p_duange", "曹操", "短歌行",
            ["对酒当歌，", "人生几何！", "譬如朝露，", "去日苦多。"],
        )
    finally:
        conn.close()

    index = VerseIndex(db_file)
    try:
        row = index.famous_seed_row("对酒当歌")
        assert row is not None
        assert row["poem_id"] == "p_duange"
        assert row["content"] == "对酒当歌，人生几何！"
    finally:
        index.close()


def test_non_seed_anchor_prefers_complete_couplet(db_file):
    """v0.92.3：无种子锚点（举杯邀明月）取李白整联，不被冷门半句挤掉。"""
    from server.discover import _anchored_verses
    from scripts.poetry_search import VerseIndex, fold_key

    conn = sqlite3.connect(str(db_file))
    try:
        _insert_poem(
            conn, "p_yuexia", "李白", "月下独酌四首 一",
            ["花间一壶酒，独酌无相亲。", "举杯邀明月，对影成三人。"],
        )
        _insert_poem(conn, "p_zuige", "蒲寿宬", "醉歌", ["举杯邀明月，"])
    finally:
        conn.close()

    index = VerseIndex(db_file)
    try:
        rows = _anchored_verses(index, ["月"], 10)
    finally:
        index.close()
    hit = [r for r in rows if "举杯邀明月" in fold_key(r["content"] or "")]
    assert hit
    assert hit[0]["poem_id"] == "p_yuexia"
    assert hit[0]["author"] == "李白"
