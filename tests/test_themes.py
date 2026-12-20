"""v0.6.0 主题与日榜：离线结算 + 只读接口。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from server.themes import settle_daily
from tests.helpers import create_tree, login, post_node

DATE = "2026-12-12"
VERSION = (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()


def _active_tree(client):
    """建一棵有两条公开回复的树，返回 (tree, owner, replier, headers)。"""
    owner, owner_headers = login(client, "阿岚")
    replier, replier_headers = login(client, "小舟")
    tree = create_tree(client, owner_headers)
    post_node(client, owner_headers, tree["id"], type="note", content="今夜月色")
    post_node(
        client,
        replier_headers,
        tree["id"],
        type="note",
        content="我也在看月亮",
    )
    return tree, owner, replier, owner_headers


def _snapshot(db_file):
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    try:
        return {
            "theme": [
                dict(row)
                for row in conn.execute("SELECT * FROM theme ORDER BY id")
            ],
            "theme_tree": [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM theme_tree ORDER BY theme_id, tree_id"
                )
            ],
            "daily_rank": [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM daily_rank ORDER BY date, rank, theme_id"
                )
            ],
        }
    finally:
        conn.close()


def test_settlement_is_idempotent_and_skips_empty_trees(client, db_file):
    tree, _owner, _replier, headers = _active_tree(client)
    empty_tree = create_tree(client, headers)

    first = settle_daily(db_path=str(db_file), date=DATE)
    snapshot = _snapshot(db_file)
    second = settle_daily(db_path=str(db_file), date=DATE)

    assert first == second
    assert snapshot == _snapshot(db_file)

    # 静夜思首句含「月」「霜」：月下怀人 + 秋意萧瑟，共 2 个主题。
    assert first["themes"] == 2
    assert {row["tree_id"] for row in snapshot["theme_tree"]} == {tree["id"]}
    assert empty_tree["id"] not in {row["tree_id"] for row in snapshot["theme_tree"]}

    themes = snapshot["theme"]
    assert themes and all(theme["status"] == "published" for theme in themes)
    assert all(theme["date"] == DATE for theme in themes)

    ranks = snapshot["daily_rank"]
    assert [row["rank"] for row in ranks] == [1, 2]
    assert all(row["replies"] == 2 for row in ranks)
    assert all(row["participants"] == 2 for row in ranks)
    assert all(row["score"] == 2.0 for row in ranks)
    assert all(row["settled_at"] for row in ranks)


def test_health_settled_date(client, db_file):
    _active_tree(client)
    blank = client.get("/api/v1/health").json()
    assert blank["settled_date"] is None

    settle_daily(db_path=str(db_file), date=DATE)
    body = client.get("/api/v1/health").json()
    assert body["version"] == VERSION
    assert body["settled_date"] == DATE


def test_themes_list_contract_and_cursor_pagination(client, db_file):
    _active_tree(client)
    settle_daily(db_path=str(db_file), date=DATE)

    response = client.get("/api/v1/themes", params={"date": DATE})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date"] == DATE
    assert body["settled_at"]
    assert len(body["items"]) == 2
    assert body["next_cursor"] is None
    item = body["items"][0]
    assert set(item) == {
        "theme_id",
        "name",
        "imagery_tags",
        "replies",
        "participants",
        "score",
    }
    assert isinstance(item["imagery_tags"], list) and item["imagery_tags"]
    scores = [entry["score"] for entry in body["items"]]
    assert scores == sorted(scores, reverse=True)

    seen: list[str] = []
    cursor = None
    while True:
        params = {"date": DATE, "limit": 1}
        if cursor:
            params["cursor"] = cursor
        page = client.get("/api/v1/themes", params=params)
        assert page.status_code == 200, page.text
        data = page.json()
        seen.extend(entry["theme_id"] for entry in data["items"])
        cursor = data["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == 2 and len(set(seen)) == 2


def test_theme_detail_and_not_found(client, db_file):
    tree, _, _, _ = _active_tree(client)
    settle_daily(db_path=str(db_file), date=DATE)

    theme_id = client.get("/api/v1/themes", params={"date": DATE}).json()["items"][0][
        "theme_id"
    ]
    response = client.get(f"/api/v1/themes/{theme_id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["theme_id"] == theme_id
    assert body["status"] == "published"
    assert body["date"] == DATE
    assert len(body["trees"]) == 1
    entry = body["trees"][0]
    assert entry["tree_id"] == tree["id"]
    assert entry["root"]["author"] == "李白"
    assert entry["root"]["title"] == "静夜思"
    assert entry["root"]["content"] == "床前明月光，疑是地上霜。"
    assert entry["public_nodes"] == 2
    assert entry["last_active_at"]
    assert 0 < entry["weight"] <= 1

    missing = client.get("/api/v1/themes/thm_missing")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"


def test_rank_daily_contract_and_cursor_pagination(client, db_file):
    _active_tree(client)
    settle_daily(db_path=str(db_file), date=DATE)

    response = client.get("/api/v1/rank/daily", params={"date": DATE})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date"] == DATE
    assert body["settled_at"]
    assert [entry["rank"] for entry in body["items"]] == [1, 2]
    first = body["items"][0]
    assert set(first) == {"rank", "theme", "replies", "participants", "score"}
    assert set(first["theme"]) == {"id", "name"}
    assert first["replies"] == 2 and first["participants"] == 2
    assert first["score"] == 2.0

    # 缺省 date 取最近结算日。
    latest = client.get("/api/v1/rank/daily").json()
    assert latest["date"] == DATE

    seen: list[int] = []
    cursor = None
    while True:
        params = {"date": DATE, "limit": 1}
        if cursor:
            params["cursor"] = cursor
        page = client.get("/api/v1/rank/daily", params=params)
        assert page.status_code == 200, page.text
        data = page.json()
        seen.extend(entry["rank"] for entry in data["items"])
        cursor = data["next_cursor"]
        if cursor is None:
            break
    assert seen == [1, 2]


def test_themes_and_rank_before_settlement(client):
    themes = client.get("/api/v1/themes")
    assert themes.status_code == 200
    assert themes.json() == {
        "date": None,
        "settled_at": None,
        "items": [],
        "next_cursor": None,
    }

    rank = client.get("/api/v1/rank/daily")
    assert rank.status_code == 200
    assert rank.json() == {
        "date": None,
        "settled_at": None,
        "items": [],
        "next_cursor": None,
    }

    missing = client.get(f"/api/v1/themes/thm_missing")
    assert missing.status_code == 404


def test_theme_failure_paths(client, db_file):
    _active_tree(client)
    settle_daily(db_path=str(db_file), date=DATE)

    bad_date = client.get("/api/v1/themes", params={"date": "2026-13-99"})
    assert bad_date.status_code == 400
    assert bad_date.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_rank_date = client.get("/api/v1/rank/daily", params={"date": "12-12"})
    assert bad_rank_date.status_code == 400
    assert bad_rank_date.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_cursor = client.get(
        "/api/v1/themes", params={"date": DATE, "cursor": "!!!"}
    )
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_rank_cursor = client.get(
        "/api/v1/rank/daily", params={"date": DATE, "cursor": "!!!"}
    )
    assert bad_rank_cursor.status_code == 400
    assert bad_rank_cursor.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_limit = client.get("/api/v1/themes", params={"date": DATE, "limit": 0})
    assert bad_limit.status_code == 400
    assert bad_limit.json()["error"]["code"] == "VALIDATION_ERROR"
