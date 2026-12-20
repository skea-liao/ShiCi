"""v0.21.0 验收测试：文字内诗句识别（detect）+ 节点 verse_links 存取。"""

from __future__ import annotations

from tests.helpers import create_tree, login, post_node


def test_detect_multiple_verses(client):
    """一段文字里两句诗分别溯源，返回带原文位置的注释。"""
    # 夹具库的 normalized_simple 按「床前明月光疑是地上霜」整行存储，
    # 故用与夹具切句一致的文本验证多句识别与位置计算。
    text = "今晚，床前明月光疑是地上霜，让我共鸣举头望明月低头思故乡。"
    response = client.post("/api/v1/verses/detect", json={"text": text})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 2
    for item in items:
        assert item["poem_id"] == "p_test_jingyesi"
        assert item["author"] == "李白"
        assert item["title"] == "静夜思"
    # 位置与原文片段对应
    for item in items:
        assert text[item["start"]:item["end"]] == item["text"]
    assert {item["text"] for item in items} == {
        "床前明月光疑是地上霜", "举头望明月低头思故乡"
    }


def test_detect_short_noise_ignored(client):
    """短片段与纯口语不误判。"""
    for text in ("今天天气不错我们去吃饭了", "明月", " hello world "):
        response = client.post("/api/v1/verses/detect", json={"text": text})
        assert response.status_code == 200
        assert response.json()["items"] == []


def test_detect_empty_requires_text(client):
    response = client.post("/api/v1/verses/detect", json={"text": "   "})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_verse_links_roundtrip(client):
    """发帖写入 verse_links，读取时能拿回；非法 verse_id 被过滤。"""
    user, headers = login(client, "墨客")
    tree = create_tree(client, headers)
    text = "床前明月光很美"
    good = {
        "start": 0, "end": 5, "text": "床前明月光",
        "verse_id": "v_test_1", "poem_id": "p_test_jingyesi",
        "author": "李白", "title": "静夜思", "content": "床前明月光，疑是地上霜。",
    }
    bad = {**good, "verse_id": "not_exist", "start": 6, "end": 8}
    resp = post_node(
        client, headers, tree["id"],
        type="note", content=text, verse_links=[good, bad],
    )
    assert resp.status_code == 201, resp.text
    node_id = resp.json()["node"]["id"]
    tree_payload = client.get(f"/api/v1/trees/{tree['id']}").json()
    node = next(n for n in tree_payload["nodes"] if n["id"] == node_id)
    links = node["verse_links"]
    assert len(links) == 1  # 非法 verse_id 被过滤
    assert links[0]["verse_id"] == "v_test_1"
    assert links[0]["start"] == 0 and links[0]["end"] == 5


def _build_many_verse_db(path, count=18):
    """构造含 count 个独立诗的库，每句一个可精确命中的短句。"""
    import json
    import sqlite3
    from tests.conftest import POEM_SCHEMA

    conn = sqlite3.connect(path)
    conn.executescript(POEM_SCHEMA)
    poems, verses = [], []
    for i in range(count):
        line = f"测试诗句第{i}句甲乙丙"  # 9~10 字，落在 detect 滑窗内
        pid, vid = f"p_many_{i}", f"v_many_{i}"
        paras = [f"{line}，。"]
        poems.append((pid, "唐", "shi", "某作者", f"测试第{i}首", json.dumps(paras, ensure_ascii=False), "某作者", f"测试第{i}首", 0.5))
        verses.append((vid, pid, "唐", "shi", "某作者", f"测试第{i}首", 0, paras[0], line, len(line), paras[0], line, 0.5))
    conn.executemany(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) VALUES (?,?,?,?,?,?,?,?,?)",
        poems,
    )
    conn.executemany(
        "INSERT INTO verse (id,poem_id,dynasty,kind,author,title,line_no,content,normalized,char_len,content_simple,normalized_simple,fame) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        verses,
    )
    conn.commit()
    conn.close()


def test_detect_default_limit_no_truncation(tmp_path, monkeypatch):
    """v0.34.1：默认 limit 提升到 30，靠后诗句不再被前 12 句截断。"""
    from scripts.poetry_search import VerseIndex

    path = tmp_path / "many.db"
    _build_many_verse_db(path, count=18)
    text = "，".join(f"测试诗句第{i}句甲乙丙" for i in range(18))
    idx = VerseIndex(str(path))
    try:
        # 不传 limit → 默认 30，18 句全部识别（旧默认 12 会截断）
        items = idx.detect(text)
        assert len(items) == 18, f"应识别全部 18 句，实际 {len(items)}"
        # 最后一句（排在第 18 位，旧实现会被 limit=12 截掉）必须命中
        assert any(it["title"] == "测试第17首" for it in items)
    finally:
        idx.close()


def test_detect_api_limit_allows_50(client):
    """v0.34.1：detect 端点 limit 上限放宽到 50，前端可请求更多句。"""
    resp = client.post("/api/v1/verses/detect", json={"text": "床前明月光疑是地上霜", "limit": 50})
    assert resp.status_code == 200
    resp2 = client.post("/api/v1/verses/detect", json={"text": "床前明月光疑是地上霜", "limit": 51})
    assert resp2.status_code == 400  # 超过上限仍被拒绝（统一错误码 400）
