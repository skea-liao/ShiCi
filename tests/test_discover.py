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


def test_associate_no_hit_is_empty(client):
    body = client.post("/api/v1/verses/associate", json={"text": "今天天气不错"}).json()
    assert body["items"] == []
