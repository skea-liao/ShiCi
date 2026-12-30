"""新手开屏指引（首次未登录进入）：四页实景聚光、历史管理、轮播暂停、我的页重看与登录后续写契约。"""
from tests.helpers import login


def _app_and_styles(client):
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    return app, styles


def test_onboarding_auto_show_and_pause_contract(client):
    app, _ = _app_and_styles(client)
    assert "const ONBOARDING_DONE_KEY = 'shici.onboarding.v1.done';" in app
    assert "function onboardingDone()" in app and "function markOnboardingDone()" in app

    # 只对「未登录且没看过」的新访客自动弹一次；已登录、已看过都不打扰
    auto = app[app.index("function maybeAutoShowOnboarding()"):app.index("// 繁体 -> 简体")]
    assert "if (session.token || onboardingDone()) return;" in auto
    assert "setTimeout" in auto and "openOnboarding({ auto: true })" in auto
    assert "document.querySelector('.sheet-overlay')" in auto
    assert "\nmaybeAutoShowOnboarding();" in app

    # 打开时记下入口 hash 与滚动位置，不立刻写 done（跳过/完成后才写）
    assert "function openOnboarding({ auto = false, returnHash = '' } = {})" in app
    assert "if (auto && (session.token || onboardingDone())) return;" in app
    assert "savedScrollY: window.scrollY || 0" in app

    # 指引期间暂停首页人物志轮播，关闭后恢复
    assert "let pfeatGuidePaused = false;" in app
    assert "if (pfeatGuidePaused || hoverPause || !inView()) return;" in app
    assert "pfeatGuidePaused = true;" in app and "pfeatGuidePaused = false;" in app


def test_onboarding_steps_contract(client):
    app, _ = _app_and_styles(client)
    steps = app[app.index("const OB_STEPS = ["):app.index("function onboardingStepHash(")]
    quotes = ["众里寻他千百度", "奇文共欣赏，疑义相与析", "既读诗，也读人", "我手写我口"]
    positions = [steps.index(q) for q in quotes]
    assert positions == sorted(positions)
    # 四页依次指向：搜诗 → 看评论 → 读人物 → 写评论
    for sel in (
        ".search",
        '.tabbar [data-tab="discover"]',
        ".ftree",
        '.tabbar [data-tab="people"]',
        ".pg-person-card",
        "#home-body .sec-strong:not([hidden]) .sec-cta",
    ):
        assert sel in steps
    assert "smallSel: '.ftree-seed'" in steps

    card = app[app.index("function onboardingCardHtml("):app.index("function clearOnboardingSpotlight(")]
    for token in (
        "新手入门 · ",
        "data-ob-skip",
        "data-ob-prev",
        "data-ob-next",
        "data-ob-dot",
        "data-ob-primary",
        "data-ob-return",
        "ob-seal",
        "ob-quote",
        "先随便看看",
        "登录 / 注册，去写第一句",
        "去写第一句",
    ):
        assert token in card

    # 第二页切到「评论」，第三页切到「人物志」，其余回发现页
    fn = app[app.index("function onboardingStepHash("):app.index("function onboardingCardHtml(")]
    assert "if (step === 0) return originalHash;" in fn
    assert "step === 2 ? '#/people' : '#/discover'" in fn


def test_onboarding_history_and_gesture_contract(client):
    app, _ = _app_and_styles(client)
    # 打开只占一条历史；切页用 replaceState；返回键直接关闭并回原页
    assert "history.pushState({ shiciOnboarding: true }, '', location.href);" in app
    assert "history.replaceState({ shiciOnboarding: true }, '', bg);" in app
    assert "window.addEventListener('popstate', st.onPop);" in app
    assert "window.removeEventListener('popstate', st.onPop);" in app
    assert "function closeOnboardingToOrigin()" in app and "history.back()" in app
    assert "function completeOnboardingTo(dest, after)" in app
    assert "afterRouteOnce = { hash: target, fn: after || (() => {}) };" in app
    assert "history.replaceState(null, '', target);" in app

    # 卡片左右滑翻页（与首页人物志同一套 Pointer 手势）+ 键盘方向键/Escape
    card_seg = app[app.index("// 指引卡左右滑翻页"):app.index("// 系统返回键 = 关闭指引")]
    for ev in ("pointerdown", "pointermove", "pointerup", "pointercancel"):
        assert f"card.addEventListener('{ev}'" in card_seg
    assert "Math.abs(dx) >= 40" in card_seg
    assert "event.key === 'Escape'" in card_seg
    assert "event.key === 'ArrowRight'" in card_seg and "event.key === 'ArrowLeft'" in card_seg
    assert "root.addEventListener('wheel', stopWheel, { passive: false });" in app
    assert "root.addEventListener('touchmove', stopTouchMove, { passive: false });" in app


