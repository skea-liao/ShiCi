"""诗单（订阅 + 打卡挑战一体）：目录、进度、订阅流与详情。"""

from __future__ import annotations

import json
import sqlite3

from server import collections as cols
from tests.helpers import login, post_node, create_tree


def _add_poem(db_file, poem_id, author, title, paras, verses):
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
        "VALUES (?, '唐', 'shi', ?, ?, ?, ?, ?, 0.9)",
        (poem_id, author, title, json.dumps(paras, ensure_ascii=False), author, title),
    )
    conn.executemany(
        "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, content, normalized, "
        "char_len, content_simple, normalized_simple, fame) VALUES (?, ?, '唐', 'shi', ?, ?, ?, ?, ?, ?, ?, ?, 0.9)",
        verses,
    )
    conn.commit()
    conn.close()


def _seed_book(db_file, monkeypatch):
    """构造一份 3 首诗的测试诗单，覆盖繁体作者名与简繁归一。"""
    # 第一首复用夹具的静夜思（v_test_1 所属诗），以便评论直接点亮
    _add_poem(
        db_file, "p_nc", "駱賓王", "詠鵝", ["鹅鹅鹅，曲项向天歌。"],
        [("v_nc", "p_nc", "駱賓王", "詠鵝", 0, "鹅鹅鹅，曲项向天歌。",
          "鹅鹅鹅曲项向天歌", 8, "鹅鹅鹅，曲项向天歌。", "鹅鹅鹅曲项向天歌")],
    )
    _add_poem(
        db_file, "p_cw", "李白", "春望", ["国破山河在，城春草木深。"],
        [("v_cw", "p_cw", "李白", "春望", 0, "国破山河在，城春草木深。",
          "国破山河在城春草木深", 10, "国破山河在，城春草木深。", "国破山河在城春草木深")],
    )
    defs = [{
        "id": "test_book", "name": "测试诗单", "group": "经典选本", "desc": "三首",
        "picks": [("李白", "床前明月"), ("骆宾王", "鹅鹅鹅"), ("李白", "国破山河")],
    }]
    monkeypatch.setattr(cols, "COLLECTION_DEFS", defs)
    # 隔离缓存：指向测试库自己的缓存文件
    return str(db_file) + ".collections.json"


def test_collection_picks_match_traditional_author(db_file, tmp_path, monkeypatch):
    """简体订阅名「骆宾王」能命中库内繁体「駱賓王」；落空不塞无关诗。"""
    cache = _seed_book(db_file, monkeypatch)
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    members = cols._resolve_def(conn, cols.COLLECTION_DEFS[0])
    assert len(members) == 3
    assert {m["author"] for m in members} == {"李白", "駱賓王"}


def test_challenge_progress_lights_up_on_comment(client, db_file, monkeypatch):
    """写评论牵涉到诗单里的诗 → 自动点亮进度，无需额外打卡动作。"""
    _seed_book(db_file, monkeypatch)
    user, auth = login(client, "挑战者")
    # 订阅测试诗单
    r = client.post("/api/v1/subscriptions", json={"kind": "collection", "value": "test_book"}, headers=auth)
    assert r.status_code == 201
    # 初始 0 / 3
    r = client.get("/api/v1/collections", headers=auth)
    assert r.status_code == 200
    mine = [x for x in r.json()["subscribed"] if x["id"] == "test_book"]
    assert len(mine) == 1 and mine[0]["done"] == 0 and mine[0]["total"] == 3

    # 以 v_test_1（静夜思，与测试诗单同指纹）起树并写一条评论
    tree = create_tree(client, auth, verse="v_test_1")
    r = post_node(client, auth, tree["id"], type="note", content="月色真美，想起静夜思。")
    assert r.status_code in (200, 201)

    r = client.get("/api/v1/collections", headers=auth)
    mine = [x for x in r.json()["subscribed"] if x["id"] == "test_book"][0]
    assert mine["done"] == 1 and mine["remaining"] == 2


