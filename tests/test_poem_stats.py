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
