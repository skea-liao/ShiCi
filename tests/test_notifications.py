"""v0.42.0 通知测试：接力提醒树主、回复提醒被回复者、去重与已读。"""

from __future__ import annotations

from tests.helpers import create_tree, login, post_node


def list_notifs(client, headers):
    response = client.get("/api/v1/notifications", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_reply_notifies_tree_owner(client):
    owner, owner_h = login(client, "树主")
    visitor, visitor_h = login(client, "访客")
    tree = create_tree(client, owner_h)

    # 访客在树主的树上接力 → 树主收到 tree_reply
    resp = post_node(client, visitor_h, tree["id"], type="note", content="我来接一句")
    assert resp.status_code == 201
    node_id = resp.json()["node"]["id"]

    owner_notifs = list_notifs(client, owner_h)
    assert owner_notifs["unread_count"] == 1
    item = owner_notifs["items"][0]
    assert item["kind"] == "tree_reply"
    assert item["actor"]["nickname"] == "访客"
    assert item["node_id"] == node_id
    assert item["tree_id"] == tree["id"]
    assert item["is_read"] is False
    assert item["view"] == "owner"  # 树主进树主视图可定位全部节点

    # 访客自己不该收到通知
    assert list_notifs(client, visitor_h)["unread_count"] == 0


def test_direct_reply_notifies_parent_author(client):
    owner, owner_h = login(client, "树主")
    first, first_h = login(client, "甲")
    second, second_h = login(client, "乙")
    tree = create_tree(client, owner_h)

    # 甲在树上写第一条
    parent = post_node(client, first_h, tree["id"], type="note", content="甲的第一句").json()["node"]
    list_notifs(client, owner_h)  # 触发一次，稍后核对计数

    # 乙回复甲的节点 → 甲收到 node_reply；树主因这次接力再收到一条 tree_reply
    post_node(client, second_h, tree["id"], type="note", content="乙回应甲", parent_id=parent["id"])

    first_notifs = list_notifs(client, first_h)
    assert first_notifs["unread_count"] == 1
    item = first_notifs["items"][0]
    assert item["kind"] == "node_reply"
    assert item["actor"]["nickname"] == "乙"
    assert item["view"] == "public"  # 非树主进公共视图定位


def test_self_reply_no_notification(client):
    owner, owner_h = login(client, "树主")
    tree = create_tree(client, owner_h)
    parent = post_node(client, owner_h, tree["id"], type="note", content="自己的节点").json()["node"]
    post_node(client, owner_h, tree["id"], type="note", content="自己回自己", parent_id=parent["id"])
    # 自己的树、自己的节点，全程无通知
    assert list_notifs(client, owner_h)["unread_count"] == 0
    assert list_notifs(client, owner_h)["items"] == []


def test_owner_is_parent_gets_single_notification(client):
    """树主本人被回复时只收一条 node_reply，不与 tree_reply 重复。"""
    owner, owner_h = login(client, "树主")
    visitor, visitor_h = login(client, "访客")
    tree = create_tree(client, owner_h)
    parent = post_node(client, owner_h, tree["id"], type="note", content="树主节点").json()["node"]

    post_node(client, visitor_h, tree["id"], type="note", content="回应树主", parent_id=parent["id"])

    notifs = list_notifs(client, owner_h)
    assert notifs["unread_count"] == 1
    assert notifs["items"][0]["kind"] == "node_reply"


def test_mark_read_and_unread_count(client):
    owner, owner_h = login(client, "树主")
    visitor, visitor_h = login(client, "访客")
    tree = create_tree(client, owner_h)
    post_node(client, visitor_h, tree["id"], type="note", content="第一句")
    post_node(client, visitor_h, tree["id"], type="note", content="第二句")

    unread = client.get("/api/v1/notifications/unread-count", headers=owner_h)
    assert unread.status_code == 200
    assert unread.json()["count"] == 2

    # 只标记一条已读
    items = list_notifs(client, owner_h)["items"]
    one_id = items[0]["id"]
    resp = client.post("/api/v1/notifications/read", json={"ids": [one_id]}, headers=owner_h)
    assert resp.status_code == 200
    assert resp.json()["unread_count"] == 1

    # 全部已读
    resp = client.post("/api/v1/notifications/read", json={"all": True}, headers=owner_h)
    assert resp.status_code == 200
    assert resp.json()["unread_count"] == 0
    assert all(item["is_read"] for item in list_notifs(client, owner_h)["items"])


def test_notifications_require_login(client):
    assert client.get("/api/v1/notifications").status_code == 401
    assert client.get("/api/v1/notifications/unread-count").status_code == 401
