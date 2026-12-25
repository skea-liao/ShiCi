"""共读：按 poem_id 聚合不同用户、不同公共树上对同一首诗的解读。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from server.profiles import load_profile
from server.readings import poem_readings, reading_counts
from tests.helpers import create_tree, login, post_node

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "poetry.db"


def test_readings_aggregate_across_trees_and_users(client):
    """v0.87.0：不同用户选同一首诗的不同诗句，共用一棵树，共读按 poem_id 聚到一起。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    t1 = create_tree(client, h1, verse="v_test_1")
    t2_resp = client.post(
        "/api/v1/trees", json={"root_verse_id": "v_test_2", "visibility": "public"}, headers=h2
    )  # 同属《静夜思》，复用同一棵树
    assert t2_resp.status_code == 200, t2_resp.text
    t2 = t2_resp.json()
    assert t2["id"] == t1["id"]
    post_node(client, h1, t1["id"], type="note", content="读出了故乡的月", anchor_verse_id="v_test_1")
    post_node(client, h2, t1["id"], type="note", content="举头那一瞬最动人", anchor_verse_id="v_test_2")

    res = client.get("/api/v1/readings", params={"poem_id": "p_test_jingyesi"})
    assert res.status_code == 200
    data = res.json()
    assert data["poem_id"] == "p_test_jingyesi"
    assert data["total"] == 2
    assert data["participants"] == 2
    texts = [it["content"] for it in data["items"]]
    assert "读出了故乡的月" in texts
    assert "举头那一瞬最动人" in texts
    assert {it["author"]["nickname"] for it in data["items"]} == {"阿岚", "老廖"}
    # 每条都带锚点诗句与所属树，可点开全诗 / 进整棵树
    for it in data["items"]:
        assert it["tree_id"] == t1["id"]
        assert it["node_id"].startswith("nod_")
        assert it["anchor"]["verse_id"] in ("v_test_1", "v_test_2")
        assert it["anchor"]["content"]


def test_readings_respect_visibility(client):
    """私密树、已删除/折叠节点不进入共读；verse_links 关联也能被捞到。"""
    _, h1 = login(client, "阿岚")
    _, h2 = login(client, "老廖")
    pub = create_tree(client, h1, verse="v_test_1")
    pri = create_tree(client, h1, visibility="private", verse="v_test_1")

    n_visible = post_node(client, h1, pub["id"], type="note", content="公共解读").json()["node"]
    post_node(client, h1, pri["id"], type="note", content="私密解读")
    n_hidden = post_node(
        client, h2, pub["id"], type="note", content="折叠解读"
    ).json()["node"]
    # 折叠须由树主（h1）操作
    assert client.post(f"/api/v1/nodes/{n_hidden['id']}/hide", headers=h1).status_code == 200
    n_deleted = post_node(
        client, h2, pub["id"], type="note", content="删掉的解读"
    ).json()["node"]
    client.delete(f"/api/v1/nodes/{n_deleted['id']}", headers=h2)
    # 另一首诗的树里正文提到本诗（verse_links）也算共读
    other = create_tree(client, h2, verse="v_extra_1_1")
    post_node(
        client, h2, other["id"], type="note", content="顺带提到静夜思",
        verse_links=[{
            "start": 0, "end": 5, "text": "静夜思",
            "verse_id": "v_test_1", "poem_id": "p_test_jingyesi",
            "author": "李白", "title": "静夜思", "content": "床前明月光，疑是地上霜。",
        }],
    )

    data = client.get("/api/v1/readings", params={"poem_id": "p_test_jingyesi"}).json()
    texts = [it["content"] for it in data["items"]]
    assert "公共解读" in texts and n_visible["id"] in [it["node_id"] for it in data["items"]]
    assert "顺带提到静夜思" in texts
    assert "私密解读" not in texts
    assert "折叠解读" not in texts
    assert "删掉的解读" not in texts
    assert data["total"] == 2


def test_readings_empty_poem(client):
    """没有共读时返回空列表，不报错。"""
    data = client.get("/api/v1/readings", params={"poem_id": "p_none"}).json()
    assert data == {"poem_id": "p_none", "total": 0, "participants": 0, "items": []}


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_profile_carries_poem_id_and_reading_counts():
    """人物文稿接口给每张引诗卡补 poem_id，并附各诗共读计数。"""
    conn = sqlite3.connect(REAL_DB)
    conn.row_factory = sqlite3.Row
    try:
        data = load_profile(conn, "苏轼")
    finally:
        conn.close()
    cards = [b for s in data["sections"] for b in s["blocks"] if b["t"] == "q"]
    assert cards
    assert all(c.get("poem_id") for c in cards)
    assert isinstance(data["reading_counts"], dict)
    assert set(data["reading_counts"].keys()) <= {c["poem_id"] for c in cards}
    assert len(data["reading_counts"]) == len(cards)


def test_web_readings_contract(client):
    """前端：引诗卡共读入口、共读弹层、复用因诗写内核。"""
    app = client.get("/app/app.js").text
    assert "data-pf-readings=" in app
    assert "async function openReadingsSheet(" in app
    assert "openWriteSheet({ mode: 'verse', verse" in app
    assert "/readings?poem_id=" in app
    assert "共读 · ${rc.participants} 人 ${rc.total} 条" in app


def test_readings_limit_keeps_true_totals(client):
    """limit 只截返回条目，total / participants 仍是整体计数。"""
    _, h1 = login(client, "阿岚")
    _, h2 = login(client, "老廖")
    t1 = create_tree(client, h1, verse="v_test_1")
    t2_resp = client.post(
        "/api/v1/trees", json={"root_verse_id": "v_test_2", "visibility": "public"}, headers=h2
    )
    assert t2_resp.status_code == 200, t2_resp.text
    t2 = t2_resp.json()
    assert t2["id"] == t1["id"]
    post_node(client, h1, t1["id"], type="note", content="第一条解读")
    post_node(client, h2, t2["id"], type="note", content="第二条解读")

    data = client.get(
        "/api/v1/readings", params={"poem_id": "p_test_jingyesi", "limit": 1}
    ).json()
    assert len(data["items"]) == 1
    assert data["total"] == 2
    assert data["participants"] == 2


def test_reading_counts_batched_matches_readings(client, db_file):
    """批量计数（长文页一次算全部引诗卡）与逐首 poem_readings 同口径。"""
    _, h1 = login(client, "阿岚")
    t1 = create_tree(client, h1, verse="v_test_1")
    post_node(
        client, h1, t1["id"], type="note", content="顺带提到静夜思",
        verse_links=[{
            "start": 0, "end": 5, "text": "静夜思",
            "verse_id": "v_test_2", "poem_id": "p_test_jingyesi",
            "author": "李白", "title": "静夜思", "content": "举头望明月，低头思故乡。",
        }],
    )
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    try:
        single = poem_readings(conn, "p_test_jingyesi")
        batch = reading_counts(conn, ["p_test_jingyesi", "p_absent", ""])
    finally:
        conn.close()
    assert batch["p_test_jingyesi"] == {
        "total": single["total"],
        "participants": single["participants"],
    }
    assert batch["p_test_jingyesi"]["total"] == 1
    assert batch["p_absent"] == {"total": 0, "participants": 0}
    assert "" not in batch
