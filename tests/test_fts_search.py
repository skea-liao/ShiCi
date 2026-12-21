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
    """v0.36.0 性能修复：FTS 检索走 MATCH 索引而非 LIKE 全表扫描。

    992 万行的库上 `column LIKE '%q%'` 是 1.1s 全表扫，`MATCH` 是毫秒级。
    这里做源码级断言，防止未来误改回 LIKE 导致搜索再次变慢。
    """
    from scripts.poetry_search import VerseIndex
    import inspect

    src = inspect.getsource(VerseIndex._fts_rows)
    assert "MATCH ?" in src, "FTS 检索必须用 MATCH 走 trigram 索引"
    assert "len(q) < 3" in src, "短查询需识别 trigram 无法匹配的边界"
    assert "dynasty" in src, "单字朝代需保留 LIKE 回退（trigram 不索引 <3 字）"

    # 搜索主流程：模糊变体限流（有 FTS 只跑 1 轮），避免冷启动 57s
    search_src = inspect.getsource(VerseIndex.search)
    assert "rounds = 1 if self._fts_table else 3" in search_src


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
