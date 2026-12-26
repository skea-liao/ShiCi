"""人物志「诗词共建」：上传作品、可控展示、划线评论、编辑删除与相互回复。"""

from __future__ import annotations

import sqlite3

from server import profile_notes as notes_mod
from tests.helpers import login

WORK_TEXT = "第一段：写苏轼在黄州的日子。\n第二段：他在这里写下许多名篇。\n第三段：也把日常过成了诗。"


def _create_work(client, headers, **overrides):
    body = {
        "kind": "article",
        "title": "在黄州的日子",
        "summary": "一篇关于苏轼黄州生活的随笔",
        "content": WORK_TEXT,
        "visibility": "public",
    }
    body.update(overrides)
    return client.post("/api/v1/profiles/苏轼/works", json=body, headers=headers)


def test_profile_work_upload_visibility_and_management(client, db_file):
    """登录后上传公开/私密作品；公开可读，私密仅作者可见；作者可改可删。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")

    anon = _create_work(client, {}, title="匿名作品")
    assert anon.status_code == 401

    created = _create_work(client, h1)
    assert created.status_code == 201, created.text
    work = created.json()
    wid = work["id"]
    assert work["profile_author"] == "苏轼"
    assert work["kind"] == "article" and work["kind_label"] == "文章"
    assert work["creator"]["nickname"] == "阿岚"
    assert work["visibility"] == "public" and work["mine"] is True
    assert work["can_edit"] is True and work["note_count"] == 0
    assert [p["block_key"] for p in work["paragraphs"]] == ["p0", "p1", "p2"]
    assert work["char_count"] == len(WORK_TEXT.replace("\n", ""))

    listing = client.get("/api/v1/works").json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == wid
    assert "paragraphs" not in listing["items"][0]
    assert listing["annotation_total"] == 0

    anon_detail = client.get(f"/api/v1/works/{wid}")
    assert anon_detail.status_code == 200
    detail = anon_detail.json()
    assert detail["title"] == "在黄州的日子"
    assert len(detail["paragraphs"]) == 3 and detail["mine"] is False
    assert detail["can_edit"] is False

    # 作者改为仅自己可见：匿名与另一位读者都读不到；作者自己仍能读到并在列表看到。
    patched = client.patch(
        f"/api/v1/works/{wid}", json={"visibility": "private"}, headers=h1
    )
    assert patched.status_code == 200 and patched.json()["visibility"] == "private"
    assert client.get(f"/api/v1/works/{wid}").status_code == 404
    assert client.get(f"/api/v1/works/{wid}", headers=h2).status_code == 404
    assert client.get("/api/v1/works").json()["total"] == 0
    assert client.get("/api/v1/works", headers=h2).json()["total"] == 0
    mine = client.get("/api/v1/works", params={"mine": "true"}, headers=h1).json()
    assert mine["total"] == 1 and mine["items"][0]["id"] == wid
    assert client.get("/api/v1/works", params={"mine": "true"}).status_code == 401

    # 另一位用户不能改 / 删；作者可编辑标题、简介与正文。
    assert client.patch(
        f"/api/v1/works/{wid}", json={"title": "改一下"}, headers=h2
    ).status_code == 403
    assert client.delete(f"/api/v1/works/{wid}", headers=h2).status_code == 403
    edited = client.patch(
        f"/api/v1/works/{wid}",
        json={"title": "黄州：把日子过成诗", "summary": "", "content": "新正文一段。\n新正文二段。"},
        headers=h1,
    )
    assert edited.status_code == 200
    data = edited.json()
    assert data["title"] == "黄州：把日子过成诗"
    assert data["paragraphs"][0]["text"] == "新正文一段。"
    assert data["summary"].startswith("新正文一段") and data["edited"] is True

    assert client.get(
        "/api/v1/works", params={"profile_author": "苏轼"}, headers=h1
    ).json()["total"] == 1
    assert client.get(
        "/api/v1/works", params={"profile_author": "李白"}, headers=h1
    ).json()["total"] == 0

    assert client.delete(f"/api/v1/works/{wid}", headers=h1).status_code == 204
    assert client.get(f"/api/v1/works/{wid}", headers=h1).status_code == 404
    assert client.get("/api/v1/works", headers=h1).json()["total"] == 0


def test_profile_work_validation(client):
    u, h = login(client, "阿岚")
    bad_cases = [
        {"kind": "bad", "title": "x", "content": "正文"},
        {"kind": "article", "title": "", "content": "正文"},
        {"kind": "article", "title": "标题", "content": ""},
        {"kind": "article", "title": "标题", "content": "正文", "visibility": "secret"},
        {"kind": "article", "title": "标题", "content": "正文", "summary": "长" * 301},
    ]
    for case in bad_cases:
        r = client.post("/api/v1/profiles/苏轼/works", json=case, headers=h)
        assert r.status_code == 400, (case, r.text)
    assert client.post(
        "/api/v1/profiles/苏轼/works",
        json={"kind": "article", "title": "x", "content": "正文", "summary": "s"},
    ).status_code == 401


def test_work_annotations_edit_reply_delete(client, db_file):
    """共建作品可划线评论、匿名可读、作者可编辑删除、读者相互回复、删作品清评论。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    wid = _create_work(client, h1).json()["id"]
    quote = "苏轼在黄州的日子"
    start = WORK_TEXT.find(quote)
    assert start >= 0
    endpoint = f"/api/v1/works/{wid}/notes"

    # 匿名不能写；评论锚点必须落在段落里。
    body = {"block_key": "p0", "start": start, "end": start + len(quote), "quote": quote, "content": "开篇就把处境点出来了"}
    assert client.post(endpoint, json=body).status_code == 401
    for bad in (
        {**body, "block_key": "p9"},
        {**body, "quote": "这段不在原文中"},
        {**body, "start": 0, "end": 999},
    ):
        r = client.post(endpoint, json=bad, headers=h1)
        assert r.status_code == 400, (bad, r.text)

    n1 = client.post(endpoint, json=body, headers=h1).json()
    anchor = n1["anchor_key"]
    assert n1["work_id"] == wid and n1["quote"] == quote
    n2 = client.post(
        endpoint,
        json={**body, "content": "黄州也是他真正开始写东坡的地方。"},
        headers=h2,
    ).json()

    # 匿名读者也能看锚点与评论。
    anchors = client.get(endpoint).json()
    assert anchors["total"] == 2
    assert len(anchors["anchors"]) == 1 and anchors["anchors"][0]["anchor_key"] == anchor
    detail = client.get(f"{endpoint}/{anchor}").json()
    assert {it["author"]["nickname"] for it in detail["items"]} == {"阿岚", "老廖"}
    assert all(it["mine"] is False for it in detail["items"])

    # 相互回复：老廖回复阿岚，阿岚再回复老廖的回复。
    reply = client.post(
        f"{endpoint}/{n1['id']}/replies", json={"content": "同意，这段最关键。"}, headers=h2
    )
    assert reply.status_code == 201, reply.text
    r1 = reply.json()
    assert r1["parent_id"] == n1["id"] and r1["anchor_key"] == anchor
    assert r1["reply_to"]["nickname"] == "阿岚"
    nested = client.post(
        f"{endpoint}/{r1['id']}/replies", json={"content": "我也补一句。"}, headers=h1
    )
    assert nested.status_code == 201
    r2 = nested.json()
    assert r2["parent_id"] == r1["id"] and r2["reply_to"]["nickname"] == "老廖"

    # 作者编辑自己的评论；别人不能编辑。
    assert client.patch(
        f"{endpoint}/{n1['id']}", json={"content": "改一下"}, headers=h2
    ).status_code == 403
    edited = client.patch(
        f"{endpoint}/{n1['id']}", json={"content": "开篇一句，把处境与心气都点出来了。"}, headers=h1
    )
    assert edited.status_code == 200
    ej = edited.json()
    assert ej["edited"] is True and ej["anchor_key"] == anchor
    assert ej["updated_at"] >= ej["created_at"]

    # 删除自己的顶层评论：下面别人的回复保留并上浮，不丢评论。
    assert client.delete(f"{endpoint}/{n1['id']}", headers=h2).status_code == 403
    assert client.delete(f"{endpoint}/{n1['id']}", headers=h1).status_code == 204
    after_delete = client.get(f"{endpoint}/{anchor}").json()["items"]
    ids = {it["id"]: it for it in after_delete}
    assert r1["id"] in ids and ids[r1["id"]]["parent_id"] == ""
    assert r2["id"] in ids and ids[r2["id"]]["parent_id"] == r1["id"]
    assert n1["id"] not in ids
    assert n2["id"] in ids

    # 删除作品：作品与其全部评论一并清理。
    assert client.delete(f"/api/v1/works/{wid}", headers=h1).status_code == 204
    conn = sqlite3.connect(db_file)
    left = conn.execute("SELECT COUNT(*) FROM profile_note WHERE work_id = ?", (wid,)).fetchone()[0]
    conn.close()
    assert left == 0
    assert client.get(endpoint).status_code == 404


