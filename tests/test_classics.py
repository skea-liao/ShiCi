"""精选古文（kind='wen'）验收测试：名句可识别、可溯源、可搜索、带体裁标记。"""

from __future__ import annotations

import json
import sqlite3

import pytest

from scripts.classics_data import CLASSICS, classic_paragraphs
from scripts.import_poetry import normalize, stable_id


TARGET_TITLES = {"前赤壁赋", "岳阳楼记", "刑赏忠厚之至论"}


@pytest.fixture()
def classics_db(db_file):
    """把语料里的两篇目标古文注入测试库（复用与真实导入一致的算法）。"""
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    t2s = None
    for item in CLASSICS:
        if item["title"] not in TARGET_TITLES:
            continue
        title, dynasty, author = item["title"], item["dynasty"], item["author"]
        genre = item["genre"]
        paragraphs = classic_paragraphs(item)
        poem_id = "wen_" + stable_id(
            dynasty, "wen", author, title, json.dumps(paragraphs, ensure_ascii=False)
        )
        conn.execute(
            "INSERT INTO poem (id,dynasty,kind,author,title,rhythmic,paragraphs,"
            "author_simple,title_simple,fame) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (poem_id, dynasty, "wen", author, title, genre,
             json.dumps(paragraphs, ensure_ascii=False), author, title, 0.0),
        )
        for i, line in enumerate(paragraphs):
            norm = normalize(line)
            conn.execute(
                "INSERT INTO verse (id,poem_id,dynasty,kind,author,title,line_no,"
                "content,normalized,char_len,content_simple,normalized_simple,fame) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("wen_" + stable_id(dynasty, author, title, i, norm),
                 poem_id, dynasty, "wen", author, title, i, line, norm, len(norm),
                 line, norm, 0.0),
            )
    conn.commit()
    conn.close()
    return db_file


def test_detect_classic_famous_lines(client, classics_db):
    """用户反馈的两句散文名句能被识别并溯源到正确篇目。"""
    text = "寄蜉蝣于天地，渺沧海之一粟。先天下之忧而忧，后天下之乐而乐。"
    resp = client.post("/api/v1/verses/detect", json={"text": text})
    assert resp.status_code == 200
    items = resp.json()["items"]
    by_text = {it["text"]: it for it in items}
    assert "寄蜉蝣于天地" in by_text
    assert by_text["寄蜉蝣于天地"]["title"] == "前赤壁赋"
    assert by_text["寄蜉蝣于天地"]["author"] == "苏轼"
    assert "先天下之忧而忧" in by_text
    assert by_text["先天下之忧而忧"]["title"] == "岳阳楼记"
    assert by_text["先天下之忧而忧"]["author"] == "范仲淹"


def test_get_classic_verse_has_full_text_and_genre(client, classics_db):
    """按 verse_id 取散文句时返回完整全文与体裁标记。"""
    conn = sqlite3.connect(classics_db)
    vid = conn.execute(
        "SELECT id FROM verse WHERE normalized_simple='先天下之忧而忧'"
    ).fetchone()[0]
    conn.close()
    resp = client.get(f"/api/v1/verses/{vid}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "岳阳楼记"
    assert data["kind"] == "wen"
    assert data["genre"] == "记"
    assert len(data["poem"]["paragraphs"]) > 50  # 全文，不止命中句


def test_search_classic_title(client, classics_db):
    """按散文标题搜索能命中原文。"""
    resp = client.post("/api/v1/verses/search", json={"q": "前赤壁赋", "limit": 5})
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert any(
        it.get("title") == "前赤壁赋" and it.get("author") == "苏轼" for it in items
    )


def test_detect_celun_famous_lines(client, classics_db):
    """《刑赏忠厚之至论》名句可识别并溯源到正确篇目、体裁为「论」。"""
    text = "赏疑从与，所以广恩也；罚疑从去，所以慎刑也。罪疑惟轻，功疑惟重。"
    resp = client.post("/api/v1/verses/detect", json={"text": text})
    assert resp.status_code == 200
    by_text = {it["text"]: it for it in resp.json()["items"]}
    assert by_text["赏疑从与"]["title"] == "刑赏忠厚之至论"
    assert by_text["赏疑从与"]["author"] == "苏轼"
    assert by_text["罪疑惟轻"]["title"] == "刑赏忠厚之至论"
    detail = client.get(f"/api/v1/verses/{by_text['赏疑从与']['verse_id']}")
    assert detail.status_code == 200
    assert detail.json()["genre"] == "论"
    assert detail.json()["kind"] == "wen"
