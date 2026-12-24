"""内容线索（自生长索引）：提取、归一、误报抑制、API 与树节点附带。"""

from __future__ import annotations

from server.clues import build_context, extract_clues


def _values(text, ctx):
    return [item["value"] for item in extract_clues(text, ctx)]


def test_extract_author_and_imagery(db_file):
    """用户写下的作者与意象都应成为线索。"""
    ctx = build_context(str(db_file))
    items = extract_clues("读到李白的明月，忽然懂了", ctx)
    values = [x["value"] for x in items]
    assert "李白" in values
    assert "月" in values
    assert all(x["kind"] in ("dynasty", "author", "imagery") for x in items)


def test_extract_dynasty_from_compound(db_file):
    """复合朝代词（盛唐/南宋）归一到库内朝代值。"""
    ctx = build_context(str(db_file))
    assert "唐" in _values("盛唐的边塞诗", ctx)
    assert "唐" in _values("唐诗真美", ctx)


def test_single_dynasty_no_false_positive(db_file):
    """单字朝代需语境：明白/明天/李清照 不应误报成朝代「明/清」。"""
    ctx = build_context(str(db_file))
    assert "明" not in _values("今天天气明白，明天再说", ctx)
    assert "清" not in _values("李清照的词", ctx)


def test_imagery_normalized_and_deduped(db_file):
    """近义归一：明月/月光都归到「月」，且不重复。"""
    ctx = build_context(str(db_file))
    values = _values("明月几时有，月光洒满地", ctx)
    assert values.count("月") == 1


def test_all_clues_extracted_without_limit(db_file):
    """v0.65.1：关键词提取不设数量上限，命中即收、有多少提取多少。"""
    ctx = build_context(str(db_file))
    items = extract_clues("李白杜甫白居易王维苏轼辛弃疾都写月亮和酒与边塞与相思", ctx)
    values = [x["value"] for x in items]
    for author in ("李白", "杜甫", "白居易", "王维", "苏轼", "辛弃疾"):
        assert author in values
    for image in ("月", "酒", "边塞", "相思"):
        assert image in values
    assert len(values) == len(set(values)), "同值线索只保留一次"


def test_multiple_authors_in_order_not_dropped_by_length(db_file):
    """v0.65.0：一条评论里点名的多位诗人按出现先后全部识别，
    不再因三字名（王之涣/刘禹锡）排在二字名（杜甫/王维）前而被挤掉。"""
    ctx = build_context(str(db_file))
    text = (
        "有杜甫的望岳，会当凌绝顶；有王维的，遥知兄弟登高处；"
        "还有王之涣的，欲穷千里目；又想起刘禹锡的陋室铭。"
    )
    values = [x["value"] for x in extract_clues(text, ctx)]
    assert values[:4] == ["杜甫", "王维", "王之涣", "刘禹锡"]


def test_empty_text(db_file):
    ctx = build_context(str(db_file))
    assert extract_clues("", ctx) == []
    assert extract_clues("   ", ctx) == []


def test_extract_endpoint(client):
    """预览端点匿名可用，返回 items。"""
    resp = client.post("/api/v1/clues/extract", json={"text": "苏轼的中秋月亮"})
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body["items"], list)
    assert body["items"]


def test_extract_endpoint_validation(client):
    # 项目把请求校验错误统一映射为 400 VALIDATION_ERROR
    resp = client.post("/api/v1/clues/extract", json={"text": ""})
    assert resp.status_code == 400


def test_imagery_index_endpoint(client):
    """意象索引页复用名篇结构，item 带 paragraphs 供前端合句。"""
    resp = client.get("/api/v1/clues/imagery/%E6%9C%88?limit=3")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kind"] == "imagery"
    assert isinstance(body["items"], list)
    if body["items"]:
        assert "paragraphs" in body["items"][0]
        assert body["items"][0].get("author")  # 意象卡要把作者和诗名一起显示


def test_clue_index_dedupes_traditional_variants(client):
    """意象索引按 fold_key 繁简归一去重，避免同一首诗繁简双版本重复展示。"""
    app_js = client.get("/app/app.js").text  # 确认前端仍转简展示（重复的根因）
    assert "disp(" in app_js
    # 后端 clue_overview 源码：用 fold_key 对诗文开头去重
    import inspect
    from server import clues
    src = inspect.getsource(clues.clue_overview)
    assert "fold_key" in src
    assert "seen_open" in src


def test_bad_kind_rejected(client):
    assert client.get("/api/v1/clues/bogus/x").status_code == 400


def test_node_serialization_carries_clues(client):
    """接力节点序列化时附带 clues，供树卡直接渲染。"""
    from tests.helpers import create_tree, login, post_node

    _, headers = login(client, "线索用户")
    tree = create_tree(client, headers)
    resp = post_node(client, headers, tree["id"], type="note", content="李白笔下的明月总是动人")
    assert resp.status_code == 201, resp.text
    clues = resp.json()["node"].get("clues")
    assert isinstance(clues, list)
    values = [c["value"] for c in clues]
    assert "李白" in values
    assert "月" in values
