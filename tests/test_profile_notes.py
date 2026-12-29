"""人物长文共建批注：划选锚定、只追加、不碰策展正文、打通共读池。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from server import profile_notes as notes_mod
from server.errors import ApiError
from server.profiles import load_profile, validate_profiles
from server.profiles_data import PROFILES
from tests.helpers import login

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "poetry.db"


def _sushi_block(display: str) -> tuple[str, int, int]:
    """在苏轼正文里找一段含该句的 (block_key, start, end)，用于测试锚点。"""
    blocks = notes_mod.block_map("sushi")
    for key, text in blocks.items():
        idx = text.find(display)
        if idx >= 0:
            return key, idx, idx + len(display)
    raise AssertionError(f"正文里找不到：{display}")


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_block_map_covers_prose_without_marks():
    """段落 key 与显示文本一一对应，且不含 [[...]] 标记。"""
    blocks = notes_mod.block_map("sushi")
    assert "intro:0" in blocks and "outro:0" in blocks
    assert len(blocks) >= 20
    for key, text in blocks.items():
        assert "[[" not in text and "]]" not in text, key
        assert text.strip(), key


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_anchor_resolve_and_quote_relocation():
    """选中原文精确命中；正文微调致偏移漂移时按 quote 重新定位兜底。"""
    blocks = notes_mod.block_map("sushi")
    key, s, e = _sushi_block("乌台")
    display = blocks[key]
    # 偏移漂移很大，仍靠 quote 定位回正确句子
    rs, re, q = notes_mod._resolve_anchor(display, 0, 4, "乌台")
    assert display[rs:re] == "乌台" == q
    assert rs == s
    # 伪造不存在的原文被拒
    with pytest.raises(Exception):
        notes_mod._resolve_anchor(display, 0, 4, "这句根本不在苏轼长文里")


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_profile_note_roundtrip_and_detect(db_file, client):
    """追加想法：锚点可溯源、识别诗句挂链、汇总与上标、作者可删、正文不受影响。"""
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    before = validate_profiles(conn)
    conn.close()

    u1, h1 = login(client, "阿岚")
    u2, h2 = login(client, "老廖")
    key, s, e = _sushi_block("表中带了几句牢骚")
    quote = "表中带了几句牢骚"

    # 未登录不能写
    anon = client.post(
        "/api/v1/profiles/苏轼/notes",
        json={"block_key": key, "start": s, "end": e, "quote": quote, "content": "匿名想法"},
    )
    assert anon.status_code in (401, 403)

    # 想法里提到诗句，走 detect 识别挂链（夹具库里有《静夜思》）
    body = {
        "block_key": key, "start": s, "end": e, "quote": quote,
        "content": "读到这里想起床前明月光疑是地上霜，他与弟弟的牵挂更沉。",
    }
    r1 = client.post("/api/v1/profiles/苏轼/notes", json=body, headers=h1)
    assert r1.status_code == 201, r1.text
    n1 = r1.json()
    assert n1["start"] == s and n1["end"] == e and n1["quote"] == quote
    assert n1["verse_links"], "应识别出诗句"
    anchor = n1["anchor_key"]

    r2 = client.post("/api/v1/profiles/苏轼/notes", json=body, headers=h2)
    assert r2.status_code == 201
    assert r2.json()["anchor_key"] == anchor

    # 锚点汇总给正文就地渲染：这一句 2 条
    anchors = client.get("/api/v1/profiles/苏轼/notes").json()
    mine = [a for a in anchors["anchors"] if a["anchor_key"] == anchor]
    assert len(mine) == 1 and mine[0]["count"] == 2
    assert anchors["total"] == 2

    # 详情列出两条，含作者；匿名读时 mine 全为 False，带 token 读时只标自己的
    detail = client.get(f"/api/v1/profiles/苏轼/notes/{anchor}").json()
    assert detail["anchor"]["quote"] == quote
    assert {it["author"]["nickname"] for it in detail["items"]} == {"阿岚", "老廖"}
    assert all(not it["mine"] for it in detail["items"])
    mine_detail = client.get(f"/api/v1/profiles/苏轼/notes/{anchor}", headers=h1).json()
    assert [it["mine"] for it in mine_detail["items"]] == [True, False]

    # 共读池：想法里识别到的诗，汇总进 /readings
    readings = client.get("/api/v1/readings", params={"poem_id": "p_test_jingyesi"}).json()
    assert any(it.get("source") == "profile" and it["content"] == body["content"] for it in readings["items"])

    # 他人不能删；作者可删自己那条
    assert client.delete(
        f"/api/v1/profiles/苏轼/notes/{n1['id']}", headers=h2
    ).status_code in (401, 403)
    assert client.delete(
        f"/api/v1/profiles/苏轼/notes/{n1['id']}", headers=h1
    ).status_code == 204
    detail2 = client.get(f"/api/v1/profiles/苏轼/notes/{anchor}").json()
    assert len(detail2["items"]) == 1

    # 策展正文校验不受影响
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    assert validate_profiles(conn) == before
    conn.close()


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_load_profile_carries_note_anchors(db_file, client):
    """长文接口附带批注锚点汇总与段落 key，供前端一次渲染。"""
    _, h = login(client, "阿岚")
    key, s, e = _sushi_block("乌台")
    client.post(
        "/api/v1/profiles/苏轼/notes",
        json={"block_key": key, "start": s, "end": e, "quote": "乌台", "content": "这一段最有张力"},
        headers=h,
    )
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    data = load_profile(conn, "苏轼")
    conn.close()
    assert any(a["quote"] == "乌台" for a in data["note_anchors"])
    p_blocks = [b for sec in data["sections"] for b in sec["blocks"] if b["t"] == "p"]
    assert all(b.get("block_key") for b in p_blocks)


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_profile_note_reject_bad_anchor(client):
    """非法段落 key、越界偏移、伪造 quote 一律拒绝。"""
    _, h = login(client, "阿岚")
    key, s, e = _sushi_block("乌台")
    for body in (
        {"block_key": "bad:99", "start": 0, "end": 4, "quote": "乌台", "content": "x"},
        {"block_key": key, "start": 9999, "end": 10000, "quote": "乌台", "content": "x"},
        {"block_key": key, "start": 0, "end": 4, "quote": "库外伪造句", "content": "x"},
    ):
        r = client.post("/api/v1/profiles/苏轼/notes", json=body, headers=h)
        assert r.status_code == 400, (body, r.text)


def test_web_profile_note_contract(client):
    """前端：划选浮钮、就地极淡虚线、极小上标、批注弹层。"""
    app = client.get("/app/app.js").text
    css = client.get("/app/styles.css").text
    assert "bindProfileSelection" in app and "pf-sel-pop" in app
    assert "data-ann-key=" in app and "openProfileNoteSheet" in app
    assert "`${baseUrl()}/${encodeURIComponent(currentKey)}`" in app
    # 四类资料（长文 / 共建作品 / 年谱 / 小说）统一划选评论规格
    for token in (
        "openMaterialNoteSheet", "annotateMaterialBlocks", "MATERIAL_KEY",
        "/materials/${encodeURIComponent(targetId)}/notes",
        "scope === 'material'", "materialTextNodes", "materialRangeFor",
        "✎ 写评论", "[data-pf-block]",
        "MATERIAL_KEY.chronicle", "MATERIAL_KEY.novel",
        "annotateMaterialBlocks($('.chronicle-doc', body)",
        "initNovelPaging(myEpoch, slug, material)", "unannotateMaterialBlocks",
    ):
        assert token in app, token
    assert "[data-pf-block]{-webkit-user-select:none" in css
    assert "这条评论已经不在了" not in app  # 新写评论时不该提示「评论已不在」
    assert ".pf-annot{" in css and ".pf-annot-n{" in css
    assert "dotted" in css
    # 划选偏移/引用要剔除渲染注入的上标数字，否则已有批注的段落锚点会整体后移
    assert "visibleText" in app and "pf-annot-n" in app
    # 点批注里的人名应只跳作者页，不要再冒泡去开批注弹层
    assert "if (person) { navigate(`/author/${encodeURIComponent(person.dataset.profilePerson)}`); return; }" in app
    # v0.76.1：手机端长按走自建按句锚定，禁用原生选词/callout 与右键菜单，避免系统菜单盖住浮钮
    for token in ("touchstart", "caretRangeFromPoint", "sentenceOf", "pf-hold-hl", "contextmenu", "suppressClick"):
        assert token in app, token
    assert "@media (hover: none) and (pointer: coarse)" in css
    assert "-webkit-touch-callout:none" in css and "user-select:none" in css
    assert ".pf-hold-hl{" in css


def test_mobile_selection_drag_adjusts_by_character(client):
    """手机端划线：长按后按住直接逐字滑动扩选（可跨段），松手后两端竖条可再逐字微调。"""
    app = client.get("/app/app.js").text
    css = client.get("/app/styles.css").text
    body = app[app.index("function bindTextSelection"):app.index("function bindProfileSelection")]
    # 拖柄容器、两根竖条、跨段选区模型、逐字拖动与长按直滑
    for token in (
        "pf-sel-popbar", "pf-sel-handles", "pf-sel-handle", "handleL", "handleR", "mkHandle",
        "sentenceSpans", "buildBlocks", "selQuote", "rangeAcross", "rangeInBlock",
        "locateChar", "pickDragSide", "startDrag", "onDragMove", "beginDrag",
        "applySel", "MAX_SEL_CHARS = 500", "setPointerCapture",
        "updateHoldDrag", "nearHandle", "state.holding",
    ):
        assert token in app, token
    # 旧的「＋/− 前句后句」按钮、按句吸附拖动与单段限制均已移除
    for gone in (
        "pf-sel-ext", "syncExt", "stepSel", "'＋ 前句'", "'− 前句'", "'＋ 后句'", "'− 后句'",
        "buildCharRects", "nearestCharIdx", "sel.spans.findIndex", "sel.from", "sel.to",
        "pStart !== pEnd",
    ):
        assert gone not in body, gone
    # 选区由起止块与段内偏移维护，可跨段（end_block_key 仅在跨段时有值）
    assert "blocks, si: bi, so: s, ei: bi, eo: e," in body
    assert "anchorBi: bi, anchorCi: off, anchorSpan: [s, e]," in body
    assert "end_block_key: sel.ei > sel.si ? blocks[sel.ei].key : ''," in body
    assert "end_block_key: si === ei ? '' : blocks[ei].key," in body
    assert "let ni = hit.bi, no = hit.ci;" in body
    assert "let ni = hit.bi, no = Math.min(hit.ci + 1, blocks[hit.bi].text.length);" in body
    assert "if (quote.length > MAX_SEL_CHARS)" in body
    # 长按后不抬手直接滑动扩选：touchmove 为非 passive 监听，阻止滚动并交给 updateHoldDrag
    assert "if (state.holding) {" in body
    assert "if (e.cancelable) e.preventDefault();" in body
    assert "updateHoldDrag(e.touches[0].clientX, e.touches[0].clientY);" in body
    assert "}, { passive: false });" in body
    # 防掉：拖柄附近容差内不清选区而是直接开始拖动；拖动/拖选进行中不清选区
    assert "if (state.drag || state.holding) return;" in body
    assert "if (state.sel && nearHandle(e.clientX, e.clientY)) {" in body
    assert "beginDrag(pickDragSide(e, 'left'), e);" in body
    assert "if (e.touches.length === 1 && state.sel && nearHandle(e.touches[0].clientX, e.touches[0].clientY)) return;" in body
    # 指针捕获丢失时 document 级 pointermove 兜底；滚动/缩放后清几何缓存
    assert "document.addEventListener('pointermove', (e) => {" in body
    assert "document.addEventListener('pointerup', () => { if (state.drag) endDrag(); });" in body
    assert "resetGeo();" in body
    # 跨段高亮逐块铺矩形，不把段间标题/诗卡涂上；浮条跟随选区首行
    assert "for (let i = sel.si; i <= sel.ei; i++) {" in body
    assert "const firstHl = state.sel ? hlBox.children[0] : null;" in body
    # 桌面划选允许跨段：起止块都合法即可
    assert "const si = blocks.findIndex((b) => b.el === pStart);" in body
    assert "const ei = blocks.findIndex((b) => b.el === pEnd);" in body
    assert "if (!pStart || !pEnd || !viewEl.contains(pStart) || !viewEl.contains(pEnd)) { hide(); return; }" in body
    # 字数上限 500（跨段 quote 含段间换行），与后端 quote 上限对齐
    assert "quote.length < 2 || quote.length > MAX_SEL_CHARS" in body
    assert "range.surroundContents(span)" not in body
    # 样式：竖条加宽到 36px 并上下各多 12px 命中区，细线与圆点仍贴行
    assert "width:36px;margin-left:-18px;" in css
    assert "top:12px;bottom:12px" in css
    for token in (".pf-sel-popbar{", ".pf-sel-pop{", ".pf-sel-hls{", ".pf-sel-handles{",
                  ".pf-sel-handle{", ".pf-sel-handle::before", ".pf-sel-handle::after", "body.pf-sel-dragging"):
        assert token in css, token


def test_cross_block_anchor_contract(client):
    """跨段划线：end_block_key 前后端透传、跨段锚点按段展开、上标只挂起始段、非法跨段拒绝。"""
    app = client.get("/app/app.js").text
    # 前端：跨段展开、三处渲染接入、提交 body 透传、上标只在起始段
    for token in (
        "function expandAnchorSegments(", "function prosePlain(",
        "const ek = a.end_block_key || '';", "sup: i === i0",
        "data.note_anchors || [], profileOrder", "work.note_anchors || [], paragraphs.map((p) => p.block_key)",
        "expandAnchorSegments(anchors || [], Object.keys(blocks)",
        "end_block_key: currentAnchor.end_block_key || '',",
        "if (a.end === e && a.sup !== false) {", "if (a.sup === false) continue;",
    ):
        assert token in app, token
    assert app.count("if (a.end === e && a.sup !== false) {") == 2
    # 后端：表结构、字段模型、校验与查询
    root = Path(__file__).resolve().parent.parent
    db_src = (root / "server" / "db.py").read_text(encoding="utf-8")
    notes_src = (root / "server" / "profile_notes.py").read_text(encoding="utf-8")
    main_src = (root / "server" / "main.py").read_text(encoding="utf-8")
    assert "end_block_key TEXT NOT NULL DEFAULT ''" in db_src
    assert '"end_block_key"' in db_src
    assert "def _resolve_span(" in notes_src and "def _resolve_span(" in notes_src
    assert "end_block_key: str = Field(default=\"\", max_length=40)" in main_src
    # 同段算法保持旧口径（不把 end_block_key 纳入哈希）
    assert "if end_block_key:" in notes_src
    assert "end_block_key=row[\"end_block_key\"]" not in notes_src
    # 跨段 quote 是各段选中文本以换行连接
    assert 'q0 = "\\n".join(p for p in parts if p)' in notes_src


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_punct_tolerant_anchor_maps_to_real_range():
    """引号/标点差异走去标点兜底时，仍落在原句真实区间，不退化成整段。"""
    blocks = notes_mod.block_map("sushi")
    key, s, e = _sushi_block("表中带了几句牢骚")
    display = blocks[key]
    rs, re_, q = notes_mod._resolve_anchor(display, s, e, "「表中带了几句牢骚」")
    assert (rs, re_) == (s, e)
    assert q == display[s:e] == "表中带了几句牢骚"
    assert (rs, re_) != (0, len(display))
    with pytest.raises(ApiError):
        notes_mod._resolve_anchor(display, s, e, "这段文字根本不在段落里")


@pytest.mark.skipif(not REAL_DB.exists(), reason="真实诗词库不在本地")
def test_note_persists_anchor_key_and_scoped_delete(db_file, client):
    """anchor_key 落列；删除按人物路径隔离，换别的作者路径删不动。"""
    u, h = login(client, "阿岚")
    key, s, e = _sushi_block("乌台")
    created = client.post(
        "/api/v1/profiles/苏轼/notes",
        json={"block_key": key, "start": s, "end": e, "quote": "乌台", "content": "底下的伏笔"},
        headers=h,
    ).json()
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT anchor_key FROM profile_note WHERE id = ?", (created["id"],)
    ).fetchone()
    assert row["anchor_key"] == created["anchor_key"]

    # URL 里的作者与批注所属长文不一致：404，批注仍在
    assert client.delete(
        "/api/v1/profiles/李白/notes/" + created["id"], headers=h
    ).status_code == 404
    assert conn.execute(
        "SELECT 1 FROM profile_note WHERE id = ?", (created["id"],)
    ).fetchone() is not None

    # 函数层同样按 profile_id 拦住，不依赖路由是否提前校验
    with pytest.raises(ApiError):
        notes_mod.delete_note(conn, created["id"], u["id"], profile_id="other")
    conn.close()

    assert client.delete(
        "/api/v1/profiles/苏轼/notes/" + created["id"], headers=h
    ).status_code == 204
