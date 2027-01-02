"""星标收藏：作者 / 诗句 / 评论三类，接口幂等、用户隔离、收藏页契约。"""

from __future__ import annotations

from tests import helpers as th


def test_star_add_list_remove(client):
    user, hdr = th.login(client, "星标用户")
    tree = th.create_tree(client, hdr, verse="v_test_1")
    r = th.post_node(client, hdr, tree["id"], type="note", content="大江东去，浪淘尽")
    assert r.status_code == 201, r.text
    nid = r.json()["node"]["id"]

    assert client.post("/api/v1/stars", json={"kind": "verse", "target_id": "v_test_1"}, headers=hdr).status_code == 200
    # 幂等：重复加星标不会产生重复项
    assert client.post("/api/v1/stars", json={"kind": "verse", "target_id": "v_test_1"}, headers=hdr).status_code == 200
    assert client.post("/api/v1/stars", json={"kind": "author", "target_id": "苏轼"}, headers=hdr).status_code == 200
    assert client.post("/api/v1/stars", json={"kind": "comment", "target_id": nid}, headers=hdr).status_code == 200

    ids = client.get("/api/v1/stars/ids", headers=hdr).json()
    assert ids == {"author": ["苏轼"], "verse": ["v_test_1"], "comment": [nid]}

    items = client.get("/api/v1/stars", headers=hdr).json()["items"]
    by_kind = {it["kind"]: it for it in items}
    assert len(items) == 3
    assert by_kind["author"]["name"] == "苏轼"
    assert by_kind["verse"]["target_id"] == "v_test_1"
    assert by_kind["comment"]["content"] == "大江东去，浪淘尽"
    assert by_kind["comment"]["tree_id"] == tree["id"]
    assert f"focus={nid}" in by_kind["comment"]["href"]

    assert client.delete(f"/api/v1/stars/verse/v_test_1", headers=hdr).json()["starred"] is False
    assert client.get("/api/v1/stars/ids", headers=hdr).json()["verse"] == []
    assert len(client.get("/api/v1/stars", headers=hdr).json()["items"]) == 2


def test_star_validation_and_isolation(client):
    _, h1 = th.login(client, "甲")
    _, h2 = th.login(client, "乙")
    assert client.get("/api/v1/stars").status_code == 401
    assert client.post("/api/v1/stars", json={"kind": "tree", "target_id": "x"}, headers=h1).status_code == 400
    assert client.post("/api/v1/stars", json={"kind": "verse", "target_id": ""}, headers=h1).status_code == 400
    assert client.post("/api/v1/stars", json={"kind": "author", "target_id": "李白"}, headers=h1).status_code == 200
    assert client.get("/api/v1/stars/ids", headers=h2).json()["author"] == []
    assert client.delete("/api/v1/stars/author/李白", headers=h2).status_code == 200
    assert client.get("/api/v1/stars/ids", headers=h1).json()["author"] == ["李白"]


def test_star_ui_contract(client):
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "function starMark(kind, id, label = '')" in app
    assert "const starState = { author: new Set(), verse: new Set(), comment: new Set() };" in app
    assert "api('/stars/ids')" in app and "api('/stars')" in app
    assert "event.target.closest('[data-star]')" in app
    # 三类入口：评论卡、全诗弹层（诗句 + 作者）、作者索引页
    assert "starId: mainNode.id," in app and "starId: node.id," in app
    assert "starMark('verse', verse.verse_id)" in app
    assert "starMark('author', verse.author)" in app
    assert "indexHead(author, sub, starMark('author', author))" in app
    # 我的页一屏：「收藏」区块在「我参与的」下面，作者/诗句/评论三点击在收藏里面，无二级页与双 tab
    me = app[app.index("async function renderMe(myEpoch)"):app.index("function starItemHtml(item)")]
    assert "meTab" not in app and "data-me-tab" not in app and ".me-tabs{" not in styles
    assert "renderMeStars" not in app and "'/me/stars'" not in app
    assert 'href="#/discover/mine"' in me and 'id="me-star-box"' in me and 'id="star-switch"' in me and 'id="star-list"' in me
    assert me.index('href="#/discover/mine"') < me.index('id="me-star-box"') < me.index('id="me-msg-row"')
    assert me.index('id="me-star-box"') < me.index('id="star-switch"') < me.index('id="star-list"')
    assert '<span class="me-star-title">收藏</span>' in me
    for k in ("author", "verse", "comment"):
        assert f'data-star-tab="{k}"' in me
    assert "function renderStarList()" in app and "function starItemHtml(item)" in app
    assert "starKind = btn.dataset.starTab" in app
    assert ".me-page .me-star-box{" in styles and ".star-switch{" in styles and ".star-tab.on::after{" in styles and ".star-item{" in styles
    assert ".star-btn.on svg{fill:currentColor}" in styles