def test_collection_detail_and_subscription_feed(client, db_file, monkeypatch):
    """诗单详情返回全部诗词与点亮状态；订阅诗单后 /discover 喂该诗单的名篇。"""
    _seed_book(db_file, monkeypatch)
    user, auth = login(client, "订阅者")
    client.post("/api/v1/subscriptions", json={"kind": "collection", "value": "test_book"}, headers=auth)

    r = client.get("/api/v1/collections/test_book", headers=auth)
    assert r.status_code == 200
    d = r.json()
    assert d["total"] == 3 and len(d["items"]) == 3
    assert any(it["author"] == "駱賓王" for it in d["items"])

    r = client.get("/api/v1/discover", headers=auth)
    assert r.status_code == 200
    assert "订阅·测试诗单" in r.json()["sources"]
    assert len(r.json()["items"]) >= 1


def test_collection_cache_survives_db_mtime_change(db_file, tmp_path, monkeypatch):
    """业务写入只更新 db mtime，不应让诗单成员缓存失效、重跑锚点解析。"""
    import os

    _seed_book(db_file, monkeypatch)
    cache = tmp_path / "cols.json"
    monkeypatch.setattr(cols, "_cache_path", lambda p: str(cache))
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row

    first = cols.load_collections(conn, db_file, ["test_book"])
    assert len(first["test_book"]) == 3
    assert json.loads(cache.read_text(encoding="utf-8"))["sig"] == cols._cache_sig()

    def _should_not_run(*args, **kwargs):
        raise AssertionError("db mtime 变化不应触发诗单重新解析")

    monkeypatch.setattr(cols, "_resolve_def", _should_not_run)
    now = os.path.getmtime(db_file) + 10
    os.utime(db_file, (now, now))
    second = cols.load_collections(conn, db_file, ["test_book"])
    assert len(second["test_book"]) == 3
    conn.close()


def test_collection_not_found(client):
    login(client, "查询者")
    r = client.get("/api/v1/collections/no_such_collection")
    assert r.status_code == 404


def test_collection_resolve_author_alias(db_file):
    """作者常用别称（陶渊明/陶潜）也能命中库内署名。"""
    _add_poem(
        db_file, "p_tao", "陶潜", "饮酒 其五", ["结庐在人境，而无车马喧。"],
        [("v_tao", "p_tao", "陶潜", "饮酒 其五", 0, "结庐在人境，而无车马喧。",
          "结庐在人境而无车马喧", 10, "结庐在人境，而无车马喧。", "结庐在人境而无车马喧")],
    )
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    members = cols._resolve_def(conn, {"picks": [("陶渊明", "结庐在人境")]})
    assert len(members) == 1
    assert members[0]["author"] == "陶潜"


def test_collection_anchor_prefers_exact_line(db_file):
    """同首句前缀冲突时，完全相等的诗行优先（如秦风/唐风《无衣》）。"""
    _add_poem(
        db_file, "p_tang", "诗经", "无衣", ["岂曰无衣七兮，不如子之衣。"],
        [("v_a", "p_tang", "诗经", "无衣", 0, "岂曰无衣七兮，", "岂曰无衣七兮", 6,
          "岂曰无衣七兮，", "岂曰无衣七兮")],
    )
    _add_poem(
        db_file, "p_qin", "诗经", "无衣", ["岂曰无衣，与子同袍。"],
        [("v_z", "p_qin", "诗经", "无衣", 0, "岂曰无衣，", "岂曰无衣", 4,
          "岂曰无衣，", "岂曰无衣")],
    )
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    members = cols._resolve_def(conn, {"picks": [("诗经", "岂曰无衣")]})
    assert len(members) == 1
    assert members[0]["poem_id"] == "p_qin"
    assert "与子同袍" in members[0]["paragraphs"][0]


def test_collection_catalog_is_complete():
    """六份预置诗单的规模、键格式与去重底线。"""
    expected = {
        "tang300": 300,
        "song300": 300,
        "yuan300": 300,
        "primary": 75,
        "middle": 40,
        "high": 40,
    }
    by_id = {c["id"]: c for c in cols.COLLECTION_DEFS}
    for cid, minimum in expected.items():
        picks = by_id[cid]["picks"]
        assert len(picks) >= minimum
        assert len({tuple(p) for p in picks}) == len(picks)
        assert all(len(p) == 2 and p[1] for p in picks)
