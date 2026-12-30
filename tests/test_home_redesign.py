"""首页改版（v0.101）：查诗词 / 写想法 / 读人物三块、我的诗路 tab 与「接着读」。"""

from __future__ import annotations


def _fn_slice(app: str, start_marker: str, end_marker: str) -> str:
    start = app.index(start_marker)
    end = app.index(end_marker, start + len(start_marker))
    return app[start:end]


def test_home_three_blocks_frontend_contract(client):
    """首页三块结构、接口与样式；顶栏搜索在首页隐藏；旧轮播保留但不挂首页。"""
    app = client.get("/app/app.js").text
    html = client.get("/app/").text
    styles = client.get("/app/styles.css").text

    # 底栏中间入口改名「首页」，人物志 tab 保持不变
    assert 'href="#/" data-tab="home"' in html
    assert "<span>首页</span>" in html and "<span>灵感</span>" not in html
    assert 'data-tab="people"' in html

    home = _fn_slice(app, "async function renderHome(myEpoch)", "async function renderMyPath(")
    # 三块卡片：查诗词 / 写想法 / 读人物
    assert 'id="home-search-box"' in home
    assert 'id="home-write-box"' in home
    assert 'id="home-people-box"' in home
    # ① 查诗词：首页直接输入，复用诗库检索路由
    assert 'id="home-q"' in home and 'id="home-search-go"' in home
    assert "HOME_HOT_WORDS = ['明月', '相思', '苏轼', '如梦令', '长江', '李白', '春风', '江南']" in app
    assert "const HOME_HOT_BATCH = 8;" in app
    assert 'id="home-hot-box"' in home
    assert '<span class="hot-lead">热搜</span>' in home
    assert "api(`/search/hot?limit=${HOME_HOT_BATCH}`, { token: '' })" in home
    assert 'data-home-hot="${esc(w)}"' in home
    assert "navigate(`/library?q=${encodeURIComponent(q)}`)" in home
    assert "globalQ.value = q;" in home
    # ② 写想法：停笔自动匹配诗句，写下来带着文本与预匹配诗句开写作弹层
    assert 'id="home-write-input"' in home and 'id="home-write-match"' in home
    assert "api('/verses/associate', { method: 'POST', body: { text, limit: 3 } })" in home
    assert "setTimeout(() => fetchHomeMatch(text), 420)" in home
    assert "presetText: text," in home and "presetVerse: item," in home
    assert "presetSuggestions: fresh ? homeMatch.items : []" in home
    # v0.102.0：匹配条按来源区分文案，无命中为「推荐」且不默认选中（点选才挂）
    assert "const homeMatchTag = (it) =>" in home and "homeMatchStrong" in home
    assert "return '推荐';" in home and "return '识别到诗句';" in home
    assert "selected: homeMatchStrong(items[0])" in home
    assert '<span class="wm-pick">' in home and 'data-wm-cycle' in home
    # v0.102.1：匹配条诗句不再单行截断，整句独占下一行并允许换行完整展示
    assert ".write-match{display:flex;flex-wrap:wrap;" in styles
    assert ".write-match .wm-line{color:var(--accent);order:5;flex:0 0 100%;white-space:normal;" in styles
    # ③ 读人物：综合排序接口、12 人一屏（3 列 4 行）、换一批 / 接着读、卡片只有人名与评论数
    assert "HOME_PEOPLE_BATCH = 12" in app
    assert "api('/people/board', { token: '' })" in home
    assert "data-people-shuffle" in home and "data-people-resume" in home
    assert 'id="home-people-grid" data-people-grid' in home
    # 换一批：首屏固定为综合排名前 12，每次回首页都重新拉取并重置；
    # 本页内换一批从没看过的人里随机抽，不落本地存储
    assert "shici.people.roll" not in app
    assert "readPeopleRoll" not in app and "writePeopleRoll" not in app
    assert "function shuffledCopy(list)" in app
    assert "const unseen = homePeople.filter((p) => !homeSeen.has(p.author));" in home
    assert "let picked = shuffledCopy(unseen).slice(0, HOME_PEOPLE_BATCH);" in home
    assert "homeSeen = new Set(picked.map((p) => p.author));" in home
    assert "const first = homePeople.slice(0, HOME_PEOPLE_BATCH);" in home
    assert "homeShown = first.map((p) => p.author);" in home
    assert "homeSeen = new Set(homeShown);" in home
    assert 'class="pcard" href="#/author/${encodeURIComponent(p.author)}"' in home
    assert "<b>${fmtNumber(p.comment_count || 0)}</b><span>评论</span>" in home
    assert 'href="#/people"' in home and "全部人物志 ›" in home
    # v0.101.12/0.101.13：写想法只留标题旁一句提示，排序说明与空态提示撤掉；热搜词收小
    assert '<span class="hb-tip">有想法就写，诗句自动匹配</span>' in home
    assert "停笔即匹配" not in app and "write-hint" not in home
    assert "按知名度与评论数综合排序" not in home and "sort-note" not in home
    assert ".hb .hot-searches button{background:var(--paper);border-radius:999px;padding:3px 9px;font-size:calc(10px * var(--font-scale) * var(--viewport-scale))" in styles
    # 首页隐藏顶栏搜索，避免两个搜索框；其余页面仍保留
    assert "document.body.classList.toggle('on-home', path === '/' || path === '')" in app
    assert "body.on-home .search-zone{display:none}" in styles
    assert 'id="global-q"' in html
    # 轮播代码 / 样式保留，但首页不再挂载
    assert "mountPeopleFeatureCarousel" not in home
    assert "function mountPeopleFeatureCarousel(" in app
    assert ".pfeat{" in styles and ".pfeat-dot{" in styles
    # 首页三块样式（字号走全局缩放系数）
    for sel in (
        ".home-page{", ".hb{", ".hb-head{", ".hb .search{", ".write-input{",
        ".write-match{", ".write-go{", ".p-act{", ".p-act.primary{",
        ".resume-line{", ".people-grid{", ".pcard{", ".pcard-num{",
        ".resume-line[hidden]{display:none}",
    ):
        assert sel in styles, sel
    # v0.101.12：首页字号整体收一档，与人物志 / 评论等页面一致
    for spec in (
        ".hb-head h2{font-size:calc(14px",
        ".pcard-top b{font-size:calc(12.5px",
        ".pcard-num b{font-size:calc(13.5px",
        ".write-input{width:100%;background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:9px 12px;font-size:calc(12.5px",
    ):
        assert spec in styles, spec
    assert ".write-hint{" not in styles and ".sort-note{" not in styles
    # v0.101.14：热搜可换行排两排；首页按视口填满，读人物网格伸展吃掉留白
    assert "flex-wrap:wrap" in styles
    assert ".home-page{padding:10px 12px 8px;display:flex;flex-direction:column}" in styles
    assert "#home-people-box{display:flex;flex-direction:column;flex:1;min-height:0}" in styles
    assert "#home-people-box .people-grid{flex:1;grid-auto-rows:minmax(50px,1fr)}" in styles
    assert "const pageEl = viewEl.querySelector('.home-page');" in home
    assert "pageEl.style.minHeight = `${Math.max(0, Math.round(window.innerHeight - top - barH))}px`;" in home
    assert "window.addEventListener('resize', fitHome, { passive: true });" in home
    # v0.101.17：桌面端（左侧导航）也由 fitHome 填满视口，仅底部 fixed 的导航才扣高度
    assert "const barFixed = bar && getComputedStyle(bar).position === 'fixed';" in home
    assert "const top = pageEl.offsetTop;" in home
    assert "window.innerWidth >= 820" not in home


