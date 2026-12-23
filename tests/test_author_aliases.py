"""常用名人别称转换识别：作者页归一 + 正文线索归一。"""

from __future__ import annotations

import sqlite3

from scripts.poetry_search import AUTHOR_ALIAS_GROUPS, AUTHOR_ALIAS_MAP
from server.clues import build_context, extract_clues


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


def test_common_alias_map_points_to_canonical():
    """常用别称都指向库内规范名，且简繁均登记。"""
    assert AUTHOR_ALIAS_MAP["唐伯虎"] == "唐寅"
    assert AUTHOR_ALIAS_MAP["苏东坡"] == "苏轼"
    assert AUTHOR_ALIAS_MAP["蘇東坡"] == "苏轼"
    assert AUTHOR_ALIAS_MAP["李太白"] == "李白"
    assert AUTHOR_ALIAS_MAP["郑板桥"] == "郑燮"
    assert AUTHOR_ALIAS_MAP["陶潜"] == "陶渊明"
    # 库内另有宋人「李义山」，不得并入李商隐
    assert AUTHOR_ALIAS_MAP.get("李义山") is None
    # 组首即库内规范名
    assert all(AUTHOR_ALIAS_MAP.get(g[0]) == g[0] for g in AUTHOR_ALIAS_GROUPS)


def test_author_page_merges_alias(client, db_file):
    """点「唐伯虎」「苏东坡」都能展开规范名下的全部作品。"""
    _add_verse(db_file, "v_tangyin_1", "p_ty_1", "明", "唐寅", "桃花庵歌", 0, "桃花坞里桃花庵。")
    _add_verse(db_file, "v_tangyin_2", "p_ty_2", "明", "唐寅", "一剪梅", 0, "晓看天色暮看云。")
    _add_verse(db_file, "v_sushi_1", "p_ss_1", "宋", "苏轼", "水调歌头", 0, "明月几时有。")

    r1 = client.get("/api/v1/authors/%E5%94%90%E4%BC%AF%E8%99%8E")  # 唐伯虎
    assert r1.status_code == 200
    assert r1.json()["author"] == "唐寅"
    assert r1.json()["total"] == 2
    assert {it["title"] for it in r1.json()["items"]} == {"桃花庵歌", "一剪梅"}

    r2 = client.get("/api/v1/authors/%E8%8B%8F%E4%B8%9C%E5%9D%A1")  # 苏东坡
    assert r2.status_code == 200
    assert r2.json()["author"] == "苏轼"
    assert r2.json()["total"] == 1

    r3 = client.get("/api/v1/authors/%E8%98%87%E6%9D%B1%E5%9D%A1")  # 繁体 蘇東坡
    assert r3.json()["author"] == "苏轼"
    assert r3.json()["total"] == 1


def test_clues_normalize_alias_to_canonical(db_file):
    """正文写别称时，作者线索归一为规范名，而非别称本身。"""
    ctx = build_context(str(db_file))
    values = [x["value"] for x in extract_clues("读唐伯虎的桃花庵，又念苏东坡的水调歌头", ctx)]
    assert "唐寅" in values
    assert "苏轼" in values
    assert "唐伯虎" not in values
    assert "苏东坡" not in values


def test_clues_avoid_short_alias_false_positive(db_file):
    """两字泛字号（山谷/白石等）不进正文作者线索，避免误报。"""
    ctx = build_context(str(db_file))
    values = [x["value"] for x in extract_clues("山谷里有白石", ctx)]
    assert "黄庭坚" not in values
    assert "姜夔" not in values


def test_clues_endpoint_normalizes_alias(client):
    """线索预览接口同样归一。"""
    resp = client.post("/api/v1/clues/extract", json={"text": "苏东坡与唐伯虎"})
    assert resp.status_code == 200
    values = [x["value"] for x in resp.json()["items"]]
    assert "苏轼" in values and "唐寅" in values
