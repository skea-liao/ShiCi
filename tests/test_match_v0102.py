"""v0.102.0 自动匹配意图分流、无命中推荐与不挂诗存储。"""

from __future__ import annotations

import json
import os
import re
import sqlite3

from tests.helpers import create_tree, login, post_node


def _add_poem(db_file, pid, author, title, lines, dynasty="唐", kind="shi"):
    """插入一首诗：paragraphs 为整诗行，verse 按半句拆行（与线上 verse 粒度一致）。"""
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, "
        "author_simple, title_simple, fame) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)",
        (pid, dynasty, kind, author, title, json.dumps(lines, ensure_ascii=False), author, title),
    )
    clauses: list[str] = []
    for line in lines:
        clauses.extend([c for c in re.split(r"[，。！？；、]", line) if c])
    for idx, raw in enumerate(lines):
        # 每行可能包含上下两句，拆成与线上一致的半句 verse（每个半句一个 verse）
        for sub_idx, part in enumerate(re.split(r"(?<=[，。！？；、])", raw)):
            if not part.strip():
                continue
            norm = re.sub(r"[，。！？；、\s]", "", part)
            if not norm:
                continue
            conn.execute(
                """INSERT INTO verse (id, poem_id, dynasty, kind, author, title,
                                      line_no, content, normalized, char_len,
                                      content_simple, normalized_simple, fame)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                (
                    f"{pid}_v{idx}_{sub_idx}", pid, dynasty, kind, author, title,
                    idx * 10 + sub_idx, part, norm, len(norm), part, norm,
                ),
            )
    conn.commit()
    conn.close()
    return clauses


def _seed_poems(db_file):
    _add_poem(db_file, "p_jinse", "李商隐", "锦瑟", [
        "锦瑟无端五十弦，", "一弦一柱思华年。", "庄生晓梦迷蝴蝶，", "望帝春心托杜鹃。",
        "沧海月明珠有泪，", "蓝田日暖玉生烟。", "此情可待成追忆，", "只是当时已惘然。",
    ])
    _add_poem(db_file, "p_jiangxue", "柳宗元", "江雪", [
        "千山鸟飞绝，", "万径人踪灭。", "孤舟蓑笠翁，", "独钓寒江雪。",
    ])
    _add_poem(db_file, "p_chunxiao", "孟浩然", "春晓", [
        "春眠不觉晓，", "处处闻啼鸟。", "夜来风雨声，", "花落知多少。",
    ])
    _add_poem(db_file, "p_guanque", "王之涣", "登鹳雀楼", [
        "白日依山尽，", "黄河入海流。", "欲穷千里目，", "更上一层楼。",
    ])
    _add_poem(db_file, "p_shanjü", "王维", "山居秋暝", [
        "空山新雨后，", "天气晚来秋。", "明月松间照，", "清泉石上流。",
    ])


def test_detect_poem_line_beats_dictionary(client, db_file):
    """用户写出的整句诗必须识别为原诗，而不是词典/固定兜底。"""
    _seed_poems(db_file)
    r = client.post(
        "/api/v1/verses/associate",
        json={"text": "此情可待成追忆，只是当时已惘然", "limit": 2},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["items"][0]["author"] == "李商隐"
    assert body["items"][0]["title"] == "锦瑟"
    assert body["items"][0]["match"] == "detect"
    assert body["items"][0]["reason_kind"] == "detect"

    r = client.post(
        "/api/v1/verses/associate",
        json={"text": "孤舟蓑笠翁，独钓寒江雪", "limit": 2},
    )
    body = r.json()
    assert body["items"][0]["author"] == "柳宗元"
    assert body["items"][0]["title"] == "江雪"
    assert body["items"][0]["match"] == "detect"


def test_short_fragment_matches_famous_poem(client, db_file):
    """3–6 字诗句片段（寒江雪）走名句池匹配，能精确落到《江雪》。"""
    _seed_poems(db_file)
    body = client.post("/api/v1/verses/associate", json={"text": "寒江雪", "limit": 2}).json()
    first = body["items"][0]
    assert first["author"] == "柳宗元" and first["title"] == "江雪"
    assert first["match"] == "snippet"
    assert first["reason_kind"] == "snippet"


def test_four_char_idiom_not_matched_to_cold_poem(client, db_file):
    """四字成语不能命中冷门诗句（5 字以下不做整句识别）。"""
    _add_poem(db_file, "p_yuji", "虞集", "苏武慢", [
        "帐暖金丝，", "云淡风轻。",
    ])
    _add_poem(db_file, "p_huang", "黄庭坚", "步蟾宫 妓女", [
        "虫儿真个忒灵利。", "落花流水。",
    ])
    for text in ("云淡风轻", "落花流水"):
        body = client.post("/api/v1/verses/associate", json={"text": text, "limit": 2}).json()
        assert body["items"]
        assert all(it["match"] == "recommend" for it in body["items"]), body["items"]
        assert all(it["author"] not in ("虞集", "黄庭坚") for it in body["items"])
        assert all(it["reason_kind"] == "recommend" for it in body["items"])


def test_five_char_line_from_unfamous_poem_recognized_v01024(client, db_file):
    """v0.102.4：整句引用不再要求命中诗出自名篇表——5 字以上精确命中即可识别。

    「人生不满百，常怀千岁忧」在库内见于多种非名篇（苏轼、两汉乐府、无名氏等），
    旧逻辑因名篇过滤全部丢弃，首页只能给推荐。
    """
    _add_poem(db_file, "p_rensheng", "无名氏", "古诗十九首 其十五", [
        "人生不满百，", "常怀千岁忧。", "昼短苦夜长，", "何不秉烛游。",
    ])
    body = client.post(
        "/api/v1/verses/associate",
        json={"text": "人生不满百，常怀千岁忧。", "limit": 3},
    ).json()
    assert body["items"], body
    first = body["items"][0]
    assert first["match"] == "detect" and first["reason_kind"] == "detect"
    assert first["title"] == "古诗十九首 其十五"
    assert first["author"] == "无名氏"


def test_lexicon_wording_no_single_char_false_hits(client):
    """单字误命中收紧：距离/离职不再命中送别，下个月不再命中月。"""
    _seed_poems(os.environ["SHICI_DB"])
    for text in ("距离", "离职了", "下个月"):
        body = client.post("/api/v1/verses/associate", json={"text": text, "limit": 2}).json()
        assert body["imagery"] == [], (text, body["imagery"])
        assert body["items"] and all(it["match"] == "recommend" for it in body["items"])

    body = client.post(
        "/api/v1/verses/associate", json={"text": "今晚月色真好，有点想家", "limit": 2}
    ).json()
    assert "月" in body["imagery"] and "思乡" in body["imagery"]
    assert body["items"] and all(it["reason"] for it in body["items"])


def test_new_imagery_tags_for_real_life_thoughts(client):
    body = client.post("/api/v1/verses/associate", json={"text": "失业了", "limit": 2}).json()
    assert "失意" in body["imagery"]
    body = client.post("/api/v1/verses/associate", json={"text": "下雪了", "limit": 2}).json()
    assert "雪" in body["imagery"]


def test_no_hit_recommends_stable_and_varied(client, db_file):
    """无命中给推荐（非固定同一首）；同输入稳定、不同输入轮换。"""
    _seed_poems(db_file)
    texts = ["今天天气不错", "工作太忙了", "晚上吃什么", "周末去哪儿", "生活碎片"]
    firsts = []
    for text in texts:
        body = client.post("/api/v1/verses/associate", json={"text": text, "limit": 2}).json()
        assert body["items"]
        assert all(it["match"] == "recommend" for it in body["items"])
        assert all(it["reason_kind"] == "recommend" and it["reason"] for it in body["items"])
        firsts.append(body["items"][0]["verse_id"])
    assert len(set(firsts)) > 1, firsts
    # 同一输入返回顺序稳定
    again = client.post("/api/v1/verses/associate", json={"text": texts[0], "limit": 2}).json()
    assert again["items"][0]["verse_id"] == firsts[0]


def test_free_tree_and_anchor_source_contract(client):
    """不挂诗写进个人私密自由树；节点可显式 anchor 为空并记录 anchor_source。"""
    owner, headers = login(client, "想法用户")
    r1 = client.post("/api/v1/trees/free", headers=headers)
    assert r1.status_code == 200, r1.text
    free1 = r1.json()
    assert free1["root"]["verse_id"] == ""
    assert free1["visibility"] == "private"
    r2 = client.post("/api/v1/trees/free", headers=headers)
    assert r2.json()["id"] == free1["id"]

    created = post_node(
        client, headers, free1["id"],
        type="note", content="不挂诗的想法", anchor_verse_id="", anchor_source="",
    )
    assert created.status_code == 201, created.text
    node = created.json()["node"]
    assert node["anchor"]["verse_id"] == ""
    assert node["anchor_source"] == ""
    tree = client.get(f"/api/v1/trees/{free1['id']}", params={"view": "owner"}, headers=headers).json()
    assert [n["content"] for n in tree["nodes"]] == ["不挂诗的想法"]
    assert tree["nodes"][0]["anchor"]["verse_id"] == ""

    # 自由树不进入公开树列表，也不允许切公开
    public_ids = [t["tree_id"] for t in client.get("/api/v1/public/trees").json()["items"]]
    assert free1["id"] not in public_ids
    patch = client.patch(
        f"/api/v1/trees/{free1['id']}", json={"visibility": "public"}, headers=headers
    )
    assert patch.status_code == 400

    # 普通诗树：显式空 anchor 不挂诗；anchor_source 透传
    normal = create_tree(client, headers, verse="v_test_1")
    created = post_node(
        client, headers, normal["id"],
        type="note", content="显式不挂诗", anchor_verse_id="",
    )
    assert created.status_code == 201, created.text
    assert created.json()["node"]["anchor"]["verse_id"] == ""
    created = post_node(
        client, headers, normal["id"],
        type="note", content="识别到诗句", anchor_verse_id="v_test_2", anchor_source="detect",
    )
    assert created.status_code == 201, created.text
    assert created.json()["node"]["anchor_source"] == "detect"


def test_fix_misattached_node_script_moves_to_jinse_tree(client, db_file, tmp_path):
    """陀二评论误挂《月下独酌》→ 脚本迁到《锦瑟》树，补链接、可幂等重跑。"""
    from scripts.fix_misattached_nodes import (
        LINKS,
        NODE_CONTENT,
        NODE_ID,
        TARGET_ANCHOR_VERSE,
        TARGET_POEM_ID,
        TARGET_ROOT_VERSE,
        apply_fix,
    )

    _add_poem(db_file, TARGET_POEM_ID, "李商隐", "锦瑟", [
        "锦瑟无端五十弦，", "一弦一柱思华年。", "庄生晓梦迷蝴蝶，", "望帝春心托杜鹃。",
        "沧海月明珠有泪，", "蓝田日暖玉生烟。", "此情可待成追忆，", "只是当时已惘然。",
    ])
    # 固定成线上诗句 id，供脚本常量对齐
    conn = sqlite3.connect(db_file)
    conn.execute(
        f"UPDATE verse SET id = ? WHERE poem_id = ? AND normalized_simple = '锦瑟无端五十弦'",
        (TARGET_ROOT_VERSE, TARGET_POEM_ID),
    )
    conn.execute(
        f"UPDATE verse SET id = ? WHERE poem_id = ? AND normalized_simple = '此情可待成追忆'",
        (TARGET_ANCHOR_VERSE, TARGET_POEM_ID),
    )
    conn.execute(
        f"UPDATE verse SET id = ? WHERE poem_id = ? AND normalized_simple = '只是当时已惘然'",
        ("a383d3e24cac81f3", TARGET_POEM_ID),
    )
    conn.commit()
    conn.close()

    old_owner, old_h = login(client, "鲁镇老廖")
    author, _ = login(client, "陀二")
    old_tree = create_tree(client, old_h, verse="v_test_1")
    conn = sqlite3.connect(db_file)
    conn.execute(
        """INSERT INTO node (id, tree_id, parent_id, author_id, anchor_verse_id,
                             type, content, verse_links, status, created_at)
           VALUES (?, ?, NULL, ?, ?, 'note', ?, '[]', 'visible', ?)""",
        (NODE_ID, old_tree["id"], author["id"], "v_test_1", NODE_CONTENT,
         "2026-12-30T03:38:44.138515Z"),
    )
    conn.commit()
    conn.close()

    backup_dir = tmp_path / "backup"
    res = apply_fix(db_file, backup_dir=backup_dir)
    assert res["status"] == "migrated" and res["created_tree"] is True
    assert (backup_dir / f"node_{NODE_ID}_pre-v0.102.0.json").exists()

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    node = conn.execute("SELECT * FROM node WHERE id = ?", (NODE_ID,)).fetchone()
    assert node["tree_id"] == res["tree_id"]
    assert node["anchor_verse_id"] == TARGET_ANCHOR_VERSE
    assert node["anchor_source"] == "detect"
    assert json.loads(node["verse_links"]) == LINKS
    tree = conn.execute("SELECT * FROM tree WHERE id = ?", (res["tree_id"],)).fetchone()
    assert tree["root_verse_id"] == TARGET_ROOT_VERSE
    assert tree["owner_id"] == author["id"] and tree["visibility"] == "public"
    old = conn.execute("SELECT * FROM tree WHERE id = ?", (old_tree["id"],)).fetchone()
    assert old["updated_at"] == old["created_at"]
    conn.close()

    again = apply_fix(db_file)
    assert again["status"] == "already_ok"
    assert apply_fix(db_file, dry_run=True)["status"] == "already_ok"
