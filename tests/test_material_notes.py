"""人物志静态素材（年谱 / 小说）的划线评论：与长文、共建作品同一套规格。"""

from __future__ import annotations

from server import materials as materials_mod
from tests.helpers import login


def _anchor(blocks: dict, needle: str) -> dict:
    for key, text in blocks.items():
        idx = text.find(needle)
        if idx >= 0:
            return {
                "block_key": key,
                "start": idx,
                "end": idx + len(needle),
                "quote": needle,
            }
    raise AssertionError(f"素材里找不到：{needle}")


def test_material_blocks_catalog(client):
    """年谱与小说的段落目录稳定可读，块键与显示文本一一对应。"""
    for key, needle in (
        ("chronicle:sushi", "六十六年，七卷"),
        ("novel:xinqiji", "我不是词人"),
    ):
        r = client.get(f"/api/v1/materials/{key}")
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["key"] == key
        assert data["title"]
        blocks = {b["block_key"]: b["text"] for b in data["blocks"]}
        assert list(blocks) == [f"b{i}" for i in range(len(blocks))]
        assert any(needle in t for t in blocks.values())
        assert data["anchors"] == [] and data["total"] == 0
        assert materials_mod.load_material_blocks(key) == blocks
    assert client.get("/api/v1/materials/unknown").status_code == 404


