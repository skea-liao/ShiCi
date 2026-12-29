"""词牌 / 同题检索：公认名篇必须补召回并排在最前。"""

from __future__ import annotations

import json
import re
import sqlite3

from scripts.poetry_search import VerseIndex


def _add_poem(db_file, pid: str, author: str, title: str, line: str) -> None:
    conn = sqlite3.connect(str(db_file))
    norm = re.sub(r"[，。！？、；：\s]", "", line)
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,"
        "author_simple,title_simple,fame) VALUES (?,?,'ci',?,?,?,?,?,0)",
        (pid, "宋", author, title, json.dumps([line], ensure_ascii=False), author, title),
    )
    conn.execute(
        """INSERT INTO verse (id, poem_id, dynasty, kind, author, title,
                              line_no, content, normalized, char_len,
                              content_simple, normalized_simple, fame)
           VALUES (?, ?,'宋','ci', ?, ?, 0, ?, ?, ?, ?, ?, 0)""",
        (f"v_{pid}", pid, author, title, line, norm, len(norm), line, norm),
    )
    conn.commit()
    conn.close()


def test_famous_title_recall_ranks_first(db_file):
    """「如梦令」有上百首冷门同题诗时，李清照两首仍须补召回并排在最前。"""
    # 先插 100 首冷门同题诗，占满诗名索引 limit*3 的召回窗口
    for i in range(100):
        _add_poem(db_file, f"p_noise_{i:03d}", f"冷门作者{i}", "如梦令", f"冷门句{i}明月照窗前。")
    # 后插两首公认名篇，按入库顺序落在窗口之外
    _add_poem(db_file, "p_liqz_late", "李清照", "如梦令", "昨夜雨疏风骤。")
    _add_poem(db_file, "p_liqz_early", "李清照", "如梦令", "常记溪亭日暮。")

    index = VerseIndex(db_file)
    try:
        hits = index.search("如梦令", limit=20)
    finally:
        index.close()
    assert [h["poem_id"] for h in hits[:2]] == ["p_liqz_late", "p_liqz_early"]
    assert hits[0]["match"] == "poem"
    assert VerseIndex._famous_rank(hits[0]["content"], hits[0]["author"]) < VerseIndex._FAMOUS_RANK_MISS
    assert VerseIndex._famous_rank(hits[1]["content"], hits[1]["author"]) < VerseIndex._FAMOUS_RANK_MISS


def test_famous_title_recall_via_api(client, db_file):
    """HTTP 检索接口同样先给同名令词里的名篇。"""
    for i in range(100):
        _add_poem(db_file, f"p_noise_{i:03d}", f"冷门作者{i}", "如梦令", f"冷门句{i}明月照窗前。")
    _add_poem(db_file, "p_liqz_late", "李清照", "如梦令", "昨夜雨疏风骤。")
    _add_poem(db_file, "p_liqz_early", "李清照", "如梦令", "常记溪亭日暮。")

    resp = client.post("/api/v1/verses/search", json={"q": "如梦令", "limit": 20})
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert [it["poem_id"] for it in items[:2]] == ["p_liqz_late", "p_liqz_early"]
