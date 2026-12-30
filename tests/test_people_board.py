"""首页「读人物」人物板：多来源人物池、知名度+评论数排序、评论口径与缓存。"""

from __future__ import annotations

import json
import re
import sqlite3

from server import people_board
from server import profile_notes as profile_notes_mod
from server.collections import COLLECTION_DEFS
from tests.helpers import create_tree, login, post_node


def _textbook_picks(name: str) -> int:
    return sum(
        1
        for col in COLLECTION_DEFS
        if col["id"] in people_board.TEXTBOOK_COLLECTION_IDS
        for author, _first in col["picks"]
        if author == name
    )


def _add_poem(
    db_file,
    pid: str,
    author: str,
    title: str,
    line: str,
    *,
    dynasty: str = "宋",
    verse_id: str | None = None,
):
    """插入一首最小可用的诗（poem + verse），返回诗句 id。"""
    verse_id = verse_id or f"v_{pid}"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs,"
        "author_simple,title_simple,fame) VALUES (?,?,?,?,?,?,?,?,0)",
        (
            pid,
            dynasty,
            "shi",
            author,
            title,
            json.dumps([line], ensure_ascii=False),
            author,
            title,
        ),
    )
    norm = re.sub(r"[，。！？、；：\s]", "", line)
    conn.execute(
        """INSERT INTO verse (id, poem_id, dynasty, kind, author, title,
                              line_no, content, normalized, char_len,
                              content_simple, normalized_simple, fame)
           VALUES (?, ?, ?, 'shi', ?, ?, 0, ?, ?, ?, ?, ?, 0)""",
        (verse_id, pid, dynasty, author, title, line, norm, len(norm), line, norm),
    )
    conn.commit()
    conn.close()
    return verse_id


def _sushi_note(client, headers, content: str):
    """在苏轼长文「乌台」一句上追加一条公开划线评论。"""
    blocks = profile_notes_mod.block_map("sushi")
    key, text = next((k, t) for k, t in blocks.items() if "乌台" in t)
    idx = text.index("乌台")
    resp = client.post(
        "/api/v1/profiles/苏轼/notes",
        json={
            "block_key": key,
            "start": idx,
            "end": idx + 2,
            "quote": "乌台",
            "content": content,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_people_board_shape_pool_and_ranking(client, db_file):
    """匿名可用；只收诗库有作者页的池内人物；无评论时按知名度降序。"""
    from scripts.poetry_search import VerseIndex

    _add_poem(db_file, "p_su_1", "苏轼", "水调歌头", "明月几时有，把酒问青天。")
    _add_poem(db_file, "p_du_1", "杜甫", "望岳", "会当凌绝顶，一览众山小。", dynasty="唐")
    _add_poem(db_file, "p_lq_1", "李清照", "如梦令", "昨夜雨疏风骤。")
    _add_poem(db_file, "p_wzh_1", "王之涣", "登鹳雀楼", "白日依山尽，黄河入海流。", dynasty="唐")

    resp = client.get("/api/v1/people/board")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    items = body["items"]
    authors = [it["author"] for it in items]
    assert body["total"] == len(items)

    # 教材 / 选本诗人有诗就进池；池外（不在名篇、教材选本、订阅、提及里）作者不进
    assert "王之涣" in authors
    assert "测试作者1" not in authors
    # 夹具里已有李白《静夜思》，加上新插的四人
    assert set(authors) == {"苏轼", "李白", "杜甫", "李清照", "王之涣"}
    for it in items:
        assert set(it) == {"author", "dynasty", "comment_count", "fame"}
        assert isinstance(it["comment_count"], int) and it["comment_count"] == 0
    su = next(it for it in items if it["author"] == "苏轼")
    assert su["dynasty"] == "宋"
    # 知名度 = 名篇表条数 + 教材必背入选篇数
    assert su["fame"] == len(VerseIndex._FAMOUS_BY_AUTHOR["苏轼"]) + _textbook_picks("苏轼")
    assert su["fame"] > len(VerseIndex._FAMOUS_BY_AUTHOR["苏轼"])

    # 无评论时综合分只由知名度决定：李白 / 苏轼（名篇+教材最多）> 杜甫 > 李清照
    fames = [it["fame"] for it in items]
    assert fames == sorted(fames, reverse=True)
    assert set(authors[:2]) == {"李白", "苏轼"}
    assert authors.index("苏轼") < authors.index("杜甫")
    assert authors.index("杜甫") < authors.index("李清照")


def test_people_board_pool_sources_textbook_and_mao(client, db_file):
    """池子除 89 位名篇作者外，还收教材/选本诗人与毛泽东；无名氏等非个人署名不收。"""
    _add_poem(db_file, "p_mao_1", "毛泽东", "沁园春·雪", "北国风光，千里冰封，万里雪飘。", dynasty="近现代")
    _add_poem(db_file, "p_zj_1", "曾几", "三衢道中", "梅子黄时日日晴，小溪泛尽却山行。")
    _add_poem(db_file, "p_qw_1", "丘为", "寻西山隐者不遇", "绝顶一茅茨，直上三十里。", dynasty="唐")
    _add_poem(db_file, "p_wm_1", "无名氏", "佚名诗", "无名氏写的一句诗。")

    items = client.get("/api/v1/people/board").json()["items"]
    authors = [it["author"] for it in items]
    assert "毛泽东" in authors
    assert "曾几" in authors  # 小学必背《三衢道中》，不在 89 人名篇表里
    assert "丘为" in authors  # 唐诗三百首选本作者
    assert "无名氏" not in authors
    by_name = {it["author"]: it for it in items}
    # 毛泽东：名篇种子 + 教材入选篇数（已进名篇表，不再单独加分），进入综合排序前列
    from scripts.poetry_search import VerseIndex
    assert by_name["毛泽东"]["fame"] == (
        len(VerseIndex._FAMOUS_BY_AUTHOR["毛泽东"]) + _textbook_picks("毛泽东")
    )
    assert by_name["毛泽东"]["fame"] >= 20
    assert by_name["毛泽东"]["dynasty"] == "近现代"
    assert by_name["曾几"]["fame"] >= 1  # 教材入选贡献知名度
    assert authors.index("毛泽东") < authors.index("曾几")


def test_people_board_includes_subscribed_and_mentioned_authors(client, db_file):
    """订阅过的诗人、公开评论里提到过的诗人进入池子；私密内容提到的诗词不进池。"""
    v_li = _add_poem(db_file, "p_li_1", "李白", "静夜思", "床前明月光，疑是地上霜。", dynasty="唐")
    _add_poem(db_file, "p_cy_1", "陈毅", "梅岭三章", "断头今日意如何？创业艰难百战多。", dynasty="近现代")
    _add_poem(db_file, "p_gq_1", "高启", "梅花", "雪满山中高士卧，月明林下美人来。", dynasty="明")

    names = lambda: [it["author"] for it in client.get("/api/v1/people/board").json()["items"]]
    assert "陈毅" not in names() and "高启" not in names()

    _, h = login(client, "阿岚")
    resp = client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "陈毅"}, headers=h)
    assert resp.status_code == 201, resp.text
    assert "陈毅" in names()
    # 取消订阅后回到池外
    resp = client.request("DELETE", "/api/v1/subscriptions", json={"kind": "poet", "value": "陈毅"}, headers=h)
    assert resp.status_code in (200, 204), resp.text
    assert "陈毅" not in names()

    # 公开评论正文提到陈毅 → 进池，且这条评论计入陈毅
    tree = create_tree(client, h, verse=v_li)
    resp = post_node(client, h, tree["id"], type="note", content="陈毅的诗很有气势，再读一遍。")
    assert resp.status_code == 201, resp.text
    board = {it["author"]: it for it in client.get("/api/v1/people/board").json()["items"]}
    assert "陈毅" in board and board["陈毅"]["comment_count"] == 1

    # 私密树里提到高启：不参与公开提及，也不进池
    priv = create_tree(client, h, verse=v_li, visibility="private")
    resp = post_node(client, h, priv["id"], type="note", content="高启的梅花写得清冷。")
    assert resp.status_code == 201, resp.text
    assert "高启" not in names()