def test_work_content_edit_relocates_annotations(client, db_file):
    """编辑作品正文时按原句重定位批注；原句被删掉才清理对应评论。"""
    u, h = login(client, "阿岚")
    wid = _create_work(
        client, h, content="苏轼在黄州写下了许多名篇。", title="黄州"
    ).json()["id"]
    quote = "黄州"
    start = "苏轼在黄州写下了许多名篇。".find(quote)
    n = client.post(
        f"/api/v1/works/{wid}/notes",
        json={"block_key": "p0", "start": start, "end": start + 2, "quote": quote, "content": "黄州是关键。"},
        headers=h,
    ).json()
    old_anchor = n["anchor_key"]

    updated = client.patch(
        f"/api/v1/works/{wid}",
        json={"content": "元丰年间，苏轼在黄州写下了许多名篇。"},
        headers=h,
    )
    assert updated.status_code == 200
    data = updated.json()
    assert data["note_count"] == 1
    new_start = "元丰年间，苏轼在黄州写下了许多名篇。".find(quote)
    anchors = data["note_anchors"]
    assert len(anchors) == 1 and anchors[0]["quote"] == quote
    assert anchors[0]["start"] == new_start and anchors[0]["end"] == new_start + 2
    new_anchor = anchors[0]["anchor_key"]
    assert new_anchor != old_anchor
    assert client.get(f"/api/v1/works/{wid}/notes/{old_anchor}").status_code == 404
    assert client.get(f"/api/v1/works/{wid}/notes/{new_anchor}").status_code == 200

    # 原句彻底删掉：无法溯源的旧评论清理，不留下悬空锚点。
    gone = client.patch(
        f"/api/v1/works/{wid}", json={"content": "元丰年间，苏轼写下了许多名篇。"}, headers=h
    )
    assert gone.status_code == 200
    assert gone.json()["note_count"] == 0
    conn = sqlite3.connect(db_file)
    left = conn.execute("SELECT COUNT(*) FROM profile_note WHERE work_id = ?", (wid,)).fetchone()[0]
    conn.close()
    assert left == 0


