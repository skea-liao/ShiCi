"""订阅 / 发现 / 意念匹配接口测试。"""

from tests.helpers import login


def test_discover_anonymous_has_items(client):
    r = client.get("/api/v1/discover")
    assert r.status_code == 200
    body = r.json()
    assert body["items"], "冷启动也应有精选诗句"
    assert body["sources"]
    item = body["items"][0]
    assert {"verse_id", "content", "author", "title", "poem", "reason"} <= item.keys()
    assert item["poem"]["paragraphs"]


def test_subscription_requires_login(client):
    assert client.get("/api/v1/subscriptions").status_code == 401
    assert client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "李白"}).status_code == 401


def test_subscription_add_list_remove(client):
    user, headers = login(client, "订阅者")
    assert client.get("/api/v1/subscriptions", headers=headers).json()["items"] == []

    added = client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "李白"}, headers=headers)
    assert added.status_code == 201
    assert added.json()["items"] == [{"kind": "poet", "value": "李白"}]

    # 幂等：重复添加不产生重复项
    again = client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "李白"}, headers=headers)
    assert len(again.json()["items"]) == 1

    client.post("/api/v1/subscriptions", json={"kind": "imagery", "value": "月"}, headers=headers)
    items = client.get("/api/v1/subscriptions", headers=headers).json()["items"]
    assert {"kind": "poet", "value": "李白"} in items
    assert {"kind": "imagery", "value": "月"} in items

    removed = client.request(
        "DELETE", "/api/v1/subscriptions", json={"kind": "poet", "value": "李白"}, headers=headers
    )
    assert removed.status_code == 200
    assert {"kind": "poet", "value": "李白"} not in removed.json()["items"]


def test_subscription_invalid(client):
    _, headers = login(client, "校验者")
    assert client.post("/api/v1/subscriptions", json={"kind": "theme", "value": "月"}, headers=headers).status_code == 400
    assert client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "  "}, headers=headers).status_code in (400, 422)


def test_discover_uses_subscription(client):
    _, headers = login(client, "推荐者")
    client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "李白"}, headers=headers)
    body = client.get("/api/v1/discover", headers=headers).json()
    assert body["items"]
    assert "订阅·李白" in body["sources"]


def test_associate_imagery(client):
    r = client.post("/api/v1/verses/associate", json={"text": "今晚月色真好，有点想家"})
    assert r.status_code == 200
    body = r.json()
    assert "月" in body["imagery"]
    assert body["items"], "想家 + 月色 应联想到诗句"
    assert all("reason" in item for item in body["items"])


def test_associate_no_hit_falls_back_to_classic(client):
    """v0.102.0 意象词典没命中不再固定李白兜底：给推荐候选，用户不点就不挂诗。"""
    body = client.post("/api/v1/verses/associate", json={"text": "今天天气不错"}).json()
    assert body["items"], "无命中仍给可点选的推荐候选"
    assert all(item.get("reason_kind") == "recommend" and item.get("reason") for item in body["items"])
    assert all(item.get("match") == "recommend" for item in body["items"])


def test_associate_relationship_thought_hits_love_imagery(client):
    """v0.54.0「夫妻相处/相伴一生」等白话命中情感意象，联想到相通情诗。"""
    text = "夫妻本是同林鸟，大难临头各自飞。夫妻之间，该如何相处，相伴一生？"
    body = client.post("/api/v1/verses/associate", json={"text": text, "limit": 2}).json()
    assert "情" in body["imagery"]
    assert body["items"]
    assert all("reason" in item for item in body["items"])


