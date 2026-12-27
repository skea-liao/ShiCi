"""人物志里的公开评论也属于对应诗评/作者页评论：同口径计数、来源可点回原处。"""

from __future__ import annotations

from server import profile_notes as notes_mod
from tests.helpers import create_tree, login, post_node

WORK_TEXT = "第一段：静夜思写的是思乡。\n第二段：床前明月光，疑是地上霜。"


def _verse_link(content: str, quote: str = "床前明月光，疑是地上霜。", *,
                verse_id: str = "v_test_1", poem_id: str = "p_test_jingyesi",
                verse_content: str | None = None) -> dict:
    start = content.index(quote)
    return {
        "start": start,
        "end": start + len(quote),
        "text": quote,
        "verse_id": verse_id,
        "poem_id": poem_id,
        "dynasty": "唐",
        "author": "李白",
        "title": "静夜思",
        "content": verse_content or quote,
    }


def _create_work(client, headers, *, visibility="public", title="月夜读静夜思"):
    resp = client.post(
        "/api/v1/profiles/苏轼/works",
        json={
            "kind": "article", "title": title, "summary": "读静夜思",
            "content": WORK_TEXT, "visibility": visibility,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _post_work_note(client, headers, work_id: str, content: str, links: list[dict]):
    quote = "静夜思写的是思乡"
    start = WORK_TEXT.index(quote)
    resp = client.post(
        f"/api/v1/works/{work_id}/notes",
        json={
            "block_key": "p0", "start": start, "end": start + len(quote),
            "quote": quote, "content": content, "verse_links": links,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _profile_anchor() -> tuple[str, int, int]:
    quote = "表中带了几句牢骚"
    for key, text in notes_mod.block_map("sushi").items():
        idx = text.find(quote)
        if idx >= 0:
            return key, idx, idx + len(quote)
    raise AssertionError("长文里找不到测试锚点")


def _material_anchor(client, key: str) -> tuple[str, int, int]:
    catalog = client.get(f"/api/v1/materials/{key}").json()
    needle = "六十六年，七卷"
    for block in catalog["blocks"]:
        idx = block["text"].find(needle)
        if idx >= 0:
            return block["block_key"], idx, idx + len(needle)
    raise AssertionError("素材里找不到测试锚点")


def test_profile_comments_merge_into_poem_and_author_comments_v01017(client, db_file):
    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")

    # 1) 公共树评论（原有口径）
    tree = create_tree(client, h1, verse="v_test_1")
    post_node(client, h1, tree["id"], type="note", content="公共树上的评论。")

    # 2) 公开共建作品评论 + 回复（回复也按独立评论计入）
    pub_work = _create_work(client, h2)
    wid = pub_work["id"]
    body = "这让我想起床前明月光，疑是地上霜。月是故乡明。"
    n_work = _post_work_note(client, h2, wid, body, [_verse_link(body)])
    reply_body = "我也觉得，举头望明月，低头思故乡。很动人。"
    reply = client.post(
        f"/api/v1/works/{wid}/notes/{n_work['id']}/replies",
        json={
            "content": reply_body,
            "verse_links": [_verse_link(
                reply_body, "举头望明月，低头思故乡。", verse_id="v_test_2"
            )],
        },
        headers=h1,
    )
    assert reply.status_code == 201, reply.text
    reply_note = reply.json()

    # 3) 私密作品评论：不进公开诗评与公开计数；只让作者本人「已遇」
    priv_work = _create_work(client, h2, visibility="private", title="静夜思私房笔记")
    priv_body = "私密作品里的想法，床前明月光，疑是地上霜。"
    _post_work_note(client, h2, priv_work["id"], priv_body, [_verse_link(priv_body)])

    # 4) 回收站作品评论：恢复前不进公开诗评
    bin_work = _create_work(client, h2, title="静夜思待删稿")
    bin_body = "回收站作品里的想法，床前明月光，疑是地上霜。"
    _post_work_note(client, h2, bin_work["id"], bin_body, [_verse_link(bin_body)])
    assert client.delete(f"/api/v1/works/{bin_work['id']}", headers=h2).status_code == 204

    # 5) 人物志长文评论
    key, start, end = _profile_anchor()
    long_body = "读到这几句，想起床前明月光，疑是地上霜。"
    resp = client.post(
        "/api/v1/profiles/苏轼/notes",
        json={
            "block_key": key, "start": start, "end": end,
            "quote": "表中带了几句牢骚", "content": long_body,
            "verse_links": [_verse_link(long_body)],
        },
        headers=h1,
    )
    assert resp.status_code == 201, resp.text

    # 6) 年谱素材评论
    mat_key, mstart, mend = _material_anchor(client, "chronicle:sushi")
    mat_body = "年谱里也读到床前明月光，疑是地上霜。"
    resp = client.post(
        "/api/v1/materials/chronicle:sushi/notes",
        json={
            "block_key": mat_key, "start": mstart, "end": mend,
            "quote": "六十六年，七卷", "content": mat_body,
            "verse_links": [_verse_link(mat_body)],
        },
        headers=h2,
    )
    assert resp.status_code == 201, resp.text

    # 全诗弹层评论：5 条 = 树 1 + 作品主评 1 + 回复 1 + 长文 1 + 年谱 1
    poem = client.get("/api/v1/poems/p_test_jingyesi/comments?limit=20").json()
    assert poem["total"] == 5, poem
    contents = {it["content"] for it in poem["items"]}
    assert contents == {
        "公共树上的评论。", body, reply_body, long_body, mat_body,
    }
    assert priv_body not in contents and bin_body not in contents

    # 每条带来源；作品评论可回原作品、带锚点与评论 id，并保留诗句链接
    work_item = next(it for it in poem["items"] if it["content"] == body)
    assert work_item["source"] == "profile" and work_item["source_kind"] == "work"
    assert work_item["note_id"] == n_work["id"]
    assert work_item["work_id"] == wid
    assert work_item["anchor_key"] == n_work["anchor_key"]
    assert work_item["profile_author"] == "苏轼"
    assert work_item["source_title"] == "月夜读静夜思"
    assert work_item["verse_links"] and work_item["clues"]
    reply_item = next(it for it in poem["items"] if it["content"] == reply_body)
    assert reply_item["note_id"] == reply_note["id"] and reply_item["parent_id"] == n_work["id"]
    long_item = next(it for it in poem["items"] if it["content"] == long_body)
    assert long_item["source_kind"] == "profile" and long_item["profile_author"] == "苏轼"
    assert long_item["anchor_key"]
    mat_item = next(it for it in poem["items"] if it["content"] == mat_body)
    assert mat_item["source_kind"] == "material"
    assert mat_item["material_key"] == "chronicle:sushi"
    assert mat_item["source_title"] == "苏轼一生年谱长卷"
    tree_item = next(it for it in poem["items"] if it["content"] == "公共树上的评论。")
    assert tree_item["source"] == "tree" and tree_item["tree_id"] == tree["id"]

    # 分页 total 仍为 5
    page = client.get("/api/v1/poems/p_test_jingyesi/comments?offset=1&limit=2").json()
    assert page["total"] == 5 and len(page["items"]) == 2

    # 诗卡评论数与全诗弹层 total 同口径；私密评论只影响本人「已遇」
    anon_card = next(
        it for it in client.get("/api/v1/authors/李白").json()["items"]
        if it["poem_id"] == "p_test_jingyesi"
    )
    assert anon_card["comment_count"] == 5 and anon_card["my_comment"] is False
    b_card = next(
        it for it in client.get("/api/v1/authors/李白", headers=h2).json()["items"]
        if it["poem_id"] == "p_test_jingyesi"
    )
    assert b_card["comment_count"] == 5 and b_card["my_comment"] is True
    # 只有私密作品评论的用户：公开数 0，但本人「已遇」仍亮
    u3, h3 = login(client, "独行客")
    solo = _create_work(client, h3, visibility="private", title="独自读诗")
    solo_body = "只在私密作品里写，床前明月光，疑是地上霜。"
    _post_work_note(client, h3, solo["id"], solo_body, [_verse_link(solo_body)])
    solo_card = next(
        it for it in client.get("/api/v1/authors/李白", headers=h3).json()["items"]
        if it["poem_id"] == "p_test_jingyesi"
    )
    assert solo_card["comment_count"] == 5 and solo_card["my_comment"] is True
    anon_after = next(
        it for it in client.get("/api/v1/authors/李白").json()["items"]
        if it["poem_id"] == "p_test_jingyesi"
    )
    assert anon_after["comment_count"] == 5

    # 作者页评论：同一批人物志公开评论按内容归属李白；私密与回收站不出现
    author = client.get("/api/v1/authors/李白/comments?limit=20").json()
    assert author["total"] == 5, author
    a_contents = {it["content"] for it in author["items"]}
    assert a_contents == contents
    aw = next(it for it in author["items"] if it["content"] == body)
    assert aw["source"] == "profile" and aw["source_kind"] == "work"
    assert aw["note_id"] == n_work["id"] and aw["anchor_key"] == n_work["anchor_key"]
    assert aw["profile_author"] == "苏轼" and aw["source_title"] == "月夜读静夜思"
    assert "静夜思" in aw["poems"]
    assert author["items"] and all(it["source"] in {"tree", "profile"} for it in author["items"])
    # 内容明确只谈李白诗句 → 不计入苏轼作者页评论
    assert client.get("/api/v1/authors/苏轼/comments").json()["total"] == 0

    # 共读池同样纳入公开人物志评论，并排除私密作品与回收站作品
    readings = client.get("/api/v1/readings", params={"poem_id": "p_test_jingyesi"}).json()
    r_contents = {it["content"] for it in readings["items"]}
    assert readings["total"] == 5 and r_contents == contents
    assert priv_body not in r_contents and bin_body not in r_contents


def test_poem_comments_dedupe_across_tree_and_profile_note(client, db_file):
    """同一作者在树评论与人物志评论留下相同正文，诗评只保留一条。"""
    u1, h1 = login(client, "阿岚")
    tree = create_tree(client, h1, verse="v_test_1")
    content = "同一段评论，床前明月光，疑是地上霜。"
    post_node(client, h1, tree["id"], type="note", content=content)
    work = _create_work(client, h1, title="重复评论检查")
    _post_work_note(client, h1, work["id"], content, [_verse_link(content)])

    poem = client.get("/api/v1/poems/p_test_jingyesi/comments?limit=20").json()
    assert poem["total"] == 1
    assert poem["items"][0]["content"] == content
    card = next(
        it for it in client.get("/api/v1/authors/李白").json()["items"]
        if it["poem_id"] == "p_test_jingyesi"
    )
    assert card["comment_count"] == 1
    author = client.get("/api/v1/authors/李白/comments?limit=20").json()
    assert author["total"] == 1


def test_web_profile_comments_link_to_source_v01017(client):
    """前端：诗评/作者页展示人物志来源；点卡片深链回原资料并自动打开评论、定位那条。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "function profileNoteSourceLabel(item)" in app
    assert "function profileNoteHref(item)" in app
    assert "function consumeNoteDeepLink()" in app
    assert "history.replaceState(null, '', `#${path}`)" in app
    assert "focusNoteId" in app and "pendingFocus" in app
    assert 'target.classList.add(\'cmt-focus\')' in app
    assert "data-cmt-source=\"profile\"" in app and "data-note-href=" in app
    # 评论正文的诗句链接点开全诗后直达评论区
    linked = app[app.index("function renderLinkedText("):app.index("function profileNoteSourceLabel(")]
    assert 'data-open-comments="1"' in linked
    # 全诗弹层与作者页卡片：人物志来源走深链，树评论仍进树定位
    sheet = app[app.index("function poemCommentCard("):app.index("async function openPoemSheet(")]
    assert "profileNoteHref(item)" in sheet and "profileNoteSourceLabel(item)" in sheet
    assert "card.dataset.cmtSource === 'profile'" in app
    assert "document.querySelectorAll('.sheet-overlay').forEach((overlay) => {" in app
    author = app[app.index("function authorCommentCard("):app.index("async function renderAuthorIndex(")]
    assert "profileNoteHref(item)" in author and "profileNoteSourceLabel(item)" in author
    assert "/tree/${encodeURIComponent(item.tree_id)}?focus=${encodeURIComponent(item.node_id)}" in author
    # 四类资料页（作品/长文/年谱/小说）均消费深链参数并打开对应评论弹层
    for fn in ("renderWork", "renderProfile", "renderChronicle", "renderNovel"):
        seg = app[app.index(f"async function {fn}("):]
        assert "consumeNoteDeepLink()" in seg[:12000], fn
    assert ".cmt.cmt-focus{" in styles
