"""人物志群像页：处境数据、活法筛选、实时存诗/评论数、深读入口与前端契约。"""

from __future__ import annotations

from collections import Counter

from server import people_guide
from server.materials import MATERIALS
from server.profiles_data import PROFILES
from tests.helpers import create_tree, login, post_node


def test_guide_editorial_data_is_consistent():
    """编辑数据自洽：前 8 位与设计稿一致、处境人物都在名册里、标签与深读素材可追溯。"""
    names = [p["author"] for p in people_guide.GUIDE_PEOPLE]
    assert len(names) == len(set(names))
    assert len(names) >= 100
    assert names[:8] == ["苏轼", "辛弃疾", "陶渊明", "岑参", "李清照", "王勃", "孟浩然", "李煜"]

    chips = people_guide.GUIDE_CHIPS[1:]
    assert len(chips) >= 18
    used = Counter(l for p in people_guide.GUIDE_PEOPLE for l in p["life"])
    for chip in chips:
        assert used[chip] >= 4, (chip, used[chip])
    for p in people_guide.GUIDE_PEOPLE:
        assert p["life"], p["author"]
        assert set(p["life"]) <= set(chips), p["author"]
        for key in ("dynasty", "quote", "oneline"):
            assert p[key], (p["author"], key)

    for scene in people_guide.GUIDE_SCENES:
        assert len(scene["items"]) == 4, scene["id"]
        for item in scene["items"]:
            assert item["author"] in names
            assert item["mood"] and item["quote"]

    prof = people_guide.GUIDE_DEEP_PROFILE
    assert any(p["author"] == prof["author"] for p in PROFILES)
    for mat in people_guide.GUIDE_DEEP_MATERIALS:
        key = f"{mat['kind']}:{mat['slug']}"
        assert key in MATERIALS, key
        assert MATERIALS[key]["profile_author"] == mat["author"]


def test_people_guide_api_shape_and_live_counts(client):
    resp = client.get("/api/v1/people/guide")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert [s["title"] for s in data["scenes"]] == ["被贬之后", "边塞风沙", "乱世之中", "退隐山野"]
    assert data["chips"] == people_guide.GUIDE_CHIPS
    assert len(data["people"]) == len(people_guide.GUIDE_PEOPLE)
    assert [p["author"] for p in data["people"][:8]] == [
        "苏轼", "辛弃疾", "陶渊明", "岑参", "李清照", "王勃", "孟浩然", "李煜",
    ]
    # 处境卡从名册补朝代
    assert data["scenes"][0]["items"][0] == {
        "author": "苏轼", "dynasty": "宋", "quote": "一蓑烟雨任平生", "mood": "旷达",
    }

    by_name = {p["author"]: p for p in data["people"]}
    # 存诗数与作者页同口径：测试库只有李白《静夜思》一首
    assert by_name["李白"]["poem_count"] == 1
    assert by_name["李白"]["comment_count"] == 0
    assert by_name["李白"]["materials"] == []
    assert by_name["苏轼"]["materials"] == ["长文", "年谱"]
    assert by_name["辛弃疾"]["materials"] == ["小说"]

    assert data["deep"]["profile"]["title"] == "苏轼：从眉山到儋州"
    assert [m["kind"] for m in data["deep"]["materials"]] == ["chronicle", "novel"]
    assert data["author_total"] >= 1


def test_people_guide_comment_count_follows_board(client):
    """评论数复用人物板口径：新公开评论后 /people/guide 的计数同步变化。"""
    _, headers = login(client, "阿岚")
    tree = create_tree(client, headers, verse="v_test_1")
    resp = post_node(client, headers, tree["id"], type="note", content="李白这首诗，月色真好。")
    assert resp.status_code == 201, resp.text

    data = client.get("/api/v1/people/guide").json()
    li = next(p for p in data["people"] if p["author"] == "李白")
    assert li["comment_count"] == 1