def test_onboarding_replay_entry_contract(client):
    app, styles = _app_and_styles(client)
    assert "function guideReplayRow()" in app
    assert 'data-onboarding-replay' in app
    assert "新手指引" in app and "再看一次" in app and "看看怎么用" in app
    assert "${onboardingDone() ? '再看一次' : '看看怎么用'}" in app
    # 未登录页与已登录页都常驻入口，且独立成组放在字号设置之后（首屏可见、位置一致）
    me = app[app.index("async function renderMe("):]
    assert me.count("${guideReplayRow()}") == 2
    assert '<div class="me-group" style="margin-top:14px">${fontScaleRow()}</div>\n      <div class="me-group" style="margin-top:14px">${guideReplayRow()}</div>' in me
    assert '<div class="me-group">${fontScaleRow()}</div>\n\n    <div class="me-group">${guideReplayRow()}</div>' in me
    # 重看不限登录状态（已登录也可看）、不受 done 标记限制
    open_fn = app[app.index("function openOnboarding("):app.index("function maybeAutoShowOnboarding()")]
    assert "if (auto && (session.token || onboardingDone())) return;" in open_fn
    assert "openOnboarding({ auto: false })" in app
    assert "[data-onboarding-replay]" in app
    assert ".me-btn-row{" in styles


def test_onboarding_login_resume_write_contract(client):
    app, _ = _app_and_styles(client)
    assert "const PENDING_WRITE_KEY = 'shici.pendingWrite';" in app
    for fn in (
        "function stashPendingWrite(",
        "function readPendingWrite(",
        "function clearPendingWrite(",
        "function takePendingWrite(",
        "function resumePendingWrite(",
        "function finishLoginAndResume(",
    ):
        assert fn in app

    # 未登录点「写评论 / 写一句」：先存写作意图再去「我的」登录，登录成功后自动回原页续写
    annot_at = app.index("async function openAnnotationSheet(")
    write_at = app.index("function openWriteSheet(")
    annot = app[annot_at:write_at]
    assert "stashPendingWrite({ type: 'annotation', scope, targetId });" in annot
    assert "navigate('/me?from=write');" in annot
    write = app[write_at:write_at + 6000]
    assert "stashPendingWrite({ mode, tree, parent, verse, anchorVerse, presetVerse, presetText });" in write
    assert "navigate('/me?from=write');" in write
    assert "bindLoginForm(() => finishLoginAndResume());" in app
    # 登录未完成就离开「我的」时清掉过期意图；路由结束后按 hash 执行一次续写回调
    route = app[app.index("async function route("):app.index("async function route(") + 5000]
    assert "if (!session.token && path !== '/me' && readPendingWrite()) clearPendingWrite();" in route
    assert "if (hook && normalizeHash(location.hash) === hook.hash) {" in app
    # 第 4 页主按钮：未登录带着「随手写」意图去登录，已登录直接打开写作弹层
    open_seg = app[app.index("function openOnboarding("):app.index("function maybeAutoShowOnboarding()")]
    assert "stashPendingWrite({ mode: 'free', returnPath: '#/discover' });" in open_seg
    assert "completeOnboardingTo('/me?from=write');" in open_seg
    assert "completeOnboardingTo('#/discover', () => openWriteSheet({ mode: 'free' }));" in open_seg


def test_onboarding_styles_and_font_scale_contract(client):
    _, styles = _app_and_styles(client)
    start = styles.index("/* ── 新手开屏指引（未登录首次进入）── */")
    end = styles.index(".mp-primary{", start)
    block = styles[start:end]
    assert ":root{--ob-scrim:rgba(30,23,18,.52)}" in block
    assert 'html[data-theme="dark"]{--ob-scrim:rgba(5,4,3,.66)}' in block
    for token in (
        ".ob-root{",
        ".ob-scrim-bg{",
        ".ob-ring{",
        ".ob-ring-tab{",
        ".ob-tag{",
        ".ob-card{",
        ".ob-seal{",
        ".ob-quote{",
        ".ob-title{",
        ".ob-dots{",
        ".ob-dot.on{",
        ".ob-final-acts{",
        "@keyframes obRingPulse",
        "@media (max-height:700px)",
        "@media (max-height:670px)",
        "@media (prefers-reduced-motion:reduce)",
    ):
        assert token in block, token
    # 新增字号必须跟随全站字号/视口缩放，不写裸 px
    for line in block.splitlines():
        if "font-size:" in line:
            assert "var(--font-scale)" in line or "inherit" in line, line.strip()
    # 打开时不再锁定滚动的体感：遮罩本身不接收点击，由根容器统一处理
    assert "pointer-events:none" in block


def test_onboarding_assets_served(client):
    """静态资源可正常获取（发版后线上同样可核验）。"""
    r = client.get("/app/app.js")
    assert r.status_code == 200 and "OB_STEPS" in r.text
    r = client.get("/app/styles.css")
    assert r.status_code == 200 and ".ob-card{" in r.text
