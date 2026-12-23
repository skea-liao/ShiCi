"""我的诗路 · 成就首页聚合接口测试。"""

from __future__ import annotations

from tests.helpers import create_tree, login


def test_overview_empty_user(client):
    """新用户：成就数全 0，三个列表为空。"""
    user, headers = login(client, "新用户")
    resp = client.get("/api/v1/me/overview", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["stats"] == {"nodes": 0, "trees": 0, "poems": 0}
    assert data["recent"] == []
    assert data["poems"] == []
    assert data["imagery"] == []


def test_overview_requires_auth(client):
    """未登录访问被拒。"""
    assert client.get("/api/v1/me/overview").status_code == 401


def test_overview_aggregates_user_data(client, insert_node):
    """写入节点与树后，成就数 / 最近写的 / 牵涉诗词 / 意象版图都正确聚合。"""
    user, headers = login(client, "鲁镇老廖")
    uid = user["id"]
    tree = create_tree(client, headers)  # 根诗 = 静夜思 (v_test_1)
    tid = tree["id"]

    insert_node(
        "n1", tid, uid,
        created_at="2026-12-18T10:00:00.000000Z",
        anchor_verse_id="v_test_1",
        content="读到李白举头望明月，忽然很想念故乡，有点伤感",
    )
    insert_node(
        "n2", tid, uid,
        created_at="2026-12-19T10:00:00.000000Z",
        anchor_verse_id="v_test_2",
        content="苏轼的词，豪迈又孤独",
    )
    # 删除节点：不计入成就数
    insert_node(
        "n3", tid, uid,
        created_at="2026-12-20T10:00:00.000000Z",
        status="deleted",
        content="这条不该被统计",
    )

    resp = client.get("/api/v1/me/overview", headers=headers)
    assert resp.status_code == 200
    data = resp.json()

    # 成就数：2 个有效节点、1 棵树；两节点都指向同一 poem → 1 首去重诗词
    assert data["stats"]["nodes"] == 2
    assert data["stats"]["trees"] == 1
    assert data["stats"]["poems"] == 1

    # 最近写的：按时间倒序，n2 在前，带树根诗名
    recent = data["recent"]
    assert [x["node_id"] for x in recent] == ["n2", "n1"]
    assert recent[0]["tree_title"] == "静夜思"
    assert recent[0]["tree_id"] == tid

    # 牵涉的诗词：静夜思，带段落供前端一行化
    poems = data["poems"]
    assert len(poems) == 1
    assert poems[0]["title"] == "静夜思"
    assert poems[0]["author"] == "李白"
    assert len(poems[0]["paragraphs"]) >= 1

    # 意象版图：只从我写的正文提取，含作者（李白/苏轼）与意象
    values = {c["value"] for c in data["imagery"]}
    assert "李白" in values
    assert "苏轼" in values
    assert "月" in values or "故乡" in values or "思乡" in values
    # 删除节点的文字没有被提取
    assert "不该被统计" not in values


def test_overview_recent_dedups_branch_pair(client, insert_node):
    """v0.55.0 分枝写作同正文同时刻存两节点（新树主节点 + 原树挂接节点），recent 只显示一次且保留新树主节点。"""
    user, headers = login(client, "分枝用户")
    uid = user["id"]
    old_tree = create_tree(client, headers)
    new_tree = create_tree(client, headers)
    ts = "2026-12-23T02:56:29.889276Z"
    text = "让我想起唐伯虎唐寅，桃花坞里桃花庵，桃花庵下桃花仙。"
    # 原树上的挂接节点（linked_tree_id 指向新树）先插入
    insert_node(
        "n_bridge", old_tree["id"], uid,
        created_at=ts, content=text, linked_tree_id=new_tree["id"], node_type="reference",
    )
    # 新树上的主节点（无 linked_tree_id）后插入
    insert_node("n_main", new_tree["id"], uid, created_at=ts, content=text)

    resp = client.get("/api/v1/me/overview", headers=headers)
    assert resp.status_code == 200
    recent = resp.json()["recent"]
    assert len(recent) == 1
    assert recent[0]["node_id"] == "n_main"
    assert recent[0]["tree_id"] == new_tree["id"]


def test_overview_respects_limits(client, insert_node):
    """分页参数生效。"""
    user, headers = login(client, "限量用户")
    uid = user["id"]
    tree = create_tree(client, headers)
    for i in range(5):
        insert_node(
            f"n{i}", tree["id"], uid,
            created_at=f"2026-12-{10+i:02d}T10:00:00.000000Z",
            content="李白望月思乡",
        )
    resp = client.get(
        "/api/v1/me/overview",
        params={"recent_limit": 2, "poems_limit": 1, "imagery_limit": 3},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["recent"]) == 2
    assert len(data["poems"]) <= 1
    assert len(data["imagery"]) <= 3
    # 成就数仍反映全量，不受展示条数限制
    assert data["stats"]["nodes"] == 5
