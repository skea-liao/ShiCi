"""诗作卡片两个状态：评论数（comment_count）与我是否评过/提到过（my_comment）。"""

from __future__ import annotations

import sqlite3


def _add_poem(db_file, pid, verse_id, author, title, line):
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
        "VALUES (?,?,?,?,?,?,?,?,0)",
        (pid, "宋", "ci", author, title, f'["{line}"]', author, title),
    )
    norm = "".join(line.split("，。！？；、"))
    conn.execute(
        """INSERT INTO verse (id, poem_id, dynasty, kind, author, title,
                              line_no, content, normalized, char_len,
                              content_simple, normalized_simple, fame)
           VALUES (?, ?, '宋', 'ci', ?, ?, 0, ?, ?, ?, ?, ?, 0)""",
        (verse_id, pid, author, title, line, norm, len(line), line, norm),
    )
    conn.commit()
    conn.close()


def _item(items, poem_id):
    return next(it for it in items if it.get("poem_id") == poem_id)


def test_poem_stats_comment_count_and_mine(client, db_file):
    _add_poem(db_file, "p_xi", "v_xi", "苏轼", "题西林壁", "不识庐山真面目，只缘身在此山中。")
    _add_poem(db_file, "p_cao", "v_cao", "曹操", "短歌行", "对酒当歌，人生几何？")
    _add_poem(db_file, "p_li", "v_li", "李白", "将进酒", "君不见黄河之水天上来。")

    from tests.helpers import create_tree, login, post_node

    a, ah = login(client, "听风客")
    b, bh = login(client, "拾句人")

    # 甲在《题西林壁》树下评论，正文引用《短歌行》一句 → 两首诗都算 1 条
    tree = create_tree(client, ah, verse="v_xi")
    content = "这让我想起曹操，对酒当歌，人生几何？"
    s, e = content.index("对酒当歌"), content.index("人生几何？") + len("人生几何？")
    r = post_node(
        client, ah, tree["id"], type="note", content=content,
        verse_links=[{"verse_id": "v_cao", "poem_id": "p_cao", "author": "曹操",
                      "title": "短歌行", "content": "对酒当歌，人生几何？", "start": s, "end": e}],
    )
    assert r.status_code == 201, r.text
    # 乙在私密树下评论《将进酒》：不计入公开评论数，但乙自己可见「已遇」
    private = create_tree(client, bh, visibility="private", verse="v_li")
    post_node(client, bh, private["id"], type="note", content="私下的感想。")

    # 匿名：只有公开评论数，无个人状态
    anon = client.get("/api/v1/authors/苏轼").json()
    xi = _item(anon["items"], "p_xi")
    assert xi["comment_count"] == 1 and xi["my_comment"] is False
    anon_cao = _item(client.get("/api/v1/authors/曹操").json()["items"], "p_cao")
    assert anon_cao["comment_count"] == 1 and anon_cao["my_comment"] is False
    anon_li = _item(client.get("/api/v1/authors/李白").json()["items"], "p_li")
    assert anon_li["comment_count"] == 0 and anon_li["my_comment"] is False

    # 甲登录：评过的两首「已遇」，没评过的《将进酒》不亮
    s1 = _item(client.get("/api/v1/authors/苏轼", headers=ah).json()["items"], "p_xi")
    assert s1["comment_count"] == 1 and s1["my_comment"] is True
    c1 = _item(client.get("/api/v1/authors/曹操", headers=ah).json()["items"], "p_cao")
    assert c1["comment_count"] == 1 and c1["my_comment"] is True
    l1 = _item(client.get("/api/v1/authors/李白", headers=ah).json()["items"], "p_li")
    assert l1["comment_count"] == 0 and l1["my_comment"] is False

    # 乙登录：私密评论只让自己知道「已遇」，公开评论数仍为 0
    l2 = _item(client.get("/api/v1/authors/李白", headers=bh).json()["items"], "p_li")
    assert l2["comment_count"] == 0 and l2["my_comment"] is True
    s2 = _item(client.get("/api/v1/authors/苏轼", headers=bh).json()["items"], "p_xi")
    assert s2["comment_count"] == 1 and s2["my_comment"] is False

    # 搜索接口同样带两个状态
    found = client.get("/api/v1/verses/search", params={"q": "庐山"}, headers=ah).json()
    hit = _item(found["items"], "p_xi")
    assert hit["comment_count"] == 1 and hit["my_comment"] is True


def test_web_poem_card_renders_two_states(client):
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    card = app[app.index("function poemCard("):app.index("// 兼容薄包装")]
    assert "comment_count" in card and "my_comment" in card
    assert 'class="pc-seen"' in card and "已遇" in card
    assert 'class="pc-cc"' in card and "条评论" in card
    assert "cc > 0" in card  # 零评论不显示数字
    assert ".pc-stats{" in styles and ".pc-seen{" in styles and ".pc-cc{" in styles


