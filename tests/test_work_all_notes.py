"""共建作品正文页：编辑/删除收进偏角菜单，新增全文评论汇总与跳转定位。"""

from __future__ import annotations

from tests.helpers import login
from tests.test_profile_works import WORK_TEXT, _create_work


def _note_body(block_key: str, display: str, quote: str, content: str) -> dict:
    start = display.find(quote)
    assert start >= 0
    return {
        "block_key": block_key,
        "start": start,
        "end": start + len(quote),
        "quote": quote,
        "content": content,
    }


def test_work_all_notes_groups_in_body_order_with_replies(client, db_file):
    """全文评论按正文顺序分组，含划线句、评论与回复；私密作品他人不可读。"""
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    wid = _create_work(client, h1).json()["id"]
    ep = f"/api/v1/works/{wid}/notes"
    p0, p1 = WORK_TEXT.split("\n")[:2]
    q1, q2 = "苏轼在黄州的日子", "他在这里写下许多名篇"

    # 先创第二段、再创第一段，验证输出按正文顺序而非创建顺序
    n2 = client.post(ep, json=_note_body("p1", p1, q2, "第二段评论"), headers=h1).json()
    n1 = client.post(ep, json=_note_body("p0", p0, q1, "第一段评论"), headers=h2).json()
    reply = client.post(
        f"{ep}/{n1['id']}/replies", json={"content": "第一段回复"}, headers=h1
    ).json()

    r = client.get(f"{ep}/all")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total"] == 3 and len(data["groups"]) == 2
    assert [g["block_key"] for g in data["groups"]] == ["p0", "p1"]
    assert data["groups"][0]["quote"] == q1 and data["groups"][0]["count"] == 2
    assert {it["id"] for it in data["groups"][0]["items"]} == {n1["id"], reply["id"]}
    assert data["groups"][0]["items"][1]["reply_to"]["nickname"] == "老廖"
    assert data["groups"][1]["quote"] == q2 and data["groups"][1]["items"][0]["id"] == n2["id"]

    # 空评论作品返回空分组
    empty_wid = _create_work(client, h2, title="另一篇").json()["id"]
    assert client.get(f"/api/v1/works/{empty_wid}/notes/all").json() == {"total": 0, "groups": []}

    # 私密作品只作者可读
    priv_wid = _create_work(client, h1, title="私密稿", visibility="private").json()["id"]
    assert client.get(f"/api/v1/works/{priv_wid}/notes/all", headers=h1).status_code == 200
    assert client.get(f"/api/v1/works/{priv_wid}/notes/all", headers=h2).status_code == 404


