"""作者页 / 搜作者名：评论聚合与页面统一。"""

from __future__ import annotations

import sqlite3

from tests.helpers import create_tree, login, post_node


def _add_poem(db_file, pid, verse_id, author, title, line):
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,author_simple,title_simple,fame) "
        "VALUES (?,?,?,?,?,?,?,?,0)",
        (pid, "宋", "ci", author, title, f'["{line}"]', "苏轼" if author in ("苏轼", "蘇軾") else author, title),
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


def test_author_comments_aggregates_public_comments(client, db_file):
    """按作者汇总公共树上全部可见评论：含别名写法、排除私密树与隐藏节点。"""
    _add_poem(db_file, "p_su_1", "v_su_1", "苏轼", "水调歌头", "明月几时有，把酒问青天。")
    _add_poem(db_file, "p_su_2", "v_su_2", "蘇軾", "念奴娇", "大江东去，浪淘尽、千古风流人物。")
    _add_poem(db_file, "p_su_3", "v_su_3", "苏轼", "定风波", "莫听穿林打叶声。")

    owner, oh = login(client, "树主甲")
    reader, rh = login(client, "读者乙")

    t1 = create_tree(client, oh, verse="v_su_1")
    t2 = create_tree(client, oh, verse="v_su_2")
    post_node(client, rh, t1["id"], type="note", content="明月长照，问天的人先问自己。")
    post_node(client, oh, t1["id"], type="note", content="把酒对月，也是一场与自己的和解。")
    post_node(client, rh, t2["id"], type="note", content="大江流去，英雄也随浪花淘尽。")
    # 隐藏节点不计入
    hidden = post_node(client, rh, t1["id"], type="note", content="这条被隐藏了。")
    assert hidden.status_code == 201, hidden.text
    conn = sqlite3.connect(db_file)
    conn.execute("UPDATE node SET status = 'hidden' WHERE id = ?", (hidden.json()["node"]["id"],))
    conn.commit()
    conn.close()
    # 私密树的评论不计入
    private = create_tree(client, oh, visibility="private", verse="v_su_3")
    post_node(client, oh, private["id"], type="note", content="私密树下的一条私房话。")

    resp = client.get("/api/v1/authors/苏轼/comments?offset=0&limit=20")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["author"] == "苏轼"
    assert body["total"] == 3
    contents = [it["content"] for it in body["items"]]
    assert "明月长照，问天的人先问自己。" in contents
    assert "把酒对月，也是一场与自己的和解。" in contents
    assert "大江流去，英雄也随浪花淘尽。" in contents
    assert "这条被隐藏了。" not in contents and "私密树下的一条私房话。" not in contents
    # 每条带评论者、所属根诗与树，可直接点进树定位
    first = body["items"][0]
    assert first["author"] in {"树主甲", "读者乙"}
    assert first["tree_id"] and first["node_id"]
    assert first["root"]["title"] in {"水调歌头", "念奴娇"}
    assert first["root"]["author"] in {"苏轼", "蘇軾"}
    # 分页
    page2 = client.get("/api/v1/authors/苏轼/comments?offset=2&limit=1").json()
    assert page2["total"] == 3 and len(page2["items"]) == 1
    # 别名也能汇总到同一人；无评论作者返回空
    alias = client.get("/api/v1/authors/苏东坡/comments").json()
    assert alias["author"] == "苏轼" and alias["total"] == 3
    empty = client.get("/api/v1/authors/李白/comments").json()
    assert empty["total"] == 0 and empty["items"] == []


def test_search_returns_exact_author_marker(client, db_file):
    """直接搜作者名时检索接口给出规范作者名，非作者词为 null。"""
    _add_poem(db_file, "p_su_1", "v_su_1", "苏轼", "水调歌头", "明月几时有，把酒问青天。")
    su = client.get("/api/v1/verses/search", params={"q": "苏轼", "limit": 5}).json()
    assert su["author"] == "苏轼" and su["items"]
    trad = client.get("/api/v1/verses/search", params={"q": "蘇軾", "limit": 5}).json()
    assert trad["author"] == "苏轼"
    by_line = client.get("/api/v1/verses/search", params={"q": "明月几时有", "limit": 5}).json()
    assert by_line["author"] is None and by_line["items"]


