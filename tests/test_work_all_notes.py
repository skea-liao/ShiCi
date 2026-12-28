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

    # 全文评论入口与聚合接口：直接复用统一评论弹层内核，支持回复/编辑/删除
    assert 'data-work-all-cmts' in app and '本文全部评论' in app
    assert '/notes/all`' in app and 'scope: \'work\', targetId: workId, all: true' in app
    assert 'async function openAnnotationSheet({' in app and 'const findItem = (id)' in app
    assert 'bindCommentMenu(body,' in app and 'commentMenuBtn(\'reply\'' in app
    assert 'commentMenuBtn(\'edit\'' in app and 'commentMenuBtn(\'delete\'' in app
    assert '[data-pn-edit-save],[data-pn-edit-cancel]' in app
    assert '.work-all-cmts{' in styles and '.wan-quote{' in styles

    # 划线句占满整行，定位入口内联在句末（不预留大片空白列）
    assert 'class="wan-jump"' in app and '.wan-quote-txt{display:block;width:100%}' in styles
    assert '.wan-jump-hint' not in app and '.wan-jump-hint' not in styles

    # 点击划线句或「定位正文」跳回正文对应划线位置并高亮
    assert 'function focusWorkAnchor(anchorKey, blockKey)' in app
    assert '.pf-annot[data-ann-key="' in app
    assert "target.scrollIntoView({ behavior: 'smooth', block: 'center' })" in app
    assert '.pf-annot-focus{' in styles