def test_public_trees_lists_all_public_hides_private(client):
    """v0.45.0 发现页公共树列表：全部 public 树、按最近活跃降序、排除私密树。"""
    from tests.helpers import create_tree, post_node

    owner, headers = login(client, "种树人")
    t1 = create_tree(client, headers, visibility="public")
    t2 = create_tree(client, headers, visibility="public")
    t3 = create_tree(client, headers, visibility="private")
    post_node(client, headers, t2["id"], type="note", content="第二条更活跃")

    r = client.get("/api/v1/public/trees")
    assert r.status_code == 200
    body = r.json()
    ids = [item["tree_id"] for item in body["items"]]
    assert body["total"] == 2
    assert ids == [t2["id"], t1["id"]]
    assert t3["id"] not in ids
    item = body["items"][0]
    assert {
        "tree_id", "owner", "root", "public_nodes", "participants", "last_active_at"
    } <= item.keys()
    assert item["owner"]["nickname"] == "种树人"
    assert item["root"]["content"]
    # v0.47.0 返回整诗段落，供前端把半句补成完整语义句（不再「秦时明月汉时关，」）
    assert item["root"]["paragraphs"] and item["root"]["paragraphs"] == t2["root"]["paragraphs"]
    assert item["public_nodes"] >= 1


def test_poem_verses_endpoint(client):
    """v0.49.0 整诗逐句 verse_id，供全诗弹层点选任意一句精确挂诗。"""
    r = client.get("/api/v1/poems/p_test_jingyesi/verses")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 2
    assert items[0]["verse_id"] == "v_test_1"
    assert items[0]["content"] == "床前明月光，疑是地上霜。"
    assert items[1]["verse_id"] == "v_test_2"
    assert items[1]["line_no"] == 1
    assert client.get("/api/v1/poems/not_exist/verses").status_code == 404


def test_associate_and_theme_carry_paragraphs_v0560(client, db_file):
    """v0.56.0 联想与主题树根带全诗段落，供前端把半句补成完整语义句。"""
    body = client.post("/api/v1/verses/associate", json={"text": "今晚月色真好", "limit": 3}).json()
    assert body["items"]
    assert all(isinstance(it.get("paragraphs"), list) and it["paragraphs"] for it in body["items"])


def test_discover_dedup_fallback_without_normalized_simple(client, db_file):
    """v0.62.0：兜底句不带 normalized_simple 时，仍按开头归一去重，不与订阅首句撞车。"""
    import json
    import sqlite3

    # 给夹具库补一条与「床前明月光」同开头的异文兜底，模拟 _anchored_verses 返回
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
        "VALUES ('p_dup', '唐', 'shi', '李白', '静夜思', ?, '李白', '静夜思', 0.9)",
        (json.dumps(["床前明月光，疑是地上影。"], ensure_ascii=False),),
    )
    conn.execute(
        "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, content, normalized, "
        "char_len, content_simple, normalized_simple, fame) "
        "VALUES ('v_dup', 'p_dup', '唐', 'shi', '李白', '静夜思', 0, '床前明月光，', '床前明月光', "
        "5, '床前明月光，', '床前明月光', 0.9)",
    )
    conn.commit()
    conn.close()

    _, headers = login(client, "去重者")
    client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "李白"}, headers=headers)
    body = client.get("/api/v1/discover", headers=headers).json()
    openings = [it["content"].replace("，", "")[:5] for it in body["items"]]
    assert len(openings) == len(set(openings)), "订阅流不应出现同诗开头重复"