def test_poem_comments_endpoint_matches_card_count(client, db_file):
    """全诗弹层评论：与卡片「N 条评论」同口径，点评论数能列出对应评论。"""
    _add_poem(db_file, "p_xi", "v_xi", "苏轼", "题西林壁", "不识庐山真面目，只缘身在此山中。")
    _add_poem(db_file, "p_cao", "v_cao", "曹操", "短歌行", "对酒当歌，人生几何？")
    _add_poem(db_file, "p_li", "v_li", "李白", "将进酒", "君不见黄河之水天上来。")

    from tests.helpers import create_tree, login, post_node

    a, ah = login(client, "听风客")
    b, bh = login(client, "拾句人")
    t1 = create_tree(client, ah, verse="v_xi")
    t2 = create_tree(client, ah, verse="v_cao")

    body_a = "这让我想起曹操，对酒当歌，人生几何？"
    s, e = body_a.index("对酒当歌"), body_a.index("人生几何？") + len("人生几何？")
    r = post_node(
        client, ah, t1["id"], type="note", content=body_a,
        verse_links=[{"verse_id": "v_cao", "poem_id": "p_cao", "author": "曹操",
                      "title": "短歌行", "content": "对酒当歌，人生几何？", "start": s, "end": e}],
    )
    assert r.status_code == 201, r.text
    # 同一评论者把同一段话复制到《短歌行》树（同样涉及曹操）→ 曹操评论里只保留一条
    post_node(client, ah, t2["id"], type="note", content=body_a)
    # 锚点落在曹操诗句上的评论 → 同时涉及《题西林壁》与《短歌行》
    post_node(client, bh, t1["id"], type="note", content="读来豪气顿生。", anchor_verse_id="v_cao")
    # 私密树下对《将进酒》的评论：不进公开评论
    private = create_tree(client, bh, visibility="private", verse="v_li")
    post_node(client, bh, private["id"], type="note", content="私下的感想。")

    xi = client.get("/api/v1/poems/p_xi/comments?limit=10").json()
    assert xi["total"] == 2, xi
    assert {it["content"] for it in xi["items"]} == {body_a, "读来豪气顿生。"}
    assert all(it["tree_id"] and it["node_id"] and it["author"] for it in xi["items"])
    # 卡片上的评论数与弹层评论条数一致
    card = _item(client.get("/api/v1/authors/苏轼").json()["items"], "p_xi")
    assert card["comment_count"] == xi["total"]

    cao = client.get("/api/v1/poems/p_cao/comments?limit=10").json()
    assert cao["total"] == 2, cao
    assert {it["content"] for it in cao["items"]} == {body_a, "读来豪气顿生。"}

    li = client.get("/api/v1/poems/p_li/comments").json()
    assert li["total"] == 0 and li["items"] == []

    # 分页
    page2 = client.get("/api/v1/poems/p_xi/comments?offset=1&limit=1").json()
    assert page2["total"] == 2 and len(page2["items"]) == 1
    # 不存在的诗 404
    assert client.get("/api/v1/poems/no_such_poem/comments").status_code == 404


def test_web_poem_sheet_comments_and_unified_write(client):
    """前端：评论数可点开评论区；删掉所有卡片写作入口，因诗写作统一先弹全诗。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 1. 卡片：整卡点开全诗，评论数徽章带 data-open-comments 直达评论区，无「用这句写」
    card = app[app.index("function poemCard("):app.index("// 兼容薄包装")]
    assert 'class="node encounter" data-verse-id=' in card
    assert 'data-open-comments="1"' in card
    assert 'class="pc-cc"' in card and "comment_count" in card
    assert "vc-write" not in card and "用这句写" not in card
    assert "vc-write" not in app and "用这句写" not in app
    assert "data-start-verse" not in app

    # 2. 全诗弹层：拉取并显示这首诗的评论，可展开全部，写评论在完整诗文之下
    sheet = app[app.index("async function openPoemSheet("):app.index("function confirmSheet(")]
    assert "/poems/${encodeURIComponent(verse.poem_id)}/comments?offset=0&limit=2" in sheet
    assert "关于这首诗的评论" in sheet
    assert "poemCommentCard" in sheet
    assert "data-ps-cmt-more" in sheet and "展开全部 ${cmtTotal} 条评论" in sheet
    assert "showComments" in sheet and "scrollIntoView" in sheet
    assert "data-poem-start>写评论" in sheet
    assert 'class="hl acmt ps-cmt"' in app
    assert ".ps-cmts{" in styles and ".ps-cmts-head{" in styles and ".ps-cmt{" in styles

    # 3. 因诗写作统一走全诗弹层：全站只有全诗弹层里这一处 mode:'verse'
    assert app.count("openWriteSheet({ mode: 'verse'") == 1
    # 诗单与共读入口去掉直接写作，改为先弹全诗
    col = app[app.index("function openCollectionSheet("):app.index("function libraryCard(")]
    assert "openWriteSheet" not in col
    assert "openPoemSheet({ verseId: it.verse_id || ''" in col
    rd = app[app.index("async function openReadingsSheet("):app.index("function openSubscriptionSheet(")]
    assert "openWriteSheet" not in rd
    assert "openPoemSheet({" in rd
