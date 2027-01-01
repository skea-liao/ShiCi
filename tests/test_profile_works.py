"""人物志「诗词共建」：上传作品、可控展示、划线评论、编辑删除与相互回复。"""

from __future__ import annotations

import base64
import io
import sqlite3
import zipfile
from xml.sax.saxutils import escape as xml_escape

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


def test_work_recycle_bin_soft_delete_restore_and_purge(client, db_file):
    """删除作品先移入回收站：普通列表/搜索/详情不可见，评论保留；可恢复，彻底删除才清掉。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    created = _create_work(client, h1, title="黄州慢生活手记")
    assert created.status_code == 201, created.text
    wid = created.json()["id"]
    quote = "黄州"
    start = WORK_TEXT.find(quote)
    note = client.post(
        f"/api/v1/works/{wid}/notes",
        json={"block_key": "p0", "start": start, "end": start + 2, "quote": quote, "content": "黄州是关键。"},
        headers=h2,
    )
    assert note.status_code == 201, note.text
    anchor = note.json()["anchor_key"]

    assert client.get("/api/v1/works/recycle").status_code == 401
    assert client.delete(f"/api/v1/works/{wid}", headers=h2).status_code == 403
    assert client.delete(f"/api/v1/works/{wid}", headers=h1).status_code == 204

    # 回收站只对该作者可见，列表带删除时间与评论数。
    assert client.get("/api/v1/works/recycle", headers=h2).json()["total"] == 0
    recycle = client.get("/api/v1/works/recycle", headers=h1).json()
    assert recycle["total"] == 1
    item = recycle["items"][0]
    assert item["id"] == wid and item["title"] == "黄州慢生活手记"
    assert item["note_count"] == 1 and item["deleted_at"]
    assert item["profile_author"] == "苏轼" and item["can_edit"] is True

    # 回收站里的作品不出现在公开列表、我的作品、搜索结果与详情里。
    assert client.get("/api/v1/works", params={"profile_author": "苏轼"}).json()["total"] == 0
    assert client.get("/api/v1/works", params={"mine": "true"}, headers=h1).json()["total"] == 0
    sr = client.post("/api/v1/verses/search", json={"q": "慢生活手记", "limit": 5}, headers=h1)
    assert sr.status_code == 200 and sr.json()["works"]["total"] == 0
    assert client.get(f"/api/v1/works/{wid}").status_code == 404
    mine_detail = client.get(f"/api/v1/works/{wid}", headers=h1)
    assert mine_detail.status_code == 404 and "回收站" in mine_detail.json()["error"]["message"]
    assert client.patch(f"/api/v1/works/{wid}", json={"title": "改一下"}, headers=h1).status_code == 404
    assert client.get(f"/api/v1/works/{wid}/notes/{anchor}").status_code == 404
    assert client.post(
        f"/api/v1/works/{wid}/notes",
        json={"block_key": "p0", "start": start, "end": start + 2, "quote": quote, "content": "再写一条。"},
        headers=h2,
    ).status_code == 404

    # 其他人不能恢复/彻底删除；作者恢复后内容与评论原样回来。
    assert client.post(f"/api/v1/works/{wid}/restore", headers=h2).status_code == 403
    assert client.delete(f"/api/v1/works/{wid}/permanent", headers=h2).status_code == 403
    restored = client.post(f"/api/v1/works/{wid}/restore", headers=h1)
    assert restored.status_code == 200, restored.text
    data = restored.json()
    assert data["id"] == wid and data["note_count"] == 1 and data["deleted_at"] == ""
    assert data["paragraphs"][0]["text"] == WORK_TEXT.split("\n")[0]
    assert client.get("/api/v1/works/recycle", headers=h1).json()["total"] == 0
    assert client.get("/api/v1/works", params={"profile_author": "苏轼"}).json()["total"] == 1
    detail = client.get(f"/api/v1/works/{wid}/notes/{anchor}")
    assert detail.status_code == 200 and detail.json()["items"][0]["content"] == "黄州是关键。"
    sr2 = client.post("/api/v1/verses/search", json={"q": "慢生活手记", "limit": 5}, headers=h1)
    assert sr2.json()["works"]["total"] == 1

    # 未在回收站的作品不能直接彻底删除；移入后彻底删除会连评论一起清掉。
    assert client.delete(f"/api/v1/works/{wid}/permanent", headers=h1).status_code == 400
    assert client.delete(f"/api/v1/works/{wid}", headers=h1).status_code == 204
    # 重复移入回收站幂等，不重置删除时间语义，也不报错。
    assert client.delete(f"/api/v1/works/{wid}", headers=h1).status_code == 204
    assert client.delete(f"/api/v1/works/{wid}/permanent", headers=h1).status_code == 204
    assert client.get("/api/v1/works/recycle", headers=h1).json()["total"] == 0
    conn = sqlite3.connect(db_file)
    left = conn.execute("SELECT COUNT(*) FROM profile_note WHERE work_id = ?", (wid,)).fetchone()[0]
    conn.close()
    assert left == 0
    assert client.get(f"/api/v1/works/{wid}", headers=h1).status_code == 404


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

    # 删除作品：先移入回收站，评论保留；恢复后评论仍在，彻底删除才清理。
    assert client.delete(f"/api/v1/works/{wid}", headers=h1).status_code == 204
    conn = sqlite3.connect(db_file)
    kept = conn.execute("SELECT COUNT(*) FROM profile_note WHERE work_id = ?", (wid,)).fetchone()[0]
    conn.close()
    assert kept > 0
    assert client.get(endpoint).status_code == 404
    recycle = client.get("/api/v1/works/recycle", headers=h1).json()
    assert recycle["total"] == 1 and recycle["items"][0]["id"] == wid
    assert recycle["items"][0]["deleted_at"]
    restored = client.post(f"/api/v1/works/{wid}/restore", headers=h1)
    assert restored.status_code == 200 and restored.json()["note_count"] > 0
    assert client.get(endpoint).status_code == 200
    assert client.delete(f"/api/v1/works/{wid}", headers=h1).status_code == 204
    assert client.delete(f"/api/v1/works/{wid}/permanent", headers=h1).status_code == 204
    conn = sqlite3.connect(db_file)
    left = conn.execute("SELECT COUNT(*) FROM profile_note WHERE work_id = ?", (wid,)).fetchone()[0]
    conn.close()
    assert left == 0
    assert client.get(f"/api/v1/works/{wid}", headers=h1).status_code == 404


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
        "data-work-edit", "data-work-del", "data-pn-item",
        "commentMenuBtn('reply'", "commentMenuBtn('edit'", "commentMenuBtn('delete'",
        "pg-work-card", "/works?limit=6", "profile_author=",
        "/works/import", "data-we-url", "data-we-url-go", "data-we-author",
        'list="we-author-list"', "data-we-file", "arrayBufferToBase64",
        "personWorkLinks", "workSearchSection", "other: '其他'", "essay: '随笔'",
        "workParagraphClass", "deriveStyles", "result.blocks", "styles: deriveStyles(lines)",
        "workParagraphClass(p.style)", "p.verse_links", "work-vlink",
        "renderRecycle", "/works/recycle", "data-recycle-restore",
        "data-recycle-purge", "/restore", "/permanent", "已移入回收站",
        "enterWorkEdit", "workStyleOptions", "data-we-body", "data-we-tools",
        "data-we-style", "data-we-act", "data-we-save", "data-we-info-btn",
        "work-body-editing", "编辑正文", "＋上方插入", "＋下方插入",
        'data-back-to="#/people">‹ 返回人物志<',
        '<span class="co-tag">共建</span>', 'class="pg-work-card"',
        '文章、小说、评论都可以，支持划线共评',
    ):
        assert token in app, token
    for token in ('data-back-to="#/people/${encodeURIComponent(work.profile_author)}"',
                  '看${disp(work.profile_author)}人物志',
                  'class="gm-stats"',
                  '上传关于这些人物的文章、小说、评论'):
        assert token not in app, token
    for token in (
        ".gm-module{", ".wcard{", ".work-sheet{", ".pn-replies{",
        ".pn-edit{", ".pn-replybar{", ".work-editor{",
        ".person-works{", ".person-works-list{", ".we-url-row{",
        ".search-works{", ".prow-works{", ".pg-work-card{",
        ".ws-hero{", ".ws-subtitle{", ".ws-toc{", ".ws-chapter-title{",
        ".ws-callout{", ".ws-poem-title{", ".ws-verse{", ".ws-note{", ".ws-end{",
        ".recycle-title{", ".recycle-item{", ".recycle-btns{",
        ".we-editbar{", ".we-info{", ".work-body-editing{", ".we-block-tools{",
        ".we-bt-style{", ".we-bt-acts{", "body.work-editing .tabbar{",
        ".co-tag{", ".co-title{",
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
    conn.execute(
        """
        CREATE TABLE profile_work (
            id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, profile_author TEXT NOT NULL,
            author_id TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'article',
            title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
            paragraphs TEXT NOT NULL DEFAULT '[]', visibility TEXT NOT NULL DEFAULT 'public',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    init_schema(conn)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(profile_note)")}
    assert {"work_id", "parent_id", "updated_at", "anchor_key"} <= cols
    wcols = {r["name"] for r in conn.execute("PRAGMA table_info(profile_work)")}
    assert {"styles", "verse_links", "deleted_at"} <= wcols
    row = conn.execute("SELECT * FROM profile_note WHERE id = 'pnt_old'").fetchone()
    assert row["work_id"] == "" and row["parent_id"] == "" and row["anchor_key"].startswith("ann_")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "profile_work" in tables
    conn.close()


def test_work_kinds_custom_author_and_rekey_notes(client, db_file):
    """题材含「其他」；人物可自由填写并可改挂；改挂后评论随人物迁移、锚点可读。"""
    u, h = login(client, "阿岚")
    created = client.post(
        "/api/v1/profiles/张三/works",
        json={"kind": "other", "title": "张三小传", "content": "少年游历四方。\n后来归隐。", "visibility": "public"},
        headers=h,
    )
    assert created.status_code == 201, created.text
    work = created.json()
    assert work["profile_author"] == "张三" and work["kind"] == "other"
    assert work["kind_label"] == "其他"
    essay = client.post(
        "/api/v1/profiles/张三/works",
        json={"kind": "essay", "title": "随笔一则", "content": "随手记。", "visibility": "public"},
        headers=h,
    )
    assert essay.status_code == 201 and essay.json()["kind_label"] == "随笔"

    wid = work["id"]
    quote = "少年游历"
    start = "少年游历四方。".find(quote)
    note = client.post(
        f"/api/v1/works/{wid}/notes",
        json={"block_key": "p0", "start": start, "end": start + len(quote), "quote": quote, "content": "开篇点题。"},
        headers=h,
    )
    assert note.status_code == 201
    old_anchor = note.json()["anchor_key"]
    assert client.get(f"/api/v1/works/{wid}/notes/{old_anchor}").status_code == 200

    # 自己填写的人物也能出现在按人物筛选的作品列表里。
    assert client.get("/api/v1/works", params={"profile_author": "张三"}).json()["total"] == 2

    # 作者把作品改挂到另一个人物（李白）：作品与评论一起迁移，旧锚点失效、新锚点可读。
    patched = client.patch(
        f"/api/v1/works/{wid}", json={"profile_author": "李白"}, headers=h
    )
    assert patched.status_code == 200, patched.text
    moved = patched.json()
    assert moved["profile_author"] == "李白" and moved["note_count"] == 1
    assert client.get("/api/v1/works", params={"profile_author": "李白"}).json()["total"] == 1
    assert client.get("/api/v1/works", params={"profile_author": "张三"}).json()["total"] == 1
    assert len(moved["note_anchors"]) == 1
    new_anchor = moved["note_anchors"][0]["anchor_key"]
    assert new_anchor != old_anchor
    assert client.get(f"/api/v1/works/{wid}/notes/{old_anchor}").status_code == 404
    items = client.get(f"/api/v1/works/{wid}/notes/{new_anchor}").json()["items"]
    assert len(items) == 1 and items[0]["content"] == "开篇点题。"
    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT profile_id, anchor_key FROM profile_note WHERE work_id = ?", (wid,)
    ).fetchone()
    conn.close()
    assert row[0] == "李白" and row[1] == new_anchor

    # 人物名不能改成空。
    bad = client.patch(f"/api/v1/works/{wid}", json={"profile_author": "  "}, headers=h)
    assert bad.status_code == 400