def test_material_notes_full_contract(client):
    """划选写评论、编辑/删除自己的、他人回复与回复再回复、评论域隔离。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    key = "chronicle:sushi"
    catalog = client.get(f"/api/v1/materials/{key}").json()
    blocks = {b["block_key"]: b["text"] for b in catalog["blocks"]}
    anchor = _anchor(blocks, "六十六年，七卷")

    # 匿名可读锚点，写评论需登录
    assert client.get(f"/api/v1/materials/{key}/notes").status_code == 200
    assert client.post(
        f"/api/v1/materials/{key}/notes", json={**anchor, "content": "未登录"}
    ).status_code == 401

    created = client.post(
        f"/api/v1/materials/{key}/notes",
        json={**anchor, "content": "年谱开篇就把七卷交代得很清楚。"},
        headers=h1,
    )
    assert created.status_code == 201, created.text
    note = created.json()
    nid = note["id"]
    akey = note["anchor_key"]
    assert note["block_key"] == anchor["block_key"]
    assert note["quote"] == anchor["quote"]

    # 锚点汇总与上标计数；评论详情匿名可读
    anchors = client.get(f"/api/v1/materials/{key}/notes").json()
    assert anchors["total"] == 1
    assert anchors["anchors"][0]["anchor_key"] == akey
    assert anchors["anchors"][0]["count"] == 1
    items = client.get(f"/api/v1/materials/{key}/notes/{akey}").json()
    assert items["anchor"]["quote"] == anchor["quote"]
    assert len(items["items"]) == 1
    assert items["items"][0]["mine"] is False  # 匿名视角

    # 他人回复，再-reply 可再回复（多级），且都继承同一锚点
    r1 = client.post(
        f"/api/v1/materials/{key}/notes/{nid}/replies",
        json={"content": "我也觉得这几句提纲挈领。"},
        headers=h2,
    )
    assert r1.status_code == 201, r1.text
    reply1 = r1.json()
    assert reply1["parent_id"] == nid and reply1["anchor_key"] == akey
    assert reply1["reply_to"] == {"id": u1["id"], "nickname": "阿岚"}

    r2 = client.post(
        f"/api/v1/materials/{key}/notes/{reply1['id']}/replies",
        json={"content": "谢谢，顺着年号查作品很方便。"},
        headers=h1,
    )
    assert r2.status_code == 201, r2.text
    reply2 = r2.json()
    assert reply2["parent_id"] == reply1["id"] and reply2["anchor_key"] == akey
    assert reply2["reply_to"] == {"id": u2["id"], "nickname": "老廖"}

    # 只有作者可编辑 / 删除自己的评论
    assert client.patch(
        f"/api/v1/materials/{key}/notes/{nid}",
        json={"content": "改一下"},
        headers=h2,
    ).status_code == 403
    assert client.delete(f"/api/v1/materials/{key}/notes/{nid}", headers=h2).status_code == 403
    edited = client.patch(
        f"/api/v1/materials/{key}/notes/{nid}",
        json={"content": "年谱开篇就把七卷与五条体例交代得很清楚。"},
        headers=h1,
    )
    assert edited.status_code == 200 and edited.json()["edited"] is True
    assert client.patch(
        f"/api/v1/materials/{key}/notes/{reply1['id']}",
        json={"content": "改别人的"},
        headers=h1,
    ).status_code == 403

    # 三层回复都在同一锚点下，按时间顺序展示
    all_items = client.get(f"/api/v1/materials/{key}/notes/{akey}", headers=h1).json()["items"]
    assert len(all_items) == 3
    assert {it["id"] for it in all_items} == {nid, reply1["id"], reply2["id"]}
    assert client.get(f"/api/v1/materials/{key}").json()["total"] == 3

    # 删除顶层评论后，别人的回复保留并上浮；作者可删自己的回复
    assert client.delete(f"/api/v1/materials/{key}/notes/{nid}", headers=h1).status_code == 204
    left = client.get(f"/api/v1/materials/{key}/notes/{akey}", headers=h1).json()["items"]
    assert len(left) == 2
    assert {it["id"] for it in left} == {reply1["id"], reply2["id"]}
    assert client.delete(f"/api/v1/materials/{key}/notes/{reply2['id']}", headers=h1).status_code == 204
    assert client.get(f"/api/v1/materials/{key}/notes/{akey}", headers=h1).json()["anchor"]["count"] == 1

    # 锚点伪造被拒；评论域与长文、小说互不串台
    assert client.post(
        f"/api/v1/materials/{key}/notes",
        json={"block_key": "b0", "start": 0, "end": 4, "quote": "根本不在这段里", "content": "伪造"},
        headers=h1,
    ).status_code == 400
    assert client.post(
        f"/api/v1/materials/{key}/notes",
        json={"block_key": "b99999", "start": 0, "end": 2, "quote": "六十六", "content": "伪造"},
        headers=h1,
    ).status_code == 400
    assert client.get(
        f"/api/v1/materials/novel:xinqiji/notes/{akey}", headers=h1
    ).status_code == 404
    assert client.get(f"/api/v1/profiles/sushi/notes/{akey}", headers=h1).status_code == 404


def test_novel_material_notes_work(client):
    """小说同样支持划选写评论与回复，和年谱走完全一致的一套接口。"""
    _, h1 = login(client, "阿岚")
    _, h2 = login(client, "老廖")
    key = "novel:xinqiji"
    blocks = {
        b["block_key"]: b["text"]
        for b in client.get(f"/api/v1/materials/{key}").json()["blocks"]
    }
    anchor = _anchor(blocks, "我不是词人")
    created = client.post(
        f"/api/v1/materials/{key}/notes",
        json={**anchor, "content": "开篇这句定下了整部小说的调子。"},
        headers=h1,
    )
    assert created.status_code == 201, created.text
    note = created.json()
    assert note["quote"] == anchor["quote"]
    reply = client.post(
        f"/api/v1/materials/{key}/notes/{note['id']}/replies",
        json={"content": "军人写词，词里也带铁锈味。"},
        headers=h2,
    )
    assert reply.status_code == 201, reply.text
    akey = note["anchor_key"]
    assert client.get(f"/api/v1/materials/{key}/notes/{akey}").json()["anchor"]["count"] == 2
    assert client.get(f"/api/v1/materials/chronicle:sushi/notes/{akey}").status_code == 404


def test_unified_verse_links_and_clues_on_notes(client):
    """划线评论与回复、共读、摘要卡统一支持 verse_links 与 clues（与站外同规格）。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    key = "chronicle:sushi"
    blocks = {b["block_key"]: b["text"] for b in client.get(f"/api/v1/materials/{key}").json()["blocks"]}
    anchor = _anchor(blocks, "六十六年，七卷")

    text = "苏轼写「床前明月光疑是地上霜」，也写「举头望明月低头思故乡」，一起看唐代的月与雪。"
    detected = client.post("/api/v1/verses/detect", json={"text": text}).json()["items"]
    assert detected
    chosen = [detected[0]]

    # 显式 verse_links 走站外同一套白名单校验，不再扩大关联范围
    created = client.post(
        f"/api/v1/materials/{key}/notes",
        json={**anchor, "content": text, "verse_links": chosen},
        headers=h1,
    )
    assert created.status_code == 201, created.text
    note = created.json()
    assert len(note["verse_links"]) == 1
    assert note["verse_links"][0]["verse_id"] == chosen[0]["verse_id"]
    assert isinstance(note["clues"], list)
    assert any(c["value"] in ("苏轼", "唐") for c in note["clues"])

    # 传 [] 表示用户取消全部关联，尊重选择不自动 detect
    empty = client.post(
        f"/api/v1/materials/{key}/notes",
        json={**anchor, "content": "但愿人长久，千里共婵娟", "verse_links": []},
        headers=h2,
    )
    assert empty.status_code == 201
    assert empty.json()["verse_links"] == []

    # 编辑与回复同样支持显式 verse_links 与 clues
    edited = client.patch(
        f"/api/v1/materials/{key}/notes/{note['id']}",
        json={"content": text, "verse_links": chosen},
        headers=h1,
    )
    assert edited.status_code == 200
    assert len(edited.json()["verse_links"]) == 1
    replied = client.post(
        f"/api/v1/materials/{key}/notes/{note['id']}/replies",
        json={"content": text, "verse_links": chosen},
        headers=h2,
    )
    assert replied.status_code == 201
    assert replied.json()["verse_links"][0]["verse_id"] == chosen[0]["verse_id"]
    assert isinstance(replied.json()["clues"], list)

    detail = client.get(f"/api/v1/materials/{key}/notes/{note['anchor_key']}").json()
    assert all("clues" in it and "verse_links" in it for it in detail["items"])
    readings = client.get(f"/api/v1/readings?poem_id={chosen[0]['poem_id']}").json()
    assert any(it.get("verse_links") and "clues" in it for it in readings["items"])
    highlights = client.get("/api/v1/discover/feed").json().get("highlights", [])
    assert all("clues" in it and "created_at" in it for it in highlights)