def test_discover_poet_subscription_stays_on_poet(client, db_file):
    """v0.63.0：订阅苏轼应整屏都是苏轼名篇，不被「月」意象兜底挤掉，同首异文只取一首。"""
    import json
    import sqlite3

    conn = sqlite3.connect(db_file)
    paras_sdt = ["明月几时有，把酒问青天。"]
    paras_nnj = ["大江东去，浪淘尽、千古风流人物。"]
    for pid, paras in [
        ("p_sushi_sdt", paras_sdt),
        ("p_sushi_sdt_var", paras_sdt),  # 同诗文指纹的异文刻本
        ("p_sushi_nnj", paras_nnj),
        ("p_libai_yd", ["举杯邀明月，对影成三人。"]),
    ]:
        conn.execute(
            "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
            "VALUES (?, '宋', 'ci', ?, ?, ?, ?, ?, 0.9)",
            (pid, "苏轼" if pid.startswith("p_sushi") else "李白",
             "水调歌头" if "sdt" in pid else "念奴娇" if "nnj" in pid else "月下独酌",
             json.dumps(paras, ensure_ascii=False),
             "苏轼" if pid.startswith("p_sushi") else "李白",
             "水调歌头" if "sdt" in pid else "念奴娇" if "nnj" in pid else "月下独酌"),
        )
    verses = [
        ("v_sushi_1", "p_sushi_sdt", "明月几时有，把酒问青天。", "明月几时有把酒问青天"),
        ("v_sushi_var", "p_sushi_sdt_var", "明月几时有，", "明月几时有"),
        ("v_sushi_2", "p_sushi_nnj", "大江东去，浪淘尽、千古风流人物。", "大江东去浪淘尽千古风流人物"),
        ("v_libai_yd", "p_libai_yd", "举杯邀明月，对影成三人。", "举杯邀明月对影成三人"),
    ]
    conn.executemany(
        "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, content, normalized, "
        "char_len, content_simple, normalized_simple, fame) VALUES (?, ?, '宋', 'ci', ?, ?, 0, ?, ?, ?, ?, ?, 0.9)",
        [(vid, pid, "苏轼" if vid.startswith("v_sushi") else "李白",
          "水调歌头" if "sdt" in vid else "念奴娇" if "nnj" in vid else "月下独酌",
          content, norm, len(norm), content, norm)
         for vid, pid, content, norm in verses],
    )
    conn.commit()
    conn.close()

    _, headers = login(client, "苏轼迷")
    client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "苏轼"}, headers=headers)
    body = client.get("/api/v1/discover", headers=headers).json()
    assert body["items"]
    assert all(it["author"] == "苏轼" for it in body["items"]), "订阅苏轼的流里不应混入其他诗人"
    assert all("举杯邀明月" not in it["content"] for it in body["items"]), "意象兜底不得挤掉订阅对象"
    assert sum("明月几时有" in it["content"] for it in body["items"]) == 1, "同首异文刻本只取一首"


def test_discover_offset_refreshes_subscribed_poet(client, db_file):
    """v0.89.1：换一批按 offset 跳过已展示的诗句，返回订阅诗人的其他作品。"""
    import json
    import re
    import sqlite3

    conn = sqlite3.connect(db_file)
    for i in range(1, 5):
        pid = f"p_libai_refresh_{i}"
        lines = [f"李白新句{i}之一，清风满袖。", f"李白新句{i}之二，明月入怀。"]
        norm = re.sub(r"[，。！？、；：\s]", "", lines[0])
        conn.execute(
            "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
            "VALUES (?, '唐', 'shi', '李白', ?, ?, '李白', ?, 0.5)",
            (pid, f"刷新诗{i}", json.dumps(lines, ensure_ascii=False), f"刷新诗{i}"),
        )
        conn.execute(
            "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, content, normalized, "
            "char_len, content_simple, normalized_simple, fame) "
            "VALUES (?, ?, '唐', 'shi', '李白', ?, 0, ?, ?, ?, ?, ?, 0.5)",
            (f"v_libai_refresh_{i}", pid, f"刷新诗{i}", lines[0], norm, len(norm), lines[0], norm),
        )
    conn.commit()
    conn.close()

    _, headers = login(client, "换一批")
    client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "李白"}, headers=headers)
    first = client.get("/api/v1/discover?limit=2&offset=0", headers=headers).json()["items"]
    second = client.get("/api/v1/discover?limit=2&offset=2", headers=headers).json()["items"]
    assert len(first) == 2 and len(second) == 2
    assert all(it["author"] == "李白" for it in first + second)
    assert not ({it["verse_id"] for it in first} & {it["verse_id"] for it in second}), "换一批不应重复上一批"