def test_profile_longform_note_edit_reply_and_anonymous_read(client):
    """原有长文批注也支持匿名读、作者编辑与相互回复。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    blocks = notes_mod.block_map("sushi")
    key, display = next((k, v) for k, v in blocks.items() if len(v) >= 6)
    quote = display[:6]
    body = {
        "block_key": key, "start": 0, "end": len(quote), "quote": quote,
        "content": "先留一条想法。",
    }
    assert client.post("/api/v1/profiles/苏轼/notes", json=body).status_code == 401
    n1 = client.post("/api/v1/profiles/苏轼/notes", json=body, headers=h1).json()
    anchor = n1["anchor_key"]
    assert client.get(f"/api/v1/profiles/苏轼/notes/{anchor}").status_code == 200

    r = client.post(
        f"/api/v1/profiles/苏轼/notes/{n1['id']}/replies",
        json={"content": "我接一句。"}, headers=h2,
    )
    assert r.status_code == 201 and r.json()["parent_id"] == n1["id"]

    assert client.patch(
        f"/api/v1/profiles/苏轼/notes/{n1['id']}",
        json={"content": "改一下"}, headers=h2,
    ).status_code == 403
    edited = client.patch(
        f"/api/v1/profiles/苏轼/notes/{n1['id']}",
        json={"content": "想法补充得更完整了。"}, headers=h1,
    )
    assert edited.status_code == 200 and edited.json()["content"] == "想法补充得更完整了。"
    items = client.get(f"/api/v1/profiles/苏轼/notes/{anchor}").json()["items"]
    assert len(items) == 2 and any(it["parent_id"] == n1["id"] for it in items)

    # 长文路径不能越界修改/删除作品下的评论。
    wid = _create_work(client, h1).json()["id"]
    start = WORK_TEXT.find("苏轼在黄州")
    wn = client.post(
        f"/api/v1/works/{wid}/notes",
        json={"block_key": "p0", "start": start, "end": start + 7, "quote": "苏轼在黄州", "content": "作品评论"},
        headers=h1,
    ).json()
    assert client.patch(
        f"/api/v1/profiles/苏轼/notes/{wn['id']}", json={"content": "串路径"}, headers=h1
    ).status_code == 404
    assert client.delete(
        f"/api/v1/profiles/苏轼/notes/{wn['id']}", headers=h1
    ).status_code == 404


def test_web_profile_works_contract(client):
    app = client.get("/app/app.js").text
    css = client.get("/app/styles.css").text
    for token in (
        "renderWork", "openWorkEditorSheet", "openAnnotationSheet",
        "bindWorkSelection", "plainAnnotatedHtml", "data-work-upload",
        "data-work-edit", "data-work-del", "data-pn-reply", "data-pn-edit",
        "data-pn-del", "gm-module", "/works?limit=6", "profile_author=",
    ):
        assert token in app, token
    for token in (
        ".gm-module{", ".wcard{", ".work-sheet{", ".pn-replies{",
        ".pn-edit{", ".pn-replybar{", ".work-editor{",
    ):
        assert token in css, token


def test_init_schema_migrates_profile_note_and_creates_work_table(tmp_path):
    """旧库启动自动补 work_id/parent_id/updated_at 列、回填锚点键并建作品表。"""
    from server.db import init_schema

    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE profile_note (
            id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, block_key TEXT NOT NULL,
            start INTEGER NOT NULL, end INTEGER NOT NULL, quote TEXT NOT NULL,
            author_id TEXT NOT NULL, content TEXT NOT NULL,
            verse_links TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "INSERT INTO profile_note VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("pnt_old", "sushi", "intro:0", 0, 2, "苏轼", "u1", "旧批注", "[]", "2026-01-01T00:00:00Z"),
    )
    conn.commit()
    init_schema(conn)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(profile_note)")}
    assert {"work_id", "parent_id", "updated_at", "anchor_key"} <= cols
    row = conn.execute("SELECT * FROM profile_note WHERE id = 'pnt_old'").fetchone()
    assert row["work_id"] == "" and row["parent_id"] == "" and row["anchor_key"].startswith("ann_")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "profile_work" in tables
    conn.close()