def test_web_author_search_unified_with_comments(client):
    """前端：搜作者名切同一作者页；检索卡与作者卡一致；作者页直接展示评论文字。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 1. 检索卡与作者页诗作卡一致（完整句 + 后续句预览），无独立写作入口
    card = app[app.index("function libraryCard("):app.index("/* ---------- 我的 ---------- */")]
    assert "nextLinesPreview(item, 2)" in card
    assert "write:" not in card and "用这句写" not in card
    assert "index," not in card
    preview = app[app.index("function nextLinesPreview("):app.index("// 意象版图 chip")]
    assert "item.poem.paragraphs" in preview
    assert "lines.slice(hit + 1)" in preview

    # 2. 搜到精确作者时走作者页（与人物志「诗作」同一套页面）
    search = app[app.index("async function doSearch"):app.index("librarySearch = doSearch")]
    assert "if (isNew && data.author)" in search
    assert "mode = 'author';" in search
    assert "renderAuthorIndex(data.author, myEpoch)" in search

    # 3. 作者页评论区：拉取聚合接口、直接显示评论文字、注明评论者与诗篇、可展开全部
    page = app[app.index("function authorCommentCard("):app.index("async function renderDynastyIndex(")]
    assert "/comments?offset=0&limit=3" in page
    assert "关于${disp(author)}诗词的评论" in page
    assert "renderLinkedText(item.content, item.verse_links)" in page
    assert "Array.isArray(item.poems)" in page
    assert "#/tree/${encodeURIComponent(item.tree_id)}?focus=${encodeURIComponent(item.node_id)}" in page
    assert "data-author-cmt-more" in page and "展开全部 ${cmtTotal} 条评论" in page
    assert "还没有人评过${disp(author)}的诗" in page

    # 4. 样式：评论卡直接铺开全文，空态给写评论入口
    assert ".author-cmts{" in styles and ".acmt .hl-text{" in styles
    assert "-webkit-line-clamp:unset" in styles
    assert ".acmt-empty{" in styles and ".acmt-go{" in styles


def test_comments_attributed_by_mentioned_or_quoted_authors(client, db_file):
    """评论按内容归属作者：提到/引用曹操即归曹操，不再按挂靠树一概算苏轼。"""
    _add_poem(db_file, "p_xi_lin", "v_xi_lin", "苏轼", "题西林壁", "不识庐山真面目，只缘身在此山中。")
    _add_poem(db_file, "p_cao_1", "v_cao_1", "曹操", "观沧海", "东临碣石，以观沧海。")
    _add_poem(db_file, "p_cao_2", "v_cao_2", "曹操", "短歌行", "对酒当歌，人生几何？")
    _add_poem(db_file, "p_lu_1", "v_lu_1", "卢青山", "漠漠", "登高以望远，一望无穷极。")

    owner, oh = login(client, "树主")
    reader, rh = login(client, "评诗客")
    tree = create_tree(client, oh, verse="v_xi_lin")

    # 1) 挂在《题西林壁》下，但通篇谈曹操并引用曹操诗句 → 归曹操
    c1 = "我欣赏曹操的几首诗词。东临碣石，以观沧海。对酒当歌，人生几何？"
    s1, e1 = c1.index("东临碣石"), c1.index("以观沧海。") + len("以观沧海。")
    s2, e2 = c1.index("对酒当歌"), c1.index("人生几何？") + len("人生几何？")
    r = post_node(
        client, rh, tree["id"], type="note", content=c1,
        verse_links=[
            {"verse_id": "v_cao_1", "author": "曹操", "title": "观沧海", "content": "东临碣石，以观沧海。", "start": s1, "end": e1},
            {"verse_id": "v_cao_2", "author": "曹操", "title": "短歌行", "content": "对酒当歌，人生几何？", "start": s2, "end": e2},
        ],
    )
    assert r.status_code == 201, r.text
    # 2) 只靠锚点落在曹操诗句上的评论（未提作者名/未带关联）→ 也归曹操
    r = post_node(client, rh, tree["id"], type="note", content="读来豪气顿生。", anchor_verse_id="v_cao_1")
    assert r.status_code == 201, r.text
    # 3) 没有任何其他作者信号 → 仍归挂靠的苏轼
    post_node(client, rh, tree["id"], type="note", content="真是令人深思的一句诗。")
    # 4) 只提到作者名、不引诗句 → 归被提到的杜甫
    post_node(client, rh, tree["id"], type="note", content="这让我想起杜甫，忧国忧民的一生。")
    # 5) 只有四字巧合弱关联（不构成引用）→ 不归卢青山，仍归苏轼
    c5 = "无人对饮，独自看山。"
    post_node(
        client, rh, tree["id"], type="note", content=c5,
        verse_links=[{"verse_id": "v_lu_1", "author": "卢青山", "title": "漠漠",
                      "content": "无人对饮", "start": 0, "end": 4}],
    )

    cao = client.get("/api/v1/authors/曹操/comments?limit=20").json()
    assert cao["total"] == 2, cao
    assert {it["content"] for it in cao["items"]} == {c1, "读来豪气顿生。"}
    first = next(it for it in cao["items"] if it["content"] == c1)
    assert first["poems"] == ["观沧海", "短歌行"]
    assert first["root"]["title"] == "题西林壁"  # 仍可回溯挂在哪棵树下

    su = client.get("/api/v1/authors/苏轼/comments?limit=20").json()
    assert su["total"] == 2, su
    contents = {it["content"] for it in su["items"]}
    assert "真是令人深思的一句诗。" in contents and "无人对饮，独自看山。" in contents
    assert c1 not in contents and "读来豪气顿生。" not in contents
    assert "这让我想起杜甫，忧国忧民的一生。" not in contents

    du = client.get("/api/v1/authors/杜甫/comments").json()
    assert du["total"] == 1 and du["items"][0]["content"].startswith("这让我想起杜甫")
    assert du["items"][0]["poems"] == []  # 没引杜甫诗；前端元信息回落到挂靠树名

    lu = client.get("/api/v1/authors/卢青山/comments").json()
    assert lu["total"] == 0


def test_author_comments_dedupe_duplicate_copies(client, db_file):
    """同一段评论被复制到多棵树（如两棵树各存一份），作者页只显示一条。"""
    _add_poem(db_file, "p_libai_1", "v_libai_1", "李白", "月下独酌", "花间一壶酒，独酌无相亲。")
    _add_poem(db_file, "p_liu_1", "v_liu_1", "刘辰翁", "桂枝香", "俯仰人生，转瞬即逝。")

    owner, oh = login(client, "鲁镇老廖")
    t1 = create_tree(client, oh, verse="v_liu_1")
    t2 = create_tree(client, oh, verse="v_libai_1")
    body1 = "想起李白，桃花坞里桃花庵，与君歌一曲，请君为我倾耳听。"
    body2 = "想起李白，桃花塢裡桃花庵，與君歌一曲，請君為我傾耳聽。"  # 繁体副本
    post_node(client, oh, t1["id"], type="note", content=body1)
    post_node(client, oh, t2["id"], type="note", content=body1)
    post_node(client, oh, t2["id"], type="note", content=body2)
    post_node(client, oh, t2["id"], type="note", content="另一条不同的评论，也谈李白。")

    resp = client.get("/api/v1/authors/李白/comments?limit=20").json()
    assert resp["total"] == 2, resp
    contents = [it["content"] for it in resp["items"]]
    assert "另一条不同的评论，也谈李白。" in contents
    # 三个同内容的副本（简繁/标点不同）只保留一条
    assert sum(1 for c in contents if "桃花" in c) == 1
