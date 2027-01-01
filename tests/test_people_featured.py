"""首页人物志轮播：自动选段接口（四类穿插、公开性过滤、格式干净）与前端轮播契约。"""
import json
import re

from tests.helpers import login


GOOD_TEXT = "月光洒在江面上像碎银一样晃动，他提着酒壶站在船头大笑，说这一刻天地都是自己的，什么功名富贵不过是过眼云烟罢了。"
PRIV_TEXT = "这段私密内容绝不应该出现在首页轮播里面，它只有作者本人登录以后才能看见，公开访客完全不可见。"
DEL_TEXT = "这篇作品已经被作者删掉放进回收站里了，任何首页轮播或者公开列表都不应该再次展示它的正文内容。"


def test_people_featured_endpoint_and_mix(client, db_file):
    from server.materials import load_material_blocks
    from tests.test_profile_works import _create_work

    _, h1 = login(client, "阿岚")
    pub_id = _create_work(client, h1, title="公开好文", content=GOOD_TEXT).json()["id"]
    _create_work(client, h1, title="私密文", content=PRIV_TEXT, visibility="private")
    del_id = _create_work(client, h1, title="回收站文", content=DEL_TEXT).json()["id"]
    assert client.delete(f"/api/v1/works/{del_id}", headers=h1).status_code == 204

    r = client.get("/api/v1/people/featured")
    assert r.status_code == 200
    data = r.json()
    items = data["items"]
    assert data["total"] == len(items) >= 10

    # 四类齐全，且按 长文→年谱→小说→共建 顺序循环（某类少时按序压缩，仍保持相对次序）
    kinds = [it["kind"] for it in items]
    assert set(kinds) == {"profile", "chronicle", "novel", "work"}
    cycle = ["profile", "chronicle", "novel", "work"]
    positions = [cycle.index(k) for k in kinds]
    assert all(positions[i] != positions[i + 1] for i in range(len(positions) - 1))

    mat_texts = {
        "chronicle": load_material_blocks("chronicle:sushi"),
        "novel": load_material_blocks("novel:xinqiji"),
    }
    work_ids = set()
    for it in items:
        assert it["excerpt"] and len(it["excerpt"]) <= 112
        assert "[[" not in it["excerpt"] and "[[" not in it["heading"]
        assert it["kind_label"] in ("长文", "年谱", "小说", "共建")
        assert "b=" in it["href"]
        if it["kind"] == "profile":
            assert it["href"].startswith(f"#/profile/")
            assert it["block_key"].split(":")[0] in ("intro", "outro") or it["block_key"].startswith("s")
        elif it["kind"] in ("chronicle", "novel"):
            raw = mat_texts[it["kind"]][it["block_key"]]
            cleaned = re.sub(r"\s+", "", raw).lstrip("·•")
            assert cleaned[:10] in re.sub(r"\s+", "", it["text"])
            if it["kind"] == "novel":
                assert "&ch=" in it["href"] and 1 <= it["chapter"] <= 40
        else:
            assert it["href"].startswith(f"#/work/{it['work_id']}?b=")
            work_ids.add(it["work_id"])

    # 只有公开未删作品能入选
    assert work_ids == {pub_id}
    # 同日两次请求顺序稳定
    assert client.get("/api/v1/people/featured").json()["items"] == items


def test_people_featured_frontend_contract(client):
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    home = app[app.index("async function renderHome(myEpoch)"):app.index("function poemCard(item, opt = {})")]
    # 首页改版后轮播暂不在前端展示；组件与后端接口保留备用
    assert "mountPeopleFeatureCarousel" not in home
    assert "peopleFeatureCard()" not in home
    assert "function mountPeopleFeatureCarousel(myEpoch)" in app
    assert "api('/people/featured'" in app
    assert "data-pfeat-dot" in app
    assert "const PFEAT_AUTO_MS = 2 * 60 * 1000" in app and "}, PFEAT_AUTO_MS);" in app
    for event_name in ("pointerdown", "pointermove", "pointerup", "pointercancel"):
        assert f"card.addEventListener('{event_name}'" in app
    assert "manualSwitch(idx + (dx < 0 ? 1 : -1))" in app
    assert "suppressClickUntil" in app and "restartTimer();" in app
    assert "if (pfeatCleanup) { pfeatCleanup(); pfeatCleanup = null; }" in app
    assert ".pfeat-dot{" in styles and ".pfeat-kind{" in styles and ".pfeat-anim{" in styles
    assert ".pfeat{touch-action:pan-y}" in styles

    # 四类正文页都接入了 ?b= 段落深链定位
    assert "async function focusBlockDeepLink(myEpoch)" in app
    for fn_name in ("renderWork", "renderProfile", "renderChronicle", "renderNovel"):
        start = app.index(f"async function {fn_name}(")
        nxt = app.find("\nasync function ", start + 10)
        seg = app[start:nxt if nxt != -1 else len(app)]
        assert "focusBlockDeepLink(myEpoch)" in seg, fn_name
    assert "novelFillTo = (n) => fillTo(" in app