def test_discover_multi_poet_interleaved(client):
    """v0.89.2：多位订阅诗人的推荐交错轮转，不会让某一位占满整屏。"""
    _, headers = login(client, "双订阅")
    client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "李白"}, headers=headers)
    client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "测试作者1"}, headers=headers)
    items = client.get("/api/v1/discover?limit=4&offset=0", headers=headers).json()["items"]
    assert items, "双订阅应有推荐"
    authors = {it["author"] for it in items}
    assert authors == {"李白", "测试作者1"}, f"两位订阅诗人都应出现，实际 {authors}"
    assert items[0]["author"] != items[1]["author"], "前两条应来自不同诗人"


def test_discover_imagery_subscription_refreshable(client, db_file):
    """v0.89.3：订阅意象（酒）走泛匹配名篇大池，换一批能翻到其他含该意象的诗。"""
    import json as _json
    import re as _re
    import sqlite3 as _sqlite3

    conn = _sqlite3.connect(db_file)
    for i in range(1, 6):
        pid = f"p_jiu_{i}"
        line = f"酒入愁肠{i}，化作相思泪。"
        norm = _re.sub(r"[，。！？、；：\s]", "", line)
        conn.execute(
            "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
            "VALUES (?, '宋', 'ci', '测试酒仙', ?, ?, '测试酒仙', ?, 0.4)",
            (pid, f"酒诗{i}", _json.dumps([line], ensure_ascii=False), f"酒诗{i}"),
        )
        conn.execute(
            "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, content, normalized, "
            "char_len, content_simple, normalized_simple, fame) "
            "VALUES (?, ?, '宋', 'ci', '测试酒仙', ?, 0, ?, ?, ?, ?, ?, 0.4)",
            (f"v_jiu_{i}", pid, f"酒诗{i}", line, norm, len(norm), line, norm),
        )
    conn.commit()
    conn.close()

    _, headers = login(client, "酒客")
    client.post("/api/v1/subscriptions", json={"kind": "imagery", "value": "酒"}, headers=headers)
    first = client.get("/api/v1/discover?limit=2&offset=0", headers=headers).json()["items"]
    second = client.get("/api/v1/discover?limit=2&offset=2", headers=headers).json()["items"]
    assert first and second
    assert not ({it["verse_id"] for it in first} & {it["verse_id"] for it in second}), "换一批不应重复上一批"
    assert all("酒" in (it.get("normalized_simple") or "") for it in first + second), "订阅酒的流里应是含酒诗句"


def test_cold_start_dedupes_variant_editions_of_same_poem(db_file):
    """v0.92.4：冷启动不把《静夜思》的繁简异文刻本各列一次。"""
    import json
    import sqlite3

    from scripts.poetry_search import fold_key
    from server.discover import recommendations

    conn = sqlite3.connect(str(db_file))
    try:
        editions = [
            ("p_jys_a", "静夜思", ["床前明月光，", "疑是地上霜。", "举头望山月，", "低头思故乡。"]),
            ("p_jys_b", "靜夜思", ["床前看月光，", "疑是地上霜。", "举头望山月，低头思故乡。"]),
        ]
        for pid, title, lines in editions:
            conn.execute(
                "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, source_id, "
                "author_simple, title_simple) VALUES (?, '唐', 'shi', '李白', ?, ?, '', '李白', ?)",
                (pid, title, json.dumps(lines, ensure_ascii=False), title),
            )
            for n, line in enumerate(lines):
                norm = fold_key(line)
                conn.execute(
                    "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, "
                    "content, normalized, char_len, content_simple, normalized_simple) "
                    "VALUES (?, ?, '唐', 'shi', '李白', ?, ?, ?, ?, ?, ?, ?)",
                    (f"v_{pid}_{n}", pid, title, n, line, norm, len(norm), line, norm),
                )
        conn.commit()
    finally:
        conn.close()
    items = recommendations(str(db_file), [], limit=8)["items"]
    titles = [t for t in items if "静夜思" in fold_key(t.get("title") or "")]
    assert len(titles) <= 1, f"同诗异文不应重复出现: {titles}"


