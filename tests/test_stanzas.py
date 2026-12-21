"""组诗分首切分：只在能用分首版逐句精确还原时才切，绝不切坏。

对应 v0.37.0 —— 合排组诗（如「回乡偶书二首」）在弹层/树卡按首空一行展示。
"""

from __future__ import annotations

import json
import sqlite3

from server.db import group_stanzas


def _conn_with_group(parts: dict[str, list[str]], title: str, author: str, merged: list[str]):
    """建一个只含 poem 表的临时库，插入合排版与其一/其二分首版。"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE poem (id TEXT PRIMARY KEY, author TEXT, title TEXT, paragraphs TEXT)"
    )
    conn.execute(
        "INSERT INTO poem VALUES (?,?,?,?)",
        ("merged", author, title, json.dumps(merged, ensure_ascii=False)),
    )
    for i, (label, paras) in enumerate(parts.items(), 1):
        conn.execute(
            "INSERT INTO poem VALUES (?,?,?,?)",
            (f"part{i}", author, f"{title} {label}", json.dumps(paras, ensure_ascii=False)),
        )
    return conn


def test_splits_even_stanzas():
    a = ["离别家乡岁月多，", "归来人事半消磨。", "惟有门前鉴湖水，", "春风不减旧时波。"]
    b = ["少小离家老大回，", "乡音难改鬓毛衰。", "儿童相见不相识", "笑问客从何处来。"]
    conn = _conn_with_group({"其一": a, "其二": b}, "回乡偶书二首", "贺知章", a + b)
    st = group_stanzas(conn, "回乡偶书二首", "贺知章", a + b)
    assert st is not None and len(st) == 2
    assert [s["label"] for s in st] == ["其一", "其二"]
    assert st[0]["paragraphs"] == a
    assert st[1]["paragraphs"] == b


def test_splits_unequal_stanzas_by_real_boundary():
    """长短不等也能按真实句数切，不会均分切坏。"""
    a = ["其一甲。", "其一乙。", "其一丙。", "其一丁。", "其一戊。"]
    b = ["其二甲。", "其二乙。"]
    conn = _conn_with_group({"其一": a, "其二": b}, "栽松二首", "白居易", a + b)
    st = group_stanzas(conn, "栽松二首", "白居易", a + b)
    assert st is not None
    assert [len(s["paragraphs"]) for s in st] == [5, 2]
    assert st[0]["paragraphs"] == a and st[1]["paragraphs"] == b


def test_three_stanzas_ordered():
    a, b, c = (["其一。"], ["其二。"], ["其三。"])
    conn = _conn_with_group(
        {"其三": c, "其一": a, "其二": b}, "昔游三首", "王季思", a + b + c
    )
    st = group_stanzas(conn, "昔游三首", "王季思", a + b + c)
    assert st is not None
    assert [s["label"] for s in st] == ["其一", "其二", "其三"]


def test_no_split_when_parts_do_not_reconstruct():
    """分首版拼不回合排版 -> 不切（避免切坏）。"""
    a = ["其一甲。", "其一乙。"]
    b = ["其二甲。"]
    merged = a + b + ["多出来的一句。"]  # 拼接对不上
    conn = _conn_with_group({"其一": a, "其二": b}, "杂诗二首", "某", merged)
    assert group_stanzas(conn, "杂诗二首", "某", merged) is None


def test_no_split_for_single_poem_title():
    paras = ["床前明月光，疑是地上霜。", "举头望明月，低头思故乡。"]
    conn = _conn_with_group({}, "静夜思", "李白", paras)
    assert group_stanzas(conn, "静夜思", "李白", paras) is None


def test_no_split_when_only_one_part():
    """只有一个分首版说明合排版其实是一首，不切。"""
    a = ["甲。", "乙。", "丙。", "丁。", "戊。", "己。", "庚。", "辛。"]
    conn = _conn_with_group({"其一": a}, "乙翁二首", "某", a)
    assert group_stanzas(conn, "乙翁二首", "某", a) is None


def test_no_split_when_author_differs():
    a, b = (["甲。"], ["乙。"])
    conn = _conn_with_group({"其一": a, "其二": b}, "杂诗二首", "甲作者", a + b)
    # 用不同作者查询，匹配不到分首版
    assert group_stanzas(conn, "杂诗二首", "乙作者", a + b) is None


def test_verse_detail_exposes_stanzas(client, db_file):
    """接口在 poem 对象里透传 stanzas（非组诗为 None）。"""
    body = client.get("/api/v1/verses/v_test_1").json()
    assert body["poem"]["stanzas"] is None


def test_search_result_exposes_stanzas(client, db_file):
    """搜索路径 include=poem 也带 stanzas——「看全文」弹层从搜索点开时能分段。

    回归 v0.37.1：此前只有 /verses/{id} 带 stanzas，搜索结果漏带，
    导致从搜索/识别点句子看《回乡偶书二首》仍是 8 句连排。
    """
    a = ["离别家乡岁月多，", "归来人事半消磨。", "惟有门前鉴湖水，", "春风不减旧时波。"]
    b = ["少小离家老大回，", "乡音难改鬓毛衰。", "儿童相见不相识", "笑问客从何处来。"]
    conn = sqlite3.connect(db_file)
    rows = [
        ("p_hx", "唐", "shi", "贺知章", "回乡偶书二首", json.dumps(a + b, ensure_ascii=False), "贺知章", "回乡偶书二首", 0.9),
        ("p_hx1", "唐", "shi", "贺知章", "回乡偶书二首 其一", json.dumps(a, ensure_ascii=False), "贺知章", "回乡偶书二首 其一", 0.8),
        ("p_hx2", "唐", "shi", "贺知章", "回乡偶书二首 其二", json.dumps(b, ensure_ascii=False), "贺知章", "回乡偶书二首 其二", 0.8),
    ]
    conn.executemany(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.execute(
        "INSERT INTO verse (id,poem_id,dynasty,kind,author,title,line_no,content,normalized,char_len,content_simple,normalized_simple,fame) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("v_hx", "p_hx", "唐", "shi", "贺知章", "回乡偶书二首", 0, b[0], "少小离家老大回", 7, b[0], "少小离家老大回", 0.9),
    )
    conn.commit()
    conn.close()

    body = client.post(
        "/api/v1/verses/search",
        json={"q": "少小离家老大回", "limit": 5, "include": "poem"},
    ).json()
    hit = next((it for it in body["items"] if (it.get("poem") or {}).get("stanzas")), None)
    assert hit is not None, "搜索结果应有一条带 stanzas 的组诗"
    st = hit["poem"]["stanzas"]
    assert [s["label"] for s in st] == ["其一", "其二"]
    assert [len(s["paragraphs"]) for s in st] == [4, 4]


def test_web_has_stanza_renderer():
    """前端有分组渲染函数且弹层/树卡两处都接入。"""
    from pathlib import Path

    js = (Path(__file__).resolve().parent.parent / "web" / "app.js").read_text(encoding="utf-8")
    assert "function stanzaLines" in js
    assert js.count("stanzaLines(") >= 3  # 定义 + 弹层 + 树卡
    assert "poem.stanzas" in js
    css = (Path(__file__).resolve().parent.parent / "web" / "styles.css").read_text(encoding="utf-8")
    assert ".stanza-gap" in css and ".stanza-label" in css