def test_my_page_tabs_and_my_path_move(client):
    """「我的」分为「我的诗路 / 设置」两个 tab；我的诗路装入独立容器，旧 /journal 兼容。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    assert "async function renderMyPath(myEpoch, focus, container = null)" in app
    assert "const body = container || $('#me-path-body');" in app
    assert "renderMyPath(myEpoch, activeTab === 'path' ? focus : '', $('#me-path-body'))" in app

    me = _fn_slice(app, "async function renderMe(myEpoch, focus = '')", "function openAccountSheet(")
    assert "data-metab=\"path\"" in me and "data-metab=\"settings\"" in me
    assert "我的诗路</button>" in me and "设置</button>" in me
    assert 'data-mepane="path"' in me and 'data-mepane="settings"' in me
    assert 'id="me-path-body"' in me
    assert "query.set('tab', 'settings')" in me and "query.delete('tab')" in me
    # 设置项收纳进设置 tab
    for hook in ("meToolsRow()", "fontScaleRow()", "guideReplayRow()", 'id="vis-manage-entry"', 'id="logout"'):
        assert hook in me, hook

    # 旧 /journal 链接兼容到「我的 · 我的诗路」
    assert "} else if (path === '/journal') {" in app
    route = _fn_slice(app, "async function route(", "async function renderHome(")
    assert "await renderMe(myEpoch, 'written');" in route
    # 样式：tab 条与紧凑的我的诗路卡片
    for sel in (".me-tabs{", ".me-page .me-profile{", ".me-page .mp-hero{", ".mp-sec{"):
        assert sel in styles, sel


def test_read_progress_and_resume_contract(client):
    """四类资料页接入阅读进度，首页「接着读」按 kind 带 ?resume=1 回到上次位置。"""
    app = client.get("/app/app.js").text

    # 本地存储：全局上次阅读指针 + 每篇进度
    assert "const LAST_READ_KEY = 'shici.lastread';" in app
    assert "const READ_DOC_PREFIX = 'shici.read.';" in app
    assert "const READ_LINE = 140;" in app
    assert "function bindDocReadProgress({ kind, id, title, detailOf, resume = false })" in app
    assert "if (docReadCleanup) { docReadCleanup(); docReadCleanup = null; }" in app
    assert "let docReadCleanup = null;" in app
    assert "function resumeRequested()" in app
    assert "function clearResumeParam()" in app
    assert "function readDetailSnippet(el)" in app
    # 只有真实操作后的滚动才写入，路由归零不污染记录
    bind = _fn_slice(app, "function bindDocReadProgress(", "// 「读到哪」摘要")
    for event_name in ("wheel", "touchstart", "pointerdown", "keydown"):
        assert event_name in bind, event_name
    assert "if (pos) {" in bind

    # 首页「接着读」：按 kind 拼路由并带 resume=1
    home_path = _fn_slice(app, "function homeResumePath(last)", "// 首页三块：查诗词")
    assert "/novel/${encodeURIComponent(last.id)}?resume=1" in home_path
    assert "/profile/${encodeURIComponent(last.id)}?resume=1" in home_path
    assert "/work/${encodeURIComponent(last.id)}?resume=1" in home_path
    assert "/chronicle/${encodeURIComponent(last.id)}?resume=1" in home_path
    home = _fn_slice(app, "async function renderHome(myEpoch)", "async function renderMyPath(")
    assert "const last = readLastRead();" in home
    assert "上次读到" in home and "读完一篇，下次从这里继续" not in home
    assert "resumeLine.hidden = !last;" in home
    assert "const target = homeResumePath(cur);" in home and "if (target) navigate(target);" in home

    # 四类资料页接入：长文 / 共建作品 / 年谱走 bindDocReadProgress，小说走独立进度
    for fn_name, kind in (
        ("async function renderProfile(", "profile"),
        ("async function renderWork(", "work"),
        ("async function renderChronicle(", "chronicle"),
    ):
        seg = _fn_slice(app, fn_name, "\nasync function ")
        assert "bindDocReadProgress({" in seg, fn_name
        assert f"kind: '{kind}'" in seg, fn_name
        assert "detailOf: readDetailSnippet," in seg, fn_name
        assert "resume: resumeRequested()," in seg, fn_name
    assert "title: `${data.author}《${profileSub}》`" in app
    assert "title: workAuthor ? `${workAuthor}《${work.title || '共建作品'}》`" in app
    assert "title: `${author}《一生年谱》`" in app

    novel = app
    assert "const resumeReq = resumeRequested();" in novel
    assert "writeDocProgress('novel', slug || 'xinqiji', pos);" in novel
    assert "kind: 'novel', id: slug || 'xinqiji', title: novelTitle, detail: chapterName(pos.ch)," in novel
    assert "jumpToProgress(saved).then(clearResumeParam, clearResumeParam);" in novel
    assert "removeItem(`${READ_DOC_PREFIX}novel.${slug || 'xinqiji'}`)" in novel
    assert "clearLastReadIf('novel', slug || 'xinqiji')" in novel


def test_write_sheet_preset_verse_contract(client):
    """首页匹配的诗句作为写作弹层主诗；游客写完登录后仍保留预填文本与匹配诗句。"""
    app = client.get("/app/app.js").text

    assert "function openWriteSheet({ mode = 'reply', tree = null, parent = null, verse = null, anchorVerse = null, presetVerse = null, presetSuggestions = null, onDone, editNode = null, presetText = '' } = {})" in app
    assert "presetVerse: pickPendingVerse(options.presetVerse)," in app
    assert "stashPendingWrite({ mode, tree, parent, verse, anchorVerse, presetVerse, presetText });" in app
    assert "presetVerse: pending.presetVerse || null," in app
    assert "explicit: pickedAnchor || (mode === 'verse' && verseAnchor ? verseAnchor : null) || presetAnchor," in app
    assert "const label = st.explicit ? (st.explicitAuto ? matchLabel(st.explicitSource) : '所选句') : '承接';" in app
    assert "placeholder=\"此刻想法，或接一句诗…\">${editNode ? esc(editNode.content || '') : esc(presetText || '')}" in app
    # 首页空写不提交
    assert "先写点想法吧" in app


def test_onboarding_points_to_new_home(client):
    """新手导览指向首页三块：查诗词（首页搜索优先）、读人物、写想法。"""
    app = client.get("/app/app.js").text
    assert "sel: '.hb .search'" in app
    assert "sel: '.search-zone .search'" in app
    assert "首页「读人物」点姓名，就能读长文、年谱与小说。" in app
    assert "首页「写想法」直接写，诗句会自动匹配；或讨论页「＋ 写想法」发帖。" in app


def test_home_fits_one_screen_v010418(client):
    """v0.104.18：首页收紧留白，「全部人物志」不再被底栏遮住，整页刚好一屏。"""
    styles = client.get("/app/styles.css").text
    assert "body.on-home .app{padding-bottom:0}" in styles
    assert ".home-page{padding:10px 12px 8px;display:flex;flex-direction:column}" in styles
    assert ".hb{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:10px 12px;" in styles
    assert ".hb + .hb{margin-top:8px}" in styles
    assert "min-height:52px;font-family:inherit}" in styles
    assert "margin:0 0 4px;line-height:1.4;min-width:0}" in styles
    assert ".people-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;min-height:54px}" in styles
    assert ".pcard{display:flex;flex-direction:column;justify-content:center;gap:3px;background:var(--paper);border:1px solid var(--line);border-radius:11px;padding:6px 9px 5px;" in styles
    assert ".people-foot{display:flex;align-items:center;justify-content:flex-end;gap:8px;margin-top:4px}" in styles