def _seed_poems(db_file, author, lines, prefix):
    """给测试库塞入同一作者的多首独立诗（首句即锚点）。"""
    import json
    import re
    import sqlite3

    conn = sqlite3.connect(db_file)
    try:
        for i, line in enumerate(lines):
            pid = f"p_{prefix}_{i}"
            title = f"{prefix}诗{i}"
            norm = re.sub(r"[，。！？、；：\s]", "", line)
            conn.execute(
                "INSERT INTO poem (id, dynasty, kind, author, title, paragraphs, author_simple, title_simple, fame) "
                "VALUES (?, '唐', 'shi', ?, ?, ?, ?, ?, 0.9)",
                (pid, author, title, json.dumps([line], ensure_ascii=False), author, title),
            )
            conn.execute(
                "INSERT INTO verse (id, poem_id, dynasty, kind, author, title, line_no, content, normalized, "
                "char_len, content_simple, normalized_simple, fame) "
                "VALUES (?, ?, '唐', 'shi', ?, ?, 0, ?, ?, ?, ?, ?, 0.9)",
                (f"v_{prefix}_{i}", pid, author, title, line, norm, len(norm), line, norm),
            )
        conn.commit()
    finally:
        conn.close()


def _book_def(book_id, name, author, chars):
    return {
        "id": book_id, "name": name, "group": "经典选本", "desc": "测试",
        "picks": [(author, f"书诗第{c}") for c in chars],
    }


def _book_lines(chars):
    return [f"书诗第{c}句，清风徐来。" for c in chars]


def test_discover_poet_and_collection_combined_interleaved(client, db_file, monkeypatch):
    """v0.95.3：诗人 + 诗单组合订阅交错出现，诗单不能把诗人整屏挤掉。"""
    from server import collections as cols

    su_lines = [
        "明月几时有，把酒问青天。", "但愿人长久，千里共婵娟。", "大江东去，浪淘尽。",
        "竹杖芒鞋轻胜马，谁怕？", "不识庐山真面目，只缘身在此山中。",
        "欲把西湖比西子，淡妆浓抹总相宜。", "十年生死两茫茫，不思量。", "老夫聊发少年狂，左牵黄。",
    ]
    _seed_poems(db_file, "苏轼", su_lines, "su_mix")
    chars = "甲乙丙丁戊己庚辛"
    _seed_poems(db_file, "诗单作者", _book_lines(chars), "book_mix")
    monkeypatch.setattr(cols, "COLLECTION_DEFS", [_book_def("book_mix", "混合诗单", "诗单作者", chars)])

    _, headers = login(client, "组合订阅")
    client.post("/api/v1/subscriptions", json={"kind": "poet", "value": "苏轼"}, headers=headers)
    client.post("/api/v1/subscriptions", json={"kind": "collection", "value": "book_mix"}, headers=headers)

    items = client.get("/api/v1/discover?limit=8&offset=0", headers=headers).json()["items"]
    authors = [it["author"] for it in items]
    assert len(items) == 8
    assert "苏轼" in authors and "诗单作者" in authors, f"组合订阅两类都要出现: {authors}"
    assert sum(a == "苏轼" for a in authors) == 4, f"诗人应占约一半名额: {authors}"
    assert all(a != b for a, b in zip(authors, authors[1:])), f"两类应交替出现: {authors}"
    assert all("明月几时有" not in it["content"] or it["author"] == "苏轼" for it in items)

    # 换一批仍维持两类交错，且不与上一批重复
    nxt = client.get("/api/v1/discover?limit=8&offset=8", headers=headers).json()["items"]
    nauthors = [it["author"] for it in nxt]
    assert "苏轼" in nauthors and "诗单作者" in nauthors, f"第二批也应有诗人: {nauthors}"
    assert not ({it["verse_id"] for it in items} & {it["verse_id"] for it in nxt})