def _docx_bytes(paragraphs):
    body = "".join(
        f"<w:p><w:r><w:t>{xml_escape(p)}</w:t></w:r></w:p>" for p in paragraphs
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_work_import_word_markdown_txt_and_url(client, monkeypatch):
    """上传前识别 Word(.docx) / Markdown / TXT / 网页链接，并自动整理段落。"""
    u, h = login(client, "阿岚")
    url = "/api/v1/works/import"

    assert client.post(url, json={"source": "file", "filename": "a.txt", "data": "eA=="}).status_code == 401

    # Word：保留段落，标题取文件名。
    raw = _docx_bytes(["黄州的日子", "他把日子过成诗。"])
    res = client.post(
        url,
        json={"source": "file", "filename": "黄州记.docx", "data": base64.b64encode(raw).decode()},
        headers=h,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["format"] == "docx" and data["format_label"] == "Word"
    assert data["title"] == "黄州记"
    assert data["paragraphs"] == ["黄州的日子", "他把日子过成诗。"]
    assert data["text"] == "黄州的日子\n他把日子过成诗。"

    # Markdown：剥掉标题井号 / 列表 / 粗体 / 链接语法，段内硬换行接回。
    md = "# 黄州记\n\n第一行\n第二行\n\n- **要点**一\n- [链接](https://example.com)\n"
    res = client.post(
        url,
        json={"source": "file", "filename": "黄州记.md", "data": base64.b64encode(md.encode()).decode()},
        headers=h,
    )
    data = res.json()
    assert data["format"] == "md" and data["format_label"] == "Markdown"
    assert data["paragraphs"] == ["黄州记", "第一行第二行", "要点一", "链接"]

    # TXT：有空行时按段合并硬换行；没有空行时一行一段。
    txt = "第一段。\n\n第一段换行\n接上。\n\n第二段。"
    res = client.post(
        url,
        json={"source": "file", "filename": "随手.txt", "data": base64.b64encode(txt.encode()).decode()},
        headers=h,
    )
    data = res.json()
    assert data["format"] == "txt" and data["title"] == "随手"
    assert data["paragraphs"] == ["第一段。", "第一段换行接上。", "第二段。"]
    res = client.post(
        url,
        json={"source": "file", "filename": "行.txt", "data": base64.b64encode("一行\n二行".encode()).decode()},
        headers=h,
    )
    assert res.json()["paragraphs"] == ["一行", "二行"]

    # 网页链接：抽取正文、标题，去导航 / 脚本与 h1 重复。
    from server import work_import as work_import_mod
    real_fetch_url = work_import_mod.fetch_url
    monkeypatch.setattr(
        work_import_mod,
        "fetch_url",
        lambda _url: (
            "<html><head><title>网页标题</title></head><body>"
            "<nav>菜单栏</nav><h1>大标题</h1>"
            "<p>第一段。</p><p>第二段<b>加粗</b>。</p>"
            "<script>bad()</script></body></html>"
        ),
    )
    res = client.post(url, json={"source": "url", "url": "https://example.com/a"}, headers=h)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["format"] == "url" and data["format_label"] == "网页"
    assert data["title"] == "网页标题"
    assert data["paragraphs"] == ["第一段。", "第二段加粗。"]

    # 超长自动截断到 5 万字并标记。
    long_md = "长" * 50050
    res = client.post(
        url,
        json={"source": "file", "filename": "长文.md", "data": base64.b64encode(long_md.encode()).decode()},
        headers=h,
    )
    data = res.json()
    assert data["truncated"] is True and data["char_count"] == 50000
    assert "50000" in data["warning"]

    # 旧版 .doc / 不支持的类型 / 损坏的 docx 都给出明确提示。
    for filename, payload, needle in (
        ("旧稿.doc", b"abc", "docx"),
        ("图片.png", b"abc", "仅支持"),
        ("坏文档.docx", b"not-a-zip", "无法解析"),
    ):
        r = client.post(
            url,
            json={"source": "file", "filename": filename, "data": base64.b64encode(payload).decode()},
            headers=h,
        )
        assert r.status_code == 400 and needle in r.json()["error"]["message"], r.text

    # 内网 / 本机链接与非 http 协议一律拒绝（避免 SSRF）；先还原 fetch_url 走真实校验。
    monkeypatch.setattr(work_import_mod, "fetch_url", real_fetch_url)
    for link in ("http://127.0.0.1:8100/", "http://localhost/", "ftp://example.com/a"):
        r = client.post(url, json={"source": "url", "url": link}, headers=h)
        assert r.status_code == 400, (link, r.text)


def test_url_import_article_container_and_wechat(client, monkeypatch):
    """网页优先取文章主体；公众号只取 #js_content 与标题；读不到正文给出明确提示。"""
    u, h = login(client, "阿岚")
    url = "/api/v1/works/import"
    from server import work_import as wi

    # 抓取上限已按需放宽（原 2MB / 10 秒）。
    assert wi.MAX_URL_BYTES >= 6 * 1024 * 1024 and wi.URL_TIMEOUT >= 15

    article_html = (
        "<html><head><title>站点名</title></head><body>"
        "<header>站点导航</header>"
        "<article><h1>文章标题</h1><p>正文第一段。</p><p>第二段<b>加粗</b>。</p></article>"
        "<aside>相关推荐</aside><footer>页脚</footer></body></html>"
    )
    meta_html = (
        "<html><head><title>站点名 - 页面名</title>"
        '<meta property="og:title" content="真正标题"></head><body>'
        '<div class="post-content"><p>只有正文。</p></div>'
        "<div>评论区文字</div></body></html>"
    )
    wechat_html = (
        "<html><head><title>微信公众平台</title>"
        '<meta property="og:title" content="在黄州，把日子过成诗"></head><body>'
        '<h1 id="activity-name">在黄州，把日子过成诗</h1>'
        '<div class="rich_media_content js_underline_content" id="js_content">'
        "<section><p>第一段。</p><p>第二段<br>换行。</p>"
        '<mp-style-type data-value="3"></mp-style-type><script>bad()</script></section></div>'
        '<div class="qr">扫码关注</div><p>页脚</p></body></html>'
    )
    blocked_html = "<html><head><title>微信公众平台</title></head><body><p>环境异常，请稍后再试</p></body></html>"
    pages = {
        "https://example.com/post": article_html,
        "https://example.com/meta": meta_html,
        "https://mp.weixin.qq.com/s/demo": wechat_html,
        "https://mp.weixin.qq.com/s/blocked": blocked_html,
    }
    monkeypatch.setattr(wi, "fetch_url", lambda link: pages[link])

    res = client.post(url, json={"source": "url", "url": "https://example.com/post"}, headers=h)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["title"] == "文章标题"
    assert data["paragraphs"] == ["正文第一段。", "第二段加粗。"], data

    res = client.post(url, json={"source": "url", "url": "https://example.com/meta"}, headers=h)
    data = res.json()
    assert data["title"] == "真正标题"
    assert data["paragraphs"] == ["只有正文。"], data

    res = client.post(url, json={"source": "url", "url": "https://mp.weixin.qq.com/s/demo"}, headers=h)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["format"] == "url" and data["format_label"] == "网页"
    assert data["title"] == "在黄州，把日子过成诗"
    assert data["paragraphs"] == ["第一段。", "第二段", "换行。"], data
    assert "扫码关注" not in data["text"] and "页脚" not in data["text"]

    # 公众号页面没有正文容器（如验证 / 环境异常页）时明确提示复制正文，而不是吞进整页杂项。
    res = client.post(url, json={"source": "url", "url": "https://mp.weixin.qq.com/s/blocked"}, headers=h)
    assert res.status_code == 400
    assert "复制正文" in res.json()["error"]["message"]


def test_work_preserves_styles_and_marks_clickable_verse(client):
    """共建作品保存段落样式，诗句段返回可点开全诗的 verse_links；普通作品保持普通段落。"""
    u, h = login(client, "阿岚")
    content = "苏东坡 · 一百首\n诗与词 · 原文与生平\n床前明月光疑是地上霜\n举头望明月低头思故乡"
    styles = ["hero", "subtitle", "verse", "verse"]
    res = client.post(
        "/api/v1/profiles/苏轼/works",
        json={
            "kind": "article", "title": "静夜思与苏轼", "content": content,
            "styles": styles, "visibility": "public",
        },
        headers=h,
    )
    assert res.status_code == 201, res.text
    work = res.json()
    paragraphs = work["paragraphs"]
    assert [p["style"] for p in paragraphs] == styles
    verse0 = paragraphs[2]
    assert verse0["text"] == "床前明月光疑是地上霜"
    assert verse0["verse_links"], verse0
    first = verse0["verse_links"][0]
    assert first["verse_id"] and first["start"] >= 0 and first["end"] <= len(verse0["text"])
    assert paragraphs[0]["verse_links"] == []
    assert paragraphs[1]["style"] == "subtitle"

    # 样式数量必须与正文段落一致。
    bad = client.post(
        "/api/v1/profiles/苏轼/works",
        json={"kind": "article", "title": "不一致", "content": "一句。\n二句。", "styles": ["hero"]},
        headers=h,
    )
    assert bad.status_code == 400

    # 编辑时传 styles 保留并更新排版；不传 styles 则退回普通段落并清空诗句链接。
    wid = work["id"]
    edited = client.patch(
        f"/api/v1/works/{wid}",
        json={
            "content": "苏东坡 · 一百首\n新的题记\n床前明月光疑是地上霜",
            "styles": ["hero", "subtitle", "verse"],
        },
        headers=h,
    )
    assert edited.status_code == 200, edited.text
    epara = edited.json()["paragraphs"]
    assert [p["style"] for p in epara] == ["hero", "subtitle", "verse"]
    assert epara[2]["verse_links"]

    plain_edit = client.patch(
        f"/api/v1/works/{wid}",
        json={"content": "普通正文。"},
        headers=h,
    )
    assert plain_edit.status_code == 200
    p0 = plain_edit.json()["paragraphs"][0]
    assert p0["style"] == "p" and p0["verse_links"] == []


def test_verse_fallback_matches_short_clauses_whole_line(client):
    """每段不足 4 字的词句（如「转朱阁，低绮户，照无眠」）整行/整句规范化精确命中时也能补上诗句链接。"""
    u, h = login(client, "阿岚")
    text = "床前，明月光，疑是，地上霜。"
    res = client.post(
        "/api/v1/profiles/苏轼/works",
        json={
            "kind": "article", "title": "短句整行匹配", "content": text,
            "styles": ["verse"], "visibility": "public",
        },
        headers=h,
    )
    assert res.status_code == 201, res.text
    para = res.json()["paragraphs"][0]
    assert para["style"] == "verse"
    assert len(para["verse_links"]) == 1, para["verse_links"]
    link = para["verse_links"][0]
    assert link["verse_id"] == "v_test_1"
    assert link["start"] == 0 and link["end"] == len(text)
    assert link["title"] == "静夜思"


def test_verse_fallback_uses_line_alias(client, monkeypatch):
    """整行短句与库内通行文本存在异文时，按整句别名精确回退命中（不做模糊猜测）。"""
    from scripts.poetry_search import VERSE_ALIASES
    monkeypatch.setitem(VERSE_ALIASES, "窗前明月光疑是地上霜", "床前明月光疑是地上霜")
    u, h = login(client, "阿岚")
    text = "窗前，明月光，疑是，地上霜。"
    res = client.post(
        "/api/v1/profiles/苏轼/works",
        json={
            "kind": "article", "title": "整句异文命中", "content": text,
            "styles": ["verse"], "visibility": "public",
        },
        headers=h,
    )
    assert res.status_code == 201, res.text
    links = res.json()["paragraphs"][0]["verse_links"]
    assert len(links) == 1 and links[0]["verse_id"] == "v_test_1"
    assert links[0]["start"] == 0 and links[0]["end"] == len(text)


def test_wechat_import_keeps_article_structure_and_drops_promo(client, monkeypatch):
    """公众号导入保留分层排版样式、清理文末引导语，返回 blocks/styles 供编辑器继续保存。"""
    u, h = login(client, "阿岚")
    from server import work_import as wi
    html = (
        "<html><head><title>微信公众平台</title>"
        '<meta property="og:title" content="读懂苏东坡的一百首诗词"></head><body>'
        '<h1 id="activity-name">读懂苏东坡的一百首诗词</h1>'
        '<div class="rich_media_content" id="js_content">'
        '<section>'
        '<section style="text-align:center;">'
        '<section style="font-size:29px;font-weight:600;letter-spacing:5px;">苏东坡 · 一百首</section>'
        '<section style="font-size:13px;color:rgb(138,122,100);">诗与词 · 原文与生平</section>'
        "</section>"
        '<section style="font-size:10.5px;color:rgb(180,155,120);text-align:center;">卷 一</section>'
        '<section style="font-size:19px;text-align:center;letter-spacing:5px;">出蜀与初仕</section>'
        '<section style="background-color:rgb(243,236,221);padding:14px 16px;font-size:14px;text-align:justify;">卷首语。</section>'
        '<section style="font-size:10.5px;color:rgb(196,174,140);">01 / 100</section>'
        '<section style="font-size:17.5px;font-weight:600;">和子由渑池怀旧</section>'
        '<section style="font-size:17px;line-height:2.18;color:rgb(36,30,24);">'
        "人生到处知何似，应似飞鸿踏雪泥。<br/>泥上偶然留指爪，鸿飞那复计东西。"
        "</section>"
        '<section style="font-size:14.5px;text-align:justify;">赴凤翔上任，弟弟苏辙送他。</section>'
        '<section style="text-align:center;padding:4px 0px;white-space:nowrap;">'
        '<span style="display:inline-block;width:1.5em;"><span>一</span></span>'
        '<span style="display:inline-block;width:7em;"><span>出蜀与初仕</span></span>'
        '<span style="color:rgb(176,161,139);font-size:11.5px;">1037—1072</span></section>'
        '<section style="text-align:center;font-size:11px;color:rgb(180,155,120);">— 完 —</section>'
        "</section>"
        '<section class="mp_common_product_iframe_wrp"></section>'
        '<section>往期精彩回顾：扫码关注我们</section>'
        "</div></body></html>"
    )
    monkeypatch.setattr(wi, "fetch_url", lambda _url: html)
    res = client.post(
        "/api/v1/works/import", json={"source": "url", "url": "https://mp.weixin.qq.com/s/demo"}, headers=h
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["title"] == "读懂苏东坡的一百首诗词"
    styles = data["styles"]
    assert styles == [
        "hero", "subtitle", "chapter-label", "chapter-title", "callout",
        "poem-index", "poem-title", "verse", "verse", "note", "toc", "end",
    ], styles
    assert data["paragraphs"][0] == "苏东坡 · 一百首"
    assert data["paragraphs"][7] == "人生到处知何似，应似飞鸿踏雪泥。"
    assert data["paragraphs"][8] == "泥上偶然留指爪，鸿飞那复计东西。"
    assert data["paragraphs"][10] == "一\u2003出蜀与初仕\u20031037—1072"
    assert data["blocks"][0] == {"text": "苏东坡 · 一百首", "style": "hero"}
    assert all("扫码" not in p and "往期" not in p for p in data["paragraphs"])
    assert data["truncated"] is False


def test_works_searchable_and_cross_linked(client):
    """共建作品可被搜索命中（标题 / 人物 / 正文），私密作品仅作者可搜到。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    created = _create_work(
        client, h1, title="东坡在黄州的慢生活", content="竹杖芒鞋轻胜马，谁怕？\n一蓑烟雨任平生。"
    )
    wid = created.json()["id"]
    private = _create_work(
        client, h1, title="私密手记", content="只给自己看的草稿。", visibility="private"
    ).json()["id"]
    assert private

    def search(q, headers=None):
        r = client.post("/api/v1/verses/search", json={"q": q, "limit": 5}, headers=headers or {})
        assert r.status_code == 200, r.text
        return r.json()

    by_title = search("慢生活")
    assert by_title["works"]["total"] == 1
    item = by_title["works"]["items"][0]
    assert item["id"] == wid and item["profile_author"] == "苏轼"
    assert item["kind_label"] == "文章" and "paragraphs" not in item

    # 搜人物名也能带出关于这个人物的共建作品。
    by_author = search("苏轼")
    assert any(w["id"] == wid for w in by_author["works"]["items"])

    # 正文命中。
    by_body = search("竹杖芒鞋")
    assert any(w["id"] == wid for w in by_body["works"]["items"])

    # 单字不扫正文：两万字长文几乎含所有常用字，不能随便搜个「鞋」就把它顶出来。
    assert search("鞋")["works"]["total"] == 0
    assert search("芒鞋")["works"]["total"] == 1

    # 作品区排在诗句结果之后（不再压过查诗主结果）。
    assert "body.innerHTML = poemHtml + ctx.worksHtml;" in client.get("/app/app.js").text
    assert "看看下面的共建作品" in client.get("/app/app.js").text

    # 私密作品：匿名与别人搜不到，作者本人能搜到。
    assert search("私密手记")["works"]["total"] == 0
    assert search("私密手记", h2)["works"]["total"] == 0
    mine = search("私密手记", h1)
    assert mine["works"]["total"] == 1 and mine["works"]["items"][0]["id"] == private

    # 作品阅读页 / 人物各页的前端互跳契约。
    app = client.get("/app/app.js").text
    for token in (
        "personWorkLinks(author, works)",
        "personWorkLinks(data.author, works)",
        "personWorkLinks(author, wdata)",
        "workSearchSection(worksData)",
        "读${disp(work.profile_author)}长文",
        "看${disp(work.profile_author)}年谱",
        "pg-work-card",
    ):
        assert token in app, token


def test_works_search_relevance_title_before_body(client):
    """标题命中的作品排在仅正文命中的作品之前；单字只匹配标题/简介/人物。"""
    _, h = login(client, "阿岚")
    title_hit = _create_work(
        client, h, title="雪夜访戴记", summary="", content="一段与检索词无关的正文。"
    ).json()["id"]
    body_hit = _create_work(
        client, h, title="读诗杂记", summary="一段普通的读书札记。",
        content="那晚雪夜清寒，梅花正开。"
    ).json()["id"]

    def search(q):
        r = client.post("/api/v1/verses/search", json={"q": q, "limit": 5}, headers={})
        assert r.status_code == 200, r.text
        return r.json()["works"]

    both = search("雪夜")
    assert [w["id"] for w in both["items"]] == [title_hit, body_hit]
    # 单字「梅」只在 body_hit 正文里出现：不应命中任何作品
    assert search("梅")["total"] == 0
    # 单字「雪」在 title_hit 标题里出现：正常命中
    snow = search("雪")
    assert [w["id"] for w in snow["items"]] == [title_hit]


def test_work_links_show_creator_and_comment_count_v01016(client):
    """v0.101.6：人物志列表与人物资料页的「共建」作品链接显示创建人和评论数。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 人物志「读者笔下的人物」卡片 .pg-work-card
    people = app[app.index("async function renderPeople("):app.index("async function renderProfile(")]
    assert 'class="pg-work-card"' in people
    assert "w.creator && w.creator.nickname" in people
    assert "Number(w.note_count || 0)" in people
    assert "条评论</span>" in people

    # 长文/年谱/诗作/作者页共用的 person-work-link
    bar = app[app.index("function personWorkLinks("):app.index("function workSearchSection(")]
    assert 'class="person-work-link"' in bar
    assert "w.creator && w.creator.nickname" in bar
    assert "Number(w.note_count || 0)" in bar
    assert "<span class=\"co-meta\">" in bar

    # 元信息样式：更小字号、随共建色、可折行
    assert ".co-meta{" in styles
    assert ".pg-work-meta{" in styles
    assert "flex-wrap:wrap" in styles[styles.index(".prow-works a{"):styles.index(".prow-works a em{")]
    assert "flex-wrap:wrap" in styles[styles.index(".person-work-link{"):styles.index(".person-work-link em{")]


def test_work_detects_verses_in_plain_paragraphs(client):
    """写作识别统一：普通正文段落里引用的诗句也要能点开全诗，不只限诗句段。"""
    u, h = login(client, "阿岚")
    content = "读到李白那一句，忽然想起床前明月光疑是地上霜，便觉得夜也近了。"
    res = client.post(
        "/api/v1/profiles/李白/works",
        json={"kind": "essay", "title": "夜读", "content": content, "styles": ["p"]},
        headers=h,
    )
    assert res.status_code == 201, res.text
    para = res.json()["paragraphs"][0]
    assert para["style"] == "p"
    assert para["verse_links"], para
    assert any("床前明月光" in (l.get("content") or "") for l in para["verse_links"])