def test_people_life_api_lists_all_tagged_people(client):
    """活法标签页接口：返回该标签下的全部人物；「全部」返回整份名册；未知标签 404。"""
    resp = client.get("/api/v1/people/life/%E8%A2%AB%E8%B4%AC")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["tag"] == "被贬"
    expected = [p["author"] for p in people_guide.GUIDE_PEOPLE if "被贬" in p["life"]]
    assert data["total"] == len(expected) == len(data["people"])
    assert [p["author"] for p in data["people"]] == expected
    assert all("被贬" in p["life"] for p in data["people"])
    assert data["chips"] == people_guide.GUIDE_CHIPS
    assert set(data["people"][0]) >= {"author", "dynasty", "life", "quote", "oneline", "poem_count", "comment_count", "materials"}

    all_resp = client.get("/api/v1/people/life/%E5%85%A8%E9%83%A8")
    assert all_resp.status_code == 200, all_resp.text
    all_data = all_resp.json()
    assert all_data["tag"] == "全部"
    assert all_data["total"] == len(people_guide.GUIDE_PEOPLE)
    assert len(all_data["people"]) == len(people_guide.GUIDE_PEOPLE)

    missing = client.get("/api/v1/people/life/%E4%B8%8D%E5%AD%98%E5%9C%A8")
    assert missing.status_code == 404


def test_people_random_returns_author_from_library(client):
    resp = client.get("/api/v1/people/random")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    # 测试库只有李白符合规范姓名（测试作者带数字被过滤），且不在策展名单时兜底仍可返回
    assert data == {"author": "李白", "dynasty": "唐"}


def test_people_guide_frontend_contract(client):
    app = client.get("/app/app.js").text
    css = client.get("/app/styles.css").text
    people = app[app.index("async function renderPeople("):app.index("// 人物主页：")]
    for token in (
        "/people/guide", "同一处境，不同回答", "按活法看人物", "遇见一位陌生诗人",
        "/people/random", "深读人物", "读者笔下的人物",
        "pg-scene-rail", "pg-rail-dots", "pg-people-grid", "guidePersonCard",
        "pg-deep-card", "pg-work-card", "data-pg-life", "data-pg-shuffle",
        "data-pg-wander", "data-work-upload", "shuffledCopy", "pg-sea-link",
        "let seenAuthors = new Set();", "scrollIntoView({ inline: 'center'",
        "renderLifeTag", "/people/life/",
    ):
        assert token in people, token
    card = app[app.index("function guidePersonCard("):app.index("async function renderPeople(")]
    for token in (
        'class="pg-person-card"', 'href="#/library?q=${encodeURIComponent(author)}"',
        'data-verse-q="${esc(quote)}"', 'data-focus="${esc(quote)}"', "data-pg-tag=",
    ):
        assert token in card, token
    # 人物卡：点人进搜索该人的作者页、点诗句看全诗、点标签进活法标签页
    assert "data-pg-tag" in app and "path.startsWith('/people/life/')" in app
    assert "await renderLifeTag(" in app
    route = app[app.index("async function route("):app.index("async function renderHome(")]
    assert "path.startsWith('/people/life/')" in route
    # 旧的「一行一人 + 顶部共建大模块」已退出人物志群像页
    assert "PEOPLE_ROSTER.map" not in people
    assert 'class="prow"' not in people
    assert "gm-module" not in people
    for token in (
        ".pg-scene-card{", ".pg-scene-list li a{", ".pg-people-grid{",
        ".pg-person-card{", ".pg-deep-card{", ".pg-deep-mini.novel{",
        ".pg-work-card{", ".pg-work-cta{", ".pg-sea-link{",
        ".pg-life-chips{", "mask-image:linear-gradient",
    ):
        assert token in css, token
    # 新手引导第三页聚光目标跟随新群像页
    assert "{ sel: '.pg-person-card', pad: 5, radius: 12 }" in app