def test_discover_multiple_poets_and_collections_all_interleaved(client, db_file, monkeypatch):
    """v0.95.3：2 诗人 + 2 诗单四路订阅，每路都拿到均等名额、交错不挤占。"""
    from server import collections as cols

    _seed_poems(db_file, "苏轼", [
        "明月几时有，把酒问青天。", "但愿人长久，千里共婵娟。", "大江东去，浪淘尽。",
        "竹杖芒鞋轻胜马，谁怕？", "不识庐山真面目，只缘身在此山中。", "欲把西湖比西子。",
        "十年生死两茫茫。", "老夫聊发少年狂。",
    ], "su_four")
    _seed_poems(db_file, "王维", [
        "大漠孤烟直，长河落日圆。", "西出阳关无故人。", "空山新雨后，天气晚来秋。",
        "独在异乡为异客。", "明月松间照，清泉石上流。", "竹喧归浣女。",
        "行到水穷处，坐看云起时。", "红豆生南国。",
    ], "ww_four")
    ca = "甲乙丙丁戊己庚辛"
    cb = "子丑寅卯辰巳午未"
    _seed_poems(db_file, "诗单甲作者", _book_lines(ca), "book_a")
    _seed_poems(db_file, "诗单乙作者", [f"书诗第{c}句，细雨斜风。" for c in cb], "book_b")
    monkeypatch.setattr(cols, "COLLECTION_DEFS", [
        _book_def("book_a", "诗单甲", "诗单甲作者", ca),
        _book_def("book_b", "诗单乙", "诗单乙作者", cb),
    ])

    _, headers = login(client, "四路订阅")
    for payload in [
        {"kind": "poet", "value": "苏轼"}, {"kind": "poet", "value": "王维"},
        {"kind": "collection", "value": "book_a"}, {"kind": "collection", "value": "book_b"},
    ]:
        client.post("/api/v1/subscriptions", json=payload, headers=headers)

    items = client.get("/api/v1/discover?limit=8&offset=0", headers=headers).json()["items"]
    authors = [it["author"] for it in items]
    assert len(items) == 8
    assert set(authors) == {"苏轼", "王维", "诗单甲作者", "诗单乙作者"}, authors
    assert all(authors.count(a) == 2 for a in set(authors)), f"四路应各占 2 首: {authors}"
    assert len(set(authors[:4])) == 4, f"前四条应分别来自四路订阅: {authors}"


def test_discover_poet_collection_imagery_combined(client, db_file, monkeypatch):
    """v0.95.3：诗人 + 诗单 + 意象三路组合，三类都不被挤掉。"""
    from server import collections as cols

    _seed_poems(db_file, "王维", [
        "大漠孤烟直，长河落日圆。", "西出阳关无故人。", "空山新雨后，天气晚来秋。",
        "独在异乡为异客。", "明月松间照，清泉石上流。", "竹喧归浣女。",
    ], "ww_three")
    chars = "甲乙丙丁戊己庚辛"
    _seed_poems(db_file, "诗单作者", _book_lines(chars), "book_three")
    _seed_poems(db_file, "酒仙", [
        f"举杯邀酒{i}，对影成三人。" for i in range(1, 7)
    ], "jiu_three")
    monkeypatch.setattr(cols, "COLLECTION_DEFS", [
        _book_def("book_three", "三路诗单", "诗单作者", chars),
    ])

    _, headers = login(client, "三路订阅")
    for payload in [
        {"kind": "poet", "value": "王维"},
        {"kind": "collection", "value": "book_three"},
        {"kind": "imagery", "value": "酒"},
    ]:
        client.post("/api/v1/subscriptions", json=payload, headers=headers)

    body = client.get("/api/v1/discover?limit=6&offset=0", headers=headers).json()
    items = body["items"]
    authors = [it["author"] for it in items]
    assert len(items) == 6
    assert set(authors) == {"王维", "诗单作者", "酒仙"}, authors
    assert all(authors.count(a) == 2 for a in set(authors)), f"三路应各占 2 首: {authors}"
    assert {"订阅·三路诗单", "订阅·王维", "意象·酒"} <= set(body["sources"])