def test_people_board_counts_match_author_comments(client, db_file):
    """评论数与作者页同口径：别名/引用归属、跨树去重、隐藏/私密排除、人物志公开划线计入。"""
    v_su1 = _add_poem(db_file, "p_su_1", "苏轼", "水调歌头", "明月几时有，把酒问青天。")
    v_su2 = _add_poem(db_file, "p_su_2", "苏轼", "定风波", "莫听穿林打叶声。")
    v_su3 = _add_poem(db_file, "p_su_3", "蘇軾", "念奴娇", "大江东去，浪淘尽、千古风流人物。")
    v_su4 = _add_poem(db_file, "p_su_4", "苏轼", "赤壁赋", "惟江上之清风，与山间之明月。")
    v_du = _add_poem(db_file, "p_du_1", "杜甫", "望岳", "会当凌绝顶，一览众山小。", dynasty="唐")
    v_wzh = _add_poem(db_file, "p_wzh_1", "王之涣", "登鹳雀楼", "白日依山尽，黄河入海流。", dynasty="唐")

    _, oh = login(client, "阿岚")
    _, rh = login(client, "老廖")

    t_su1 = create_tree(client, oh, verse=v_su1)
    t_su2 = create_tree(client, oh, verse=v_su2)
    t_su3 = create_tree(client, oh, verse=v_su3)
    t_du = create_tree(client, oh, verse=v_du)
    t_wzh = create_tree(client, oh, verse=v_wzh)

    # 同一人同一段正文复制到两棵树：按「评论者 + 正文」去重，只算 1 条
    dup = "一蓑烟雨任平生，写在苏轼的树下。"
    assert post_node(client, oh, t_su1["id"], type="note", content=dup).status_code == 201
    assert post_node(client, oh, t_su2["id"], type="note", content=dup).status_code == 201

    # 挂在苏轼树下但锚点落在杜甫诗上 → 归杜甫，不算苏轼
    r = post_node(
        client, rh, t_su1["id"], type="note",
        content="会当凌绝顶，一览众山小。", anchor_verse_id=v_du,
    )
    assert r.status_code == 201, r.text

    # 正文同时提到两位作者 → 各算 1 条
    body = "杜甫沉郁，苏轼旷达，都是真性情。"
    assert post_node(client, rh, t_du["id"], type="note", content=body).status_code == 201

    # 繁体别名「蘇軾」同样归到规范名苏轼
    assert post_node(client, rh, t_su3["id"], type="note", content="大江东去，浪淘尽、千古风流人物。").status_code == 201

    # 隐藏节点不计
    hidden = post_node(client, rh, t_su1["id"], type="note", content="这条被隐藏了，苏轼也不算。")
    assert hidden.status_code == 201
    conn = sqlite3.connect(db_file)
    conn.execute("UPDATE node SET status = 'hidden' WHERE id = ?", (hidden.json()["node"]["id"],))
    conn.commit()
    conn.close()

    # 私密树不计
    t_priv = create_tree(client, oh, visibility="private", verse=v_su4)
    assert post_node(client, oh, t_priv["id"], type="note", content="私密树里谈苏轼。").status_code == 201

    # 池外作者（王之涣）的评论不影响人物板
    assert post_node(client, oh, t_wzh["id"], type="note", content="白日依山尽，写得开阔。").status_code == 201

    # 人物志公开划线评论计入；无诗句线索时回落所属作者苏轼
    _sushi_note(client, rh, "读苏轼长文，想起他的旷达。")

    board = {it["author"]: it["comment_count"] for it in client.get("/api/v1/people/board").json()["items"]}
    # 苏轼：复制去重 1 + 正文提及 1 + 繁体别名 1 + 人物志划线 1
    assert board["苏轼"] == 4
    # 杜甫：锚点归属 1 + 正文提及 1
    assert board["杜甫"] == 2
    assert board["李白"] == 0

    # 与作者页「关于 X 诗词的评论」total 完全同口径（含繁体别名入口）
    for author, expected in (("苏轼", 4), ("杜甫", 2), ("李白", 0)):
        comments = client.get(
            f"/api/v1/authors/{author}/comments", params={"offset": 0, "limit": 50}
        ).json()
        assert comments["total"] == expected, author
        assert board[author] == comments["total"], author
    trad = client.get("/api/v1/authors/蘇軾/comments", params={"limit": 50}).json()
    assert trad["author"] == "苏轼" and trad["total"] == 4


