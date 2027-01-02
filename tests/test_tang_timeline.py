"""唐诗三百年：51 位诗人时间线的编辑数据、接口定位与前端契约。"""

from server import tang_timeline


def test_tang_timeline_editorial_data_is_consistent():
    """四段分期、51 位诗人、每人生卒籍贯定位与代表作俱备，群体标签齐整。"""
    assert tang_timeline.TITLE == "唐诗三百年"
    periods = tang_timeline.PERIODS
    assert [p["id"] for p in periods] == ["early", "high", "mid", "late"]
    assert [p["name"] for p in periods] == ["初唐", "盛唐", "中唐", "晚唐"]
    assert [len(p["poets"]) for p in periods] == [15, 16, 15, 5]

    names = []
    for p in periods:
        assert p["motto"] and p["intro"]
        for poet in p["poets"]:
            names.append(poet["name"])
            for key in ("name", "style", "life", "origin", "note"):
                assert poet[key], (poet["name"], key)
            assert isinstance(poet["born"], int) and poet["born"] > 500, poet["name"]
            works = poet["works"]
            assert 1 <= len(works) <= 5, poet["name"]
            for title, query in works:
                assert title and isinstance(query, str), poet["name"]
    assert len(names) == 51 and len(set(names)) == 51

    groups = {poet["group"] for p in periods for poet in p["poets"] if poet["group"]}
    assert {"初唐四杰", "文章四友", "沈宋", "大历十才子", "韩孟诗派", "小李杜"} <= groups


def test_tang_timeline_api_shape_and_locate(client):
    """接口返回四段按出生排序的诗人；代表作能定位到库内诗篇与首句 verse_id。"""
    resp = client.get("/api/v1/timeline/tang")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["title"] == tang_timeline.TITLE
    assert data["total"] == 51
    periods = data["periods"]
    assert [p["name"] for p in periods] == ["初唐", "盛唐", "中唐", "晚唐"]
    for period in periods:
        borns = [x["born"] for x in period["poets"]]
        assert borns == sorted(borns)
        for poet in period["poets"]:
            for work in poet["works"]:
                assert set(work) == {"title", "verse_id", "poem_id"}

    libai = next(x for p in periods for x in p["poets"] if x["name"] == "李白")
    jingyesi = next(w for w in libai["works"] if w["title"] == "静夜思")
    assert jingyesi["poem_id"] == "p_test_jingyesi"
    assert jingyesi["verse_id"] == "v_test_1"


def test_tang_timeline_page_and_entry_contract(client):
    """读人物页深读之后有入口；时间线页四段横点击，姓名进作者页、代表作点开全诗。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    assert "path === '/timeline/tang'" in app
    assert "async function renderTangTimeline(myEpoch)" in app
    assert "function ttPoetHtml(poet)" in app
    assert "path.startsWith('/timeline/')" in app

    people = app[app.index("async function renderPeople(myEpoch)"):app.index("// 唐诗三百年：")]
    assert '<a class="tt-entry" href="#/timeline/tang">' in people
    assert people.index("${deepHtml}") < people.index('class="tt-entry"') < people.index("读者笔下的人物")

    timeline = app[app.index("async function renderTangTimeline(myEpoch)"):app.index("// 人物主页：")]
    assert "data-tt-tab" in timeline and "tangPeriod = tab.dataset.ttTab" in timeline
    assert "据陈仁福《大唐300年诗人极简史》整理重编" in timeline
    poet_fn = app[app.index("function ttPoetHtml(poet)"):app.index("async function renderTangTimeline(myEpoch)")]
    assert 'href="#/author/${encodeURIComponent(poet.name)}"' in poet_fn
    assert 'data-verse-id="${esc(w.verse_id)}"' in poet_fn
    assert "data-verse-q" in poet_fn

    assert ".tt-entry{" in styles and ".tt-tabs{" in styles
    assert ".tt-poet{" in styles and ".tt-work{" in styles
