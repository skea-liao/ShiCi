"""诗友圈：策展五题只读、读者三派表态与附写、匿名可读登录可写。"""

from __future__ import annotations

from server import friend_topics as ft
from tests import helpers as th


def test_friend_topics_list_and_detail(client):
    r = client.get("/api/v1/friend-topics")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["title"] == "诗友圈"
    assert len(data["topics"]) == 5
    assert [t["id"] for t in data["topics"]] == ["jiu", "lao", "luodi", "xiangyu", "dushu"]
    jiu = data["topics"][0]
    assert jiu["title"] == "酒，解得了愁吗？"
    assert len(jiu["clash"]) == 2
    assert "曹操" in jiu["who"] and "李白" in jiu["who"]
    assert jiu["note_count"] > 0

    d = client.get("/api/v1/friend-topics/jiu")
    assert d.status_code == 200, d.text
    topic = d.json()
    assert len(topic["poets"]) == 9
    assert topic["poets"][0]["who"] == "曹操"
    assert topic["poets"][0]["poem"][1][1] == 1
    assert len(topic["poets"][1]["notes"]) == 3
    assert topic["my_vote"] == ""
    assert topic["reader_notes"] == []
    assert [v[0] for v in topic["votes"]] == ["yes", "no", "other"]

    assert client.get("/api/v1/friend-topics/not-exist").status_code == 404
    assert client.get("/api/v1/friend-topics/not-exist/notes").status_code == 404


def test_friend_topics_vote_upsert_and_counts(client):
    user, hdr = th.login(client, "表态读者")
    base = client.get("/api/v1/friend-topics/jiu").json()
    base_no = dict((v[0], v[2]) for v in base["votes"])["no"]

    assert client.post("/api/v1/friend-topics/jiu/votes", json={"option": "no"}).status_code == 401
    assert client.post("/api/v1/friend-topics/jiu/votes", json={"option": "nope"}, headers=hdr).status_code == 400

    r = client.post("/api/v1/friend-topics/jiu/votes", json={"option": "no"}, headers=hdr)
    assert r.status_code == 200, r.text
    assert r.json()["my_vote"] == "no"
    counts = dict((v[0], v[2]) for v in r.json()["votes"])
    assert counts["no"] == base_no + 1

    # 一题一票：重复点同一选项不重复加票，改选只挪动一票
    r2 = client.post("/api/v1/friend-topics/jiu/votes", json={"option": "no"}, headers=hdr)
    assert dict((v[0], v[2]) for v in r2.json()["votes"])["no"] == base_no + 1
    r3 = client.post("/api/v1/friend-topics/jiu/votes", json={"option": "yes"}, headers=hdr)
    counts3 = dict((v[0], v[2]) for v in r3.json()["votes"])
    assert r3.json()["my_vote"] == "yes"
    assert counts3["no"] == base_no
    assert counts3["yes"] == base["votes"][0][2] + 1

    # 列表票数同步反映
    listed = client.get("/api/v1/friend-topics", headers=hdr).json()["topics"][0]
    assert listed["my_vote"] == "yes"
    assert dict((v[0], v[2]) for v in listed["votes"]) == counts3
    assert user["nickname"] == "表态读者"


def test_friend_topics_reader_notes(client):
    _, h1 = th.login(client, "甲读者")
    _, h2 = th.login(client, "乙读者")

    assert client.post("/api/v1/friend-topics/lao/notes", json={"body": "先喝杯茶"}, headers=h1).status_code == 201
    assert client.get("/api/v1/friend-topics/lao/notes").status_code == 200
    assert client.post("/api/v1/friend-topics/lao/notes", json={"body": "   "}, headers=h1).status_code == 400
    assert client.post("/api/v1/friend-topics/lao/notes", json={"body": "长" * 301}, headers=h1).status_code == 400
    assert client.post("/api/v1/friend-topics/lao/notes", json={"body": "匿名"}).status_code == 401

    assert client.post("/api/v1/friend-topics/lao/notes", json={"body": "我认老，但不认输"}, headers=h2).status_code == 201
    notes = client.get("/api/v1/friend-topics/lao").json()["reader_notes"]
    assert [n["body"] for n in notes] == ["先喝杯茶", "我认老，但不认输"]
    assert [n["nickname"] for n in notes] == ["甲读者", "乙读者"]
    assert client.get("/api/v1/friend-topics/lao").json()["reader_total"] == 2
    # 另一个话题不受影响
    assert client.get("/api/v1/friend-topics/jiu").json()["reader_notes"] == []


def test_friend_topics_author_index_and_ui_contract(client):
    hits = ft.topics_for_author("白居易")
    assert {h["id"] for h in hits} == {"jiu", "lao"}
    assert ft.topics_for_author("none") == []

    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "path.startsWith('/friend-topics')" in app
    assert "renderFriendTopics(myEpoch)" in app
    assert "renderFriendTopic(" in app
    assert "href=\"#/friend-topics\"" in app
    assert "openPoemSheet({ q, focus: q })" in app
    assert "data-ft-vote" in app and "data-ft-line" in app
    assert "bindDetectBox({ el: form, noteEl: $('#ft-text') })" in app
    assert ".ft-poem p.v{color:var(--accent)" in styles
    assert ".ft-reader-item b{color:var(--co)" in styles
