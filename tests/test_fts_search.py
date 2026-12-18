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
