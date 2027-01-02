"""朝代页代表诗人：编辑名单优先于作品数量，回退时也剔除「不详」「无名氏」这类署名。"""

from __future__ import annotations

import json
import sqlite3

from server import dynasty_poets


def _add_poems(path, dynasty, author, n):
    conn = sqlite3.connect(path)
    for i in range(n):
        conn.execute(
            "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
            "VALUES (?, ?, 'shi', ?, ?, ?, ?, ?, 0)",
            (
                f"p_{dynasty}_{author}_{i}",
                dynasty,
                author,
                f"诗{i}",
                json.dumps([f"{author}句{i}。"], ensure_ascii=False),
                author,
                f"诗{i}",
            ),
        )
    conn.commit()
    conn.close()


def test_is_person_filters_placeholder_signatures():
    for name in ("不详", "不詳", "无名氏", "无名", "两汉乐府", "诗经", "阙名", "", "   "):
        assert not dynasty_poets.is_person(name), name
    for name in ("李白", "屈大均", "纳兰性德", "元好问"):
        assert dynasty_poets.is_person(name), name


def test_curated_order_overrides_volume(client, db_file):
    """唐朝代表诗人按文学史名单排，齐己、皎然这类高产与「不详」不应挤进榜。"""
    _add_poems(db_file, "唐", "齐己", 5)
    _add_poems(db_file, "唐", "不详", 9)
    _add_poems(db_file, "唐", "杜甫", 1)

    body = client.get("/api/v1/dynasties/唐").json()
    assert body["poets_order"] == "curated"
    authors = [p["author"] for p in body["poets"]]
    assert "齐己" not in authors and "不详" not in authors
    assert authors == ["李白", "杜甫"]
    assert body["poets"][1]["count"] == 1


def test_fallback_filters_non_person_and_caps(client, db_file):
    """名单外朝代回退按作品数，但剔除无名氏/不详，且只取前 20 位。"""
    _add_poems(db_file, "测试朝", "王氏甲", 3)
    _add_poems(db_file, "测试朝", "王氏乙", 1)
    _add_poems(db_file, "测试朝", "无名氏", 10)
    _add_poems(db_file, "测试朝", "不详", 8)

    body = client.get("/api/v1/dynasties/测试朝").json()
    assert body["poets_order"] == "count"
    assert [p["author"] for p in body["poets"]] == ["王氏甲", "王氏乙"]


def test_tang_curated_list_has_core_greats_and_no_monks():
    tang = dynasty_poets.order_for("唐")
    for name in ("李白", "杜甫", "白居易", "王维", "李商隐", "杜牧"):
        assert name in tang
    for name in ("齐己", "贯休", "皎然", "不详", "陆龟蒙", "姚合"):
        assert name not in tang


def test_frontend_shows_poets_order_by_source():
    with open("web/app.js", encoding="utf-8") as fh:
        app = fh.read()
    assert "data.poets_order === 'curated' ? '按文学史' : '按作品数'" in app