def test_work_page_all_notes_and_offset_actions_contract(client):
    """正文页：编辑/删除收进偏角菜单；全文评论弹层可点回具体划线位置。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 编辑/删除移到右上角「···」，不再居中占主视觉
    assert 'class="work-own"' in app
    assert 'data-work-more-menu' in app and 'data-work-edit' in app and 'data-work-del' in app
    assert 'class="work-actions"' not in app
    assert '.work-own{position:absolute;top:6px;right:2px' in styles
    assert '.work-more-menu[hidden]{display:none}' in styles

    # 总览入口只保留 meta 行显眼的「N 条评论 ›」，去掉另起一行的独立胶囊按钮
    assert 'class="work-meta-cmt" data-note-all' in app
    assert 'work-cmt-entry' not in app and 'work-all-cmts' not in app
    assert '.work-meta-cmt,.note-all-btn{' in styles and 'font-weight:700' in styles

    # 全文评论入口与聚合接口：直接复用统一评论弹层内核，支持回复/编辑/删除
    assert '/notes/all`' in app and 'scope: \'work\', targetId: workId, all: true' in app
    assert 'async function openAnnotationSheet({' in app and 'const findItem = (id)' in app
    assert 'bindCommentMenu(body,' in app and 'commentMenuBtn(\'reply\'' in app
    assert 'commentMenuBtn(\'edit\'' in app and 'commentMenuBtn(\'delete\'' in app
    assert '[data-pn-edit-save],[data-pn-edit-cancel]' in app
    assert '.wan-quote{' in styles

    # 划线句占满整行，定位入口内联在句末（不预留大片空白列）
    assert 'class="wan-jump"' in app and '.wan-quote-txt{display:block;width:100%}' in styles
    assert '.wan-jump-hint' not in app and '.wan-jump-hint' not in styles

    # 点击划线句或「定位正文」跳回正文对应划线位置并高亮
    assert 'async function focusNoteAnchor(anchorKey, blockKey, options = {})' in app
    assert '.pf-annot[data-ann-key="' in app
    assert "target.scrollIntoView({ behavior: 'smooth', block: 'center' })" in app
    assert '.pf-annot-focus{' in styles


def test_all_scopes_note_overview_contract(client):
    """长文、共建作品、年谱、小说统一提供全文评论总览入口并复用同一弹层。"""
    app = client.get("/app/app.js").text
    assert 'class="note-all-btn" data-note-all' in app
    assert "scope: 'profile', targetId: author, all: true" in app
    assert "scope: 'material', targetId: MATERIAL_KEY.chronicle, all: true" in app
    assert "scope: 'material', targetId: MATERIAL_KEY.novel, all: true" in app
    assert '/profiles/${encodeURIComponent(targetId)}/notes/all' in app
    assert '/materials/${encodeURIComponent(targetId)}/notes/all' in app
    assert '/works/${encodeURIComponent(targetId)}/notes/all' in app
    assert 'novelFillAll = () => fillTo(TOTAL)' in app


def test_profile_and_material_note_groups(client, db_file):
    """长文与年谱/小说的 /notes/all 按正文顺序分组，含评论与回复。"""
    from server import profile_notes as pn
    from server.profile_works import profile_id_for

    login(client, "阿岚")
    _, h2 = login(client, "老廖")

    # 长文：取正文前段与后段两个真实段落，验证按正文顺序而非创建顺序
    author = "苏轼"
    blocks = pn.block_map(profile_id_for(author))
    early = next(k for k in blocks if k.startswith("intro:") or k.startswith("s0:"))
    late = next((k for k in blocks if k.startswith("s1:")), None)
    if not late:
        late = list(blocks)[-1]
    assert early != late
    p_ep = f"/api/v1/profiles/{author}/notes/all"
    q_late = blocks[late][:4]
    r1 = client.post(
        f"/api/v1/profiles/{author}/notes",
        json={"block_key": late, "start": 0, "end": len(q_late), "quote": q_late, "content": "后段评论"},
        headers=h2,
    )
    assert r1.status_code == 201, r1.text
    q_early = blocks[early][:4]
    r2 = client.post(
        f"/api/v1/profiles/{author}/notes",
        json={"block_key": early, "start": 0, "end": len(q_early), "quote": q_early, "content": "前段评论"},
        headers=h2,
    )
    assert r2.status_code == 201, r2.text
    client.post(
        f"/api/v1/profiles/{author}/notes/{r2.json()['id']}/replies",
        json={"content": "前段回复"}, headers=h2,
    )
    anon = client.get(p_ep).json()
    assert anon["total"] == 3
    assert anon["groups"][0]["block_key"] == early
    assert anon["groups"][0]["count"] == 2
    assert not any(it["mine"] for g in anon["groups"] for it in g["items"])
    mine = client.get(p_ep, headers=h2).json()
    assert sum(1 for g in mine["groups"] for it in g["items"] if it["mine"]) == 3

    # 年谱素材：按 b0 顺序，登录视角标记 mine
    key = "chronicle:sushi"
    m_ep = f"/api/v1/materials/{key}/notes/all"
    first_block = client.get(f"/api/v1/materials/{key}").json()["blocks"][0]
    quote = first_block["text"][:4]
    n = client.post(
        f"/api/v1/materials/{key}/notes",
        json={"block_key": first_block["block_key"], "start": 0, "end": len(quote),
              "quote": quote, "content": "年谱评论"},
        headers=h2,
    )
    assert n.status_code == 201, n.text
    mdata = client.get(m_ep, headers=h2).json()
    assert mdata["total"] == 1
    assert mdata["groups"][0]["block_key"] == first_block["block_key"]
    assert mdata["groups"][0]["items"][0]["mine"] is True