def test_people_board_cache_and_invalidation(client, db_file, monkeypatch):
    """同一评论签名命中缓存；新增 / 隐藏评论、新增人物志划线后自动失效重算。"""
    v_su1 = _add_poem(db_file, "p_su_1", "苏轼", "水调歌头", "明月几时有，把酒问青天。")
    v_su2 = _add_poem(db_file, "p_su_2", "苏轼", "定风波", "莫听穿林打叶声。")

    monkeypatch.setattr(people_board, "_CACHE", {})
    calls = {"n": 0}
    real = people_board._count_comments

    def counting(conn, db_path, pool):
        calls["n"] += 1
        return real(conn, db_path, pool)

    monkeypatch.setattr(people_board, "_count_comments", counting)

    first = client.get("/api/v1/people/board").json()
    assert calls["n"] == 1
    again = client.get("/api/v1/people/board").json()
    assert calls["n"] == 1 and again == first

    # 返回的是副本，外部改动不会污染缓存
    again["items"][0]["comment_count"] = 999
    assert client.get("/api/v1/people/board").json()["items"][0]["comment_count"] == first["items"][0]["comment_count"]
    assert calls["n"] == 1

    # 新增评论 → 签名变化，缓存失效
    _, h = login(client, "阿岚")
    tree = create_tree(client, h, verse=v_su1)
    posted = post_node(client, h, tree["id"], type="note", content="新评论谈苏轼。")
    assert posted.status_code == 201
    after = client.get("/api/v1/people/board").json()
    assert calls["n"] == 2

    def su_count(payload):
        return next(it["comment_count"] for it in payload["items"] if it["author"] == "苏轼")

    assert su_count(after) == su_count(first) + 1

    # 节点隐藏 → 签名变化，计数回落
    node_id = posted.json()["node"]["id"]
    conn = sqlite3.connect(db_file)
    conn.execute("UPDATE node SET status = 'hidden' WHERE id = ?", (node_id,))
    conn.commit()
    conn.close()
    hidden = client.get("/api/v1/people/board").json()
    assert calls["n"] == 3
    assert su_count(hidden) == su_count(first)

    # 人物志新增公开划线评论 → 签名变化
    tree2 = create_tree(client, h, verse=v_su2)
    assert post_node(client, h, tree2["id"], type="note", content="再评一句苏轼。").status_code == 201
    client.get("/api/v1/people/board")
    assert calls["n"] == 4
    _sushi_note(client, h, "人物志划线也计入。")
    note_after = client.get("/api/v1/people/board").json()
    assert calls["n"] == 5

    # 新增订阅 → 签名变化，缓存失效重算
    r = client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "杜甫"}, headers=h)
    assert r.status_code == 201, r.text
    client.get("/api/v1/people/board")
    assert calls["n"] == 6
