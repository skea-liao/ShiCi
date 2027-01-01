"""v0.7.1 页面原型冒烟测试：静态站点挂载与入口重定向。"""

from __future__ import annotations

import json
import re
import subprocess


def test_root_redirects_to_web_app(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code in (302, 307)
    assert response.headers["location"] == "/app/"


def test_web_shell_and_assets_served(client):
    shell = client.get("/app/")
    assert shell.status_code == 200
    assert "text/html" in shell.headers["content-type"]
    assert "诗词互联" in shell.text

    script = client.get("/app/app.js")
    assert script.status_code == 200
    assert "javascript" in script.headers["content-type"]
    assert "/api/v1" in script.text

    variants = client.get("/app/variants.js")
    assert variants.status_code == 200
    assert "normalizeText" in variants.text
    assert "邨" in variants.text
    assert "帬" in variants.text

    styles = client.get("/app/styles.css")
    assert styles.status_code == 200
    assert "text/css" in styles.headers["content-type"]


def test_web_verse_link_assets(client):
    """v0.21.0：文字内诗句关联所需的前端逻辑与样式均在线。"""
    app = client.get("/app/app.js").text
    assert "/verses/detect" in app            # 停笔自动识别接口
    assert "openManualLink" in app            # 长按/手动关联入口
    assert "renderLinkedText" in app          # 阅读态正文高亮渲染
    assert "verse_links" in app               # 提交时带上关联
    styles = client.get("/app/styles.css").text
    assert ".vlink" in styles                 # 朱砂虚线高亮样式
    assert ".verse-detect" in styles          # 编辑态识别预览条


def test_web_pwa_assets_served(client):
    """PWA：manifest、图标与安装引导模块均可作为静态资源访问。"""
    manifest = client.get("/app/manifest.webmanifest")
    assert manifest.status_code == 200
    assert "诗词互联" in manifest.text
    assert "standalone" in manifest.text

    pwa = client.get("/app/pwa.js")
    assert pwa.status_code == 200
    assert "afterinstallprompt" not in pwa.text  # 防呆：事件名拼写应正确
    assert "beforeinstallprompt" in pwa.text
    assert "inAppBrowser" in pwa.text

    sw = client.get("/app/sw.js")
    assert sw.status_code == 200
    assert "serviceWorker" not in sw.text or "fetch" in sw.text
    assert "addEventListener('fetch'" in sw.text

    for icon in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
        img = client.get(f"/app/icons/{icon}")
        assert img.status_code == 200
        assert "image/png" in img.headers["content-type"]

    shell = client.get("/app/")
    assert "manifest.webmanifest" in shell.text
    assert "apple-mobile-web-app-capable" in shell.text


def test_web_poem_fulltext_entry(client):
    """诗文全文：前端应有全文弹层与全局「看全文」委托，引诗等处接入 data-verse-id。"""
    app = client.get("/app/app.js")
    assert app.status_code == 200
    assert "openPoemSheet" in app.text          # 全文弹层函数
    assert "data-verse-id" in app.text          # 精确句 id 入口
    assert "data-verse-q" in app.text           # 文本搜索兜底入口
    assert "poem-sheet-lines" in app.text       # 全诗排版容器
    styles = client.get("/app/styles.css")
    assert ".poem-sheet-lines" in styles.text   # 全文弹层样式


def test_web_me_wechat_style_and_no_cache(client):
    """「我的」一屏主页面 + 独立白卡列表；GET 破缓存（时间戳 + no-store）避免版本记录停在旧版。"""
    app = client.get("/app/app.js").text
    assert "me-profile" in app              # 顶部头像行
    assert "me-item" in app                 # 独立白卡条目
    assert "ME_ICONS" in app                # 线性 SVG 图标
    assert "options.cache = 'no-store'" in app  # GET 禁用缓存
    assert "__t=${Date.now()}" in app       # GET 时间戳破缓存
    assert "openAccountSheet" in app        # 点头像看账号信息
    assert "function renderMeSettings(" in app  # 设置二级页
    assert "function renderMePath(" in app      # 我的诗路二级页
    styles = client.get("/app/styles.css").text
    assert ".me-profile" in styles
    assert ".me-item{" in styles
    assert ".me-switch.on" in styles


def test_web_tree_poem_title_and_comment_style(client):
    """树根显示诗名；接力改为微信视频号评论式扁平列表。"""
    app = client.get("/app/app.js").text
    assert "poem-title" in app            # 树根诗名（纯诗名，不加书名号）
    assert 'class="poem-title poem-look"' in app  # 标题承载「查看全诗」入口
    assert 'class="qt poem-look"' not in app      # 标题区不再重复大字引用句
    assert "cmt-avatar" in app            # 评论头像
    assert "cmt-body" in app              # 评论正文容器
    assert "cmt-quote" not in app          # 接力回复不再显示挂诗引用块（正文标红即可看全诗）
    assert "cmt-more" in app              # 「···」更多操作入口
    assert "cmt-menu" in app              # 收起的操作浮层
    assert "看全文 ↗" not in app           # 去掉冗余的看全文文字提示
    assert "cmt-kind" not in app          # 去掉笔记/引诗类型标签
    styles = client.get("/app/styles.css").text
    assert ".poem-title" in styles
    assert ".root-card .qt" not in styles  # 已清理大字引用句死样式
    assert ".cmt-avatar" in styles
    assert ".cmt-quote" not in styles
    assert ".cmt-menu" in styles
    assert ".cmt-more" in styles


def test_web_tree_card_shows_prologue(client):
    """树卡在署名与正文之间展示词前小序，与弹层同款样式。"""
    app = client.get("/app/app.js").text
    tree_fn = app[app.index("function drawTree("):app.index("function buildBranches(")]
    assert "rootVerse.prologue" in tree_fn or "rootVerse && rootVerse.prologue" in tree_fn
    assert "poem-sheet-prologue" in tree_fn
    meta_pos = tree_fn.index('class="meta"')
    poem_pos = tree_fn.index('class="root-poem"')
    prologue_pos = tree_fn.index("prologueHtml}")
    assert meta_pos < prologue_pos < poem_pos  # 小序位于署名与正文之间
    styles = client.get("/app/styles.css").text
    assert ".poem-sheet-prologue" in styles


def test_web_reply_sheet_is_minimal(client):
    """接力弹层精简：无长说明/字段标签/再想想按钮，保留输入与提交钩子。"""
    app = client.get("/app/app.js").text
    assert "接一句" in app                       # 统一短标题
    assert "此刻想法，或接一句诗" in app          # 单一占位引导
    assert "可以只写想法，也可以再接一句诗" not in app  # 顶部长说明已移除
    assert "想到的诗句（选填" not in app          # 字段标签已移除
    assert "data-note" in app and "data-poem" in app and "data-submit" in app  # 功能钩子保留
    # 写作统一内核 openWriteSheet：sheet-head + × 关闭，不再带「再想想」取消按钮
    reply_fn = app.split("function openWriteSheet")[1].split("function openReplySheet")[0]
    assert "sheet-head" in reply_fn and "data-close" in reply_fn
    assert "再想想" not in reply_fn


def test_web_header_only_title_and_compact_comments(client):
    """顶栏只显示标题（无副标语）；接力评论样式收紧。"""
    html = client.get("/app/").text
    assert "<h1>查诗词 · 写评论</h1>" in html
    assert "顺着一句诗，长出一片林</span>" not in html  # 副标语已移除
    styles = client.get("/app/styles.css").text
    assert ".cmt-head" in styles
    assert "flex-wrap:nowrap" in styles                # 昵称/标签/时间同排
    assert "margin-left:14px;padding-left:8px" in styles  # 缩进收紧


def test_web_redundant_hints_removed(client):
    """全站去冗余：顶栏昵称改图标、公开私密集中到我的、手账/各页提示清理。"""
    app = client.get("/app/app.js").text
    html = client.get("/app/").text
    styles = client.get("/app/styles.css").text
    # 顶栏只留标题与搜索，右上角账号/铃铛/简繁已收进「我的」页
    assert 'id="user-chip"' not in html and "登录</a>" not in html
    assert "meToolsRow()" in app
    # 公开/私密集中管理入口 + 浮层
    assert "vis-manage-entry" in app
    assert "openVisibilitySheet" in app
    # 手账卡片不再有逐卡的公开/私密切换与进入树页提示
    assert "data-journal-vis" not in app
    assert "进入树页" not in app
    # 起树弹层默认公开，不再逐次选择可见性
    assert "data-start-vis" not in app and "data-new-vis" not in app
    assert ".vis-row" in styles


def test_web_relay_edit_and_single_search_input(client):
    """v0.22.0：接力可在「···」编辑（PATCH），全站只保留顶栏一处输入入口。"""
    app = client.get("/app/app.js").text
    html = client.get("/app/").text
    styles = client.get("/app/styles.css").text
    # 接力编辑：菜单钩子 + PATCH 提交 + 回填
    assert "commentMenuBtn('edit'" in app
    assert "编辑接力" in app
    assert "method: 'PATCH'" in app
    assert "/nodes/${encodeURIComponent(editNode.id)}" in app
    assert "can_edit" in app
    # 单一输入入口：顶栏全局搜索仍在，其余输入入口移除
    assert 'id="global-q"' in html
    assert "93 万首诗词" in html
    assert "起一棵新树" not in app
    assert "写下此刻的想法" not in app
    assert "据此推荐诗句" not in app
    assert "data-hot-q" not in app
    assert "new-tree-entry" not in app
    assert "idea-panel" not in app
    assert "seg-title" not in app
    assert ".new-tree-entry" not in styles
    assert ".idea-panel" not in styles


def test_web_library_entry_hall(client):
    """诗库入口大厅：极简诗笺卡片（只留诗句 + 作者诗名）；检索页不混入意念联想。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # 订阅与发现接口调用（后端能力保留）
    assert "data-open-subs" in app
    assert "openSubscriptionSheet" in app
    assert "'/subscriptions'" in app
    assert "'/discover'" in app
    assert "'/verses/associate'" in app  # 写作弹层仍用想法联想挂诗
    # 统一公共树卡（poemCard）；搜索页只出检索结果，不再有「意念相合」
    assert "verseCard" in app
    assert "function poemCard(" in app
    assert 'class="node encounter"' in app
    assert "意念相合" not in app
    assert "assoc-body" not in app
    assert "以此句入树" in app
    # 卡片上的提示信息全部移除
    assert "今日为你而选" not in app
    assert "大家在聊" not in app
    assert "为你精选" not in app
    assert "因为你订阅了" not in app
    assert "vc-reason" not in app
    assert "vc-acts" not in app
    # 单一全局输入入口仍保留（意念匹配复用顶栏搜索，不加第二个输入框）
    assert "id=\"global-q\"" in client.get("/app/").text
    assert ".verse-card" in styles
    assert ".sub-chip" in styles


def test_web_journal_minimal_and_complete_verse(client):
    """手账页精简：删筛选/星号/标题，红色只留诗句，半句补全到整句。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # 手账独立页已并入灵感主屏，筛选与排序控件移除
    assert "data-filter" not in app
    assert "data-sort-val" not in app
    assert "我的诗词手账" not in app
    # 半句补全函数已落地并被 fullLine 统一调用
    assert "function completeVerse" in app
    assert "function fullLine" in app and "completeVerse(seed, paras)" in app
    # 星号装饰移除；诗句仍为强调红，选中态改为中性墨色
    assert "❋" not in styles
    assert ".node .seed{" in styles and "color:var(--accent)" in styles
    assert ".chip-btn.on{background:var(--line);color:var(--ink)" in styles
    assert ".seg.on{background:var(--card);color:var(--ink)" in styles
    assert "background:var(--line);border-radius:12px" in styles  # segbar 去红


def test_web_complete_verse_backward(client):
    """往前也补全：亡/兴/百姓苦 都补成完整对仗「兴，百姓苦，亡，百姓苦。」"""
    app = client.get("/app/app.js").text
    # 抽取 norm 与 completeVerse 两个源码函数，在 node 中真实执行
    def grab(name):
        start = app.index(f"function {name}(")
        depth = 0
        started = False
        for i in range(start, len(app)):
            ch = app[i]
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
                if started and depth == 0:
                    return app[start:i + 1]
        raise AssertionError(f"未找到函数 {name}")

    paras = ["峰峦如聚，", "波涛如怒，", "山河表里潼关路，", "望西都，", "意踌蹰。",
             "伤心秦汉经行处，", "宫阙万间都做了土。", "兴，", "百姓苦，", "亡，", "百姓苦。"]
    script = (
        grab("norm") + "\n" + grab("completeVerse") + "\n"
        + f"const paras = {json.dumps(paras, ensure_ascii=False)};\n"
        + 'for (const s of ["亡", "兴", "百姓苦"]) console.log(completeVerse(s, paras));\n'
    )
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    lines = out.stdout.strip().splitlines()
    assert lines == ["兴，百姓苦，亡，百姓苦。"] * 3


def test_web_group_into_lines(client):
    """正文分段归一化：分句段合并成语义句，分号不断句，不漏一两个字孤行。"""
    app = client.get("/app/app.js").text
    assert "function groupIntoLines" in app
    assert "const netLen" in app
    # 抽取 netLen 与 groupIntoLines 源码，在 node 中真实执行
    net_src = app[app.index("const netLen"):app.index("\n", app.index("const netLen"))]
    start = app.index("function groupIntoLines(")
    depth, started = 0, False
    for i in range(start, len(app)):
        ch = app[i]
        if ch == "{":
            depth += 1
            started = True
        elif ch == "}":
            depth -= 1
            if started and depth == 0:
                fn_src = app[start:i + 1]
                break
    cases = {
        "xue": ["北国风光，", "千里冰封，", "万里雪飘。", "望长城内外，", "惟余莽莽；", "大河上下，", "顿失滔滔。"],
        "shi": ["暮投石壕村，", "有吏夜捉人。", "老翁踰墙走，", "老妇出门看。"],
        "orphan": ["须知。", "系国安危。", "料节召、还趋浴凤池。"],
    }
    script = net_src + "\n" + fn_src + "\nconsole.log(JSON.stringify({"
    script += ",".join(f'"{k}":groupIntoLines({json.dumps(v, ensure_ascii=False)})' for k, v in cases.items())
    script += "}));\n"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    result = json.loads(out.stdout.strip())
    # 沁园春：分句段合并成 2 句，分号不断句
    assert result["xue"] == ["北国风光，千里冰封，万里雪飘。", "望长城内外，惟余莽莽；大河上下，顿失滔滔。"]
    # 石壕吏 24 段版：每两句合并成一句
    assert result["shi"] == ["暮投石壕村，有吏夜捉人。", "老翁踰墙走，老妇出门看。"]
    # 孤句「须知。」并入相邻，不留一两个字孤行
    assert result["orphan"] == ["须知。系国安危。", "料节召、还趋浴凤池。"]


def test_web_group_into_rows(client):
    """短句诗几句并一排：曹操《陌上桑》每句自带句号，不再一句一行拉成长列。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "function groupIntoRows" in app
    assert "function renderRows" in app
    # 全文展示三处（弹层 / 树卡 / 组诗分首）统一走并排渲染
    assert app.count("renderRows(groupIntoRows(") >= 3
    # 高亮粒度仍是单个语义句：一排多句时只标红命中句，不整排标红
    assert ".poem-sheet-lines .l .s.hi" in styles
    assert ".root-poem .l .s.hi" in styles
    assert "linesEl.querySelectorAll('.s.hi, .l.hi')" in app
    # 抽取 netLen ~ renderRows 源码，在 node 中真实执行
    src = app[app.index("const netLen ="):app.index("// 把一行诗按中文标点切成")]
    cases = {
        "cao": ["驾虹霓。", "乘赤云。", "登彼九疑历玉门。", "济天汉。", "至昆仑。", "见西王母。",
                "谒东君。", "交赤松。", "及羡门。", "受要秘道爱精神。", "食芝英。", "饮醴泉。",
                "拄杖桂枝佩秋兰。", "绝人事。", "游浑元。", "若疾风游欻飘翩。", "景未移。",
                "行数千。", "寿如南山不忘愆。"],
        "jingyesi": ["床前明月光，", "疑是地上霜。", "举头望山月，", "低头思故乡。"],
        "chunwang": ["國破山河在，", "城春草木深。", "感時花濺淚，", "恨別鳥驚心。",
                     "烽火連三月，", "家書抵萬金。", "白頭搔更短，", "渾欲不勝簪。"],
    }
    script = "const disp=s=>s, norm=s=>s, toSimple=s=>s;\n"
    script += "function sameLine(a,b){return String(a||'').trim()===String(b||'').trim()}\n"
    script += src + "\nconsole.log(JSON.stringify({"
    script += ",".join(f'"{k}":groupIntoRows({json.dumps(v, ensure_ascii=False)})' for k, v in cases.items())
    script += "}));\n"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    result = json.loads(out.stdout.strip())
    # 19 句短句诗收成 7 排，首排 3 句，不拆语义句
    assert result["cao"][0] == ["驾虹霓。", "乘赤云。", "登彼九疑历玉门。"]
    assert len(result["cao"]) == 7
    net_len = lambda s: len("".join(c for c in s if c not in "，。！？；、：,.!?;: \t"))
    assert all(len(r) <= 3 and sum(net_len(s) for s in r) <= 17 for r in result["cao"])
    assert "".join("".join(r) for r in result["cao"]) == "".join(cases["cao"])  # 一字不漏
    # 常规整句诗保持原节奏：一句一排
    assert result["jingyesi"] == [["床前明月光，疑是地上霜。"], ["举头望山月，低头思故乡。"]]
    assert len(result["chunwang"]) == 4


def test_web_font_scale_control(client):
    """字号整体同比例缩放：全部 font-size 走 --font-scale，我的页有加减控件。"""
    styles = client.get("/app/styles.css").text
    app = client.get("/app/app.js").text
    # 所有 font-size 声明都接入缩放系数，并定义默认变量
    import re
    decls = re.findall(r"font-size:([^;}]+)", styles)
    # font-size:inherit 用于弹层诗句分句跟随父级，父级已含缩放系数
    assert decls and all("var(--font-scale)" in d or d.strip() == "inherit" for d in decls)
    assert "--font-scale:1.16" in styles
    # 等比档位与加减控件、本地持久化
    assert "const FONT_SCALES" in app and "const FONT_LABELS" in app
    assert "setProperty('--font-scale'" in app
    assert "adjustFontScale" in app and "data-font-plus" in app and "data-font-minus" in app
    assert "shici.fontStep" in app


def test_web_poem_font_sizes_bumped(client):
    """诗正文统一 14px、诗名标题统一 18px。"""
    styles = client.get("/app/styles.css").text
    # 字号在用户档位 --font-scale 之上叠加设备基准 --viewport-scale（桌面放大、手机为 1）
    FS = "var(--font-scale) * var(--viewport-scale)"
    # 诗正文：树页诗卡 / 全诗弹层 / 发现页诗卡 / 诗库卡片 / 手账种子 全部 14px
    assert f".root-poem .l{{font-size:calc(14px * {FS})" in styles
    assert f"font-size:calc(14px * {FS});line-height:1.8;color:var(--ink-2)" in styles
    assert f".poem .l{{font-size:calc(14px * {FS})" in styles
    # 诗名标题：弹层 / 树页诗名 / 发现页诗名 / 通用弹层 全部 18px
    assert f"font-size:calc(18px * {FS});font-weight:600;letter-spacing:1px" in styles
    assert f".poem .t{{font-size:calc(18px * {FS})" in styles
    assert f".sheet h3{{font-size:calc(18px * {FS})" in styles


def test_web_poem_sheet_layout_matches_root_card(client):
    """接力弹层的行距/排版与树卡完全一致：题头居中朱砂、正文虚线分隔、高亮句同为纯朱砂加粗。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # 弹层题头与树卡一致：居中 + 朱砂诗名 + 下间距 8px
    assert ".ps-head{padding:6px 2px 12px;text-align:center}" in styles
    assert "color:var(--accent);line-height:1.3;margin:0 0 8px;opacity:.9" in styles
    # 正文：去掉独立底色卡片，改虚线分隔（与 .root-poem 一致）
    assert ".poem-sheet-lines{\n  border-top:1px dashed var(--line);" in styles
    assert "background:#fffdf9" not in styles  # 不再有独立底色卡片
    # 高亮句：与树卡逐字一致——纯朱砂加粗，无淡红底 / 朱砂竖线
    assert ".root-poem .l.hi{color:var(--accent);font-weight:600}" in styles
    assert ".poem-sheet-lines .l.hi{color:var(--accent);font-weight:600}" in styles
    # 根治类名污染：诗句分句用专属 .clause，不再复用分段栏按钮的 .seg
    assert 'class="clause"' in app
    assert 'class="seg">' not in app  # clauseSpans 不再产出 .seg
    assert ".poem-sheet-lines .l .clause{" in styles
    assert ".poem-sheet-lines .l .seg" not in styles
    # 没有裸 .clause 全局规则，颜色/字号纯靠继承父级（高亮父级朱砂、普通父级灰）
    assert "\n.clause{" not in styles
    assert "#f7ebe6" not in styles  # 弹层高亮不再有淡红底（全站已无此色）
    assert "padding-left:9px;margin:3px -9px 3px 0" not in styles  # 弹层高亮特有的竖线组合已移除
    # 诗名标题统一不加书名号：树卡标题渲染去《》
    assert "? disp(poemTitle)" in app
    assert "`《${disp(poemTitle)}》`" not in app


def test_web_my_path_home(client):
    """v0.57.0 灵感页合一：两个真实数字（写了多少句 / 关联多少首）+ 我写过的 + 我遇到的诗。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # 取消「我的诗路 / 我的手账」两个割裂分段，登录一屏、未登录进发现
    assert "function renderMyPath(" in app
    assert "['path', '我的诗路']" not in app
    assert "renderJournal" not in app
    # 「我的诗路」独立二级页，内容仍由 renderMyPath 原布局渲染
    assert "renderMyPath(myEpoch, focus, $('#me-path-body'))" in app
    assert 'href="#/me/path"' in app and 'href="#/me/settings"' in app
    assert "path === '/me/path'" in app and "path === '/me/settings'" in app
    assert "api('/me/overview?recent_limit=500&poems_limit=500')" in app
    # 写引导已从灵感页移除，写功能由首页写想法与讨论广场入口承担
    assert "此刻，你想说什么？" not in app and "data-write-prompt" not in app
    assert "openWriteSheet({ mode: 'free' })" in app
    # 两个核心数字，严格等于两块列表；接力/起树不再分列
    assert "function pathHero(" in app
    assert 'data-stat="written"' in app and "<b>${written}</b>" in app
    assert 'data-stat="poems"' in app and "<b>${poems}</b>" in app
    assert "<b>${trees}</b>" not in app
    assert "stats.written ?? recent.length" in app and "stats.poems ?? poems.length" in app
    # 成就条压缩为一行「N 句心事 · N 首诗词」，去掉昵称标题与长回馈语
    assert "<span>句心事</span>" in app and "<span>首诗词</span>" in app
    assert "mp-hero-name" not in app and "mp-feedback" not in app and "你已经写下" not in app
    # 新用户空状态：不展示 0 句/0 首空壳，改给「先借一句诗起笔」名篇卡
    assert "const starters = data.starters || []" in app
    assert "const isNew = !written && !poemsCount && !!starters.length" in app
    assert "libraryResults = isNew ? starters : poems" in app
    assert "先借一句诗起笔" in app and 'id="mp-starters"' in app
    # 两条并列内容流：我写过的（具体评论）+ 我遇到的诗（诗句）
    assert "我写过的" in app and "data-open-tree=\"${esc(item.tree_id)}\"" in app
    assert "我遇到的诗" in app and "function poemEncounterCard(" in app
    assert '<article class="node encounter"' in app  # 沿用原手账卡版式
    assert 'data-expand="written"' in app and 'data-expand="poems"' in app
    assert "loadHomePublic" not in app and "id=\"mp-public\"" not in app
    # 意象 chip 复用全局委托
    assert "data-clue-kind" in app and "data-idx-kind" in app
    # 样式：朱砂一色系，无新颜色；字号统一走 --font-scale
    assert ".mp-hero{" in styles and ".mp-sep{" in styles and ".mp-recent{" in styles
    assert ".pfeat{" in styles and ".mp-stat{" in styles and ".mp-expand{" in styles
    assert "color:var(--accent)" in styles
    assert "calc(22px * var(--font-scale) * var(--viewport-scale))" in styles


def test_web_desktop_layout(client):
    """桌面宽屏适配：字号叠加 --viewport-scale、左侧竖排导航、弹层居中，手机端不受影响。"""
    styles = client.get("/app/styles.css").text
    html = client.get("/app/index.html").text
    # 设备基准变量：默认 1（手机），桌面档抬升；所有字号同时乘两个系数
    assert "--viewport-scale:1" in styles
    assert "--viewport-scale:1.18" in styles
    assert "var(--font-scale) * var(--viewport-scale)" in styles
    # 宽屏断点：左侧竖排导航（不再用顶部 sticky 横栏，也不再遮挡首页）+ 主内容列
    assert "@media(min-width:820px)" in styles
    assert "max-width:980px" in styles
    assert 'class="app-main"' in html
    assert ".app-main{order:2;flex:1;min-width:0;display:flex;flex-direction:column;min-height:100vh}" in styles
    assert "flex-direction:column;justify-content:flex-start;gap:5px" in styles
    assert ".tabbar::before{" in styles
    assert "position:sticky;top:0;left:auto;bottom:auto;transform:none" in styles
    # 桌面首页隐藏重复的顶部品牌栏（首页自带查诗词），首页从第一屏铺起不被遮挡
    assert "body.on-home .app-header{display:none}" in styles
    assert "--desk-head-h" not in styles
    assert ".home-page{min-height:calc(100vh - 212px)}" not in styles
    # 弹层由底部抽屉（flex-end）在桌面改为居中卡片（center）
    assert ".sheet-overlay{align-items:center}" in styles
    # 手机端原样：底部导航、底部抽屉仍在默认样式里
    assert ".tabbar{" in styles and "bottom:0" in styles
    assert "align-items:flex-end" in styles


def test_web_unknown_asset_returns_404(client):
    response = client.get("/app/not-a-real-file.js")
    assert response.status_code == 404


def test_static_assets_disable_browser_cache(client):
    """静态前端资源必须强制重新校验，避免移动端缓存旧版 JS/CSS（v0.37.2）。"""
    for path in ("/app/", "/app/app.js", "/app/styles.css", "/app/index.html"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        cc = resp.headers.get("cache-control", "").lower()
        assert "no-cache" in cc or "no-store" in cc, (path, cc)


def test_assets_have_version_query(client):
    """index.html 引用带版本号，作为破缓存双保险（v0.37.2）。"""
    html = client.get("/app/").text
    assert re.search(r'app\.js\?v=\d+\.\d+\.\d+', html)
    assert re.search(r'styles\.css\?v=\d+\.\d+\.\d+', html)


def test_static_cache_policy_versioned_immutable(client):
    """v0.75.0：带当前版本号的 js/css 可强缓存一年，其余静态资源仍每次协商校验。"""
    from pathlib import Path

    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
    for path in (f"/app/app.js?v={version}", f"/app/styles.css?v={version}"):
        cc = client.get(path).headers.get("cache-control", "").lower()
        assert "immutable" in cc and "max-age=31536000" in cc, (path, cc)
    # 无版本号、旧版本号、入口 HTML 一律不加强缓存；入口仍须重新校验（no-cache/no-store）
    for path in ("/app/", "/app/index.html", "/app/app.js", "/app/app.js?v=0.0.0"):
        cc = client.get(path).headers.get("cache-control", "").lower()
        assert "immutable" not in cc and ("no-cache" in cc or "no-store" in cc), (path, cc)


def test_gzip_compression_for_assets_and_api(client):
    """v0.75.0：网关单次往返约 240ms，静态资源与 JSON 走 gzip 压缩传输。"""
    headers = {"Accept-Encoding": "gzip"}
    app = client.get("/app/app.js", headers=headers)
    assert app.headers.get("content-encoding") == "gzip"
    assert any("Accept-Encoding" in v for k, v in app.headers.items() if k.lower() == "vary")
    assert int(app.headers.get("content-length", "0")) < 80000  # 166KB → 约 49KB
    styles = client.get("/app/styles.css", headers=headers)
    assert styles.headers.get("content-encoding") == "gzip"
    # 接口 JSON 同样压缩（更新日志随版本增长，gzip 后约 40KB，阈值留出余量）；小响应不压
    changelog = client.get("/api/v1/changelog", headers=headers)
    assert changelog.headers.get("content-encoding") == "gzip"
    assert int(changelog.headers.get("content-length", "0")) < 52000
    health = client.get("/api/v1/health", headers=headers)
    assert health.headers.get("content-encoding") is None


def test_module_preload_and_versioned_imports(client):
    """v0.75.0：入口预加载依赖模块，import 指定带版本号，消除 app.js→t2s.js 串行等待。"""
    from pathlib import Path

    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
    html = client.get("/app/").text
    for mod in ("t2s.js", "variants.js", "pwa.js"):
        assert f'rel="modulepreload" href="./{mod}?v={version}"' in html, mod
    app = client.get("/app/app.js").text
    for mod in ("t2s.js", "variants.js", "pwa.js"):
        assert f"from './{mod}?v={version}'" in app, mod


def test_changelog_latest_light_endpoint(client):
    """v0.75.0：启动检查更新只取最新一版（几百字节），不再拉 56KB 全量历史。"""
    resp = client.get("/api/v1/changelog/latest")
    assert resp.status_code == 200
    assert "no-store" in resp.headers.get("cache-control", "")
    data = resp.json()
    assert data["latest_version"] == data["current_version"] or data["latest_version"]
    assert "releases" not in data  # 不带历史列表
    assert isinstance(data["changes"], list) and len(data["changes"]) <= 3
    assert len(resp.content) < 2048


def test_web_library_direct_query_renders(client):
    """v0.75.0 修复：带查询词直接进入诗库（首页/直链/刷新）时先切 search 布局再检索。

    原先 renderLibrary 初始 mode 就置 'search'，doSearch 判定无需切布局而跳过 searchLayout，
    找不到 #lib-body 直接静默返回——从首页搜索时页面停在首页不刷新。
    """
    app = client.get("/app/app.js").text
    assert "let mode = !String(q || '').trim() && scope === 'mine' ? 'mine' : 'feed';" in app
    assert "String(q || '').trim() ? 'search'" not in app


def test_web_startup_and_search_latency_guards(client):
    """v0.75.0：版本检查走轻量接口；检索路径精简；目录类 GET 会话内短缓存。"""
    app = client.get("/app/app.js").text
    start = app.index("async function promptNewVersionOnLaunch")
    prompt_fn = app[start:app.index("async function fillHealth", start)]
    assert "api('/changelog/latest', { token: '' })" in prompt_fn
    assert "api('/changelog', { token: '' })" not in prompt_fn  # 启动提醒不再拉全量历史
    # 搜索页不再并发发联想请求（v0.78.0 移除检索页「意念相合」）
    do_search = app[app.index("async function doSearch"):app.index("librarySearch = doSearch")]
    assert "/verses/search" in do_search
    assert "/verses/associate" not in do_search
    # 目录类只读 GET 记忆缓存（作者/朝代/意象/线索/人物志列表）
    assert "const apiMemo = new Map();" in app
    assert "MEMO_PATH" in app
    assert "(authors|dynasties|imagery|clues)" in app


def test_web_write_first_refactor(client):
    """v0.38.0 以写为核心重构：统一写作内核 + 挂诗机制 + 发现独立页；v0.104.1 人物志 tab 与其余 tab 同样式。"""
    html = client.get("/app/").text
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 底栏：5 tab，人物志居中但与其他 tab 同样式；顶栏搜索保持不动；无侧边常驻按钮
    assert 'data-tab="people"' in html and 'href="#/people"' in html
    assert 'id="float-write"' not in html and 'data-tab="write"' not in html
    assert 'data-tab="discover"' in html
    assert html.index('data-tab="people"') < html.index('data-tab="library"')
    assert html.index('data-tab="people"') > html.index('data-tab="discover"')
    assert 'id="global-q"' in html  # 顶栏搜索未动
    assert 'class="tab tab-people"' not in html and "people-orb" not in html
    assert ".tab-people" not in styles and ".people-orb" not in styles
    assert ".tab-write" not in styles and ".float-write" not in styles

    # 统一写作内核：四种模式
    assert "function openWriteSheet(" in app
    assert "mode === 'free'" in app and "mode === 'verse'" in app
    assert "mode === 'reply'" in app
    assert "openReplySheet" in app  # 兼容旧入口

    # 挂诗机制：识别到位→主诗；不挂诗写入个人自由想法树（v0.102.0）
    assert "'/verses/associate'" in app
    assert "renderSuggest" in app and "data-suggest-idx" in app
    assert "autoMatched" in app
    assert "anchor_verse_id: primary ? primary.verse_id : (freeTree ? '' : null)" in app
    assert "anchor_source: primary ? primarySource : ''" in app
    # v0.44.0 起主诗也保留进 verse_links，保证正文里提到的诗句能标红可点开。
    assert "const links = st.links;" in app

    # v0.95.0 起诗句卡不再有「用这句写」；写作前先弹完整诗文，再由全诗弹层进入
    assert "用这句写" not in app
    assert "openWriteSheet({ mode: 'verse', verse: chosen, onDone: onDone || undefined })" in app

    # 发现独立页 + 路由
    assert "function renderDiscoverPage(" in app
    assert "path === '/discover'" in app

    # 首页人物志展示框与数字入口样式
    assert ".pfeat{" in styles and ".mp-stat{" in styles


def test_web_page_architecture_v041(client):
    """v0.57.0 页面关系：灵感（我的诗路 + 发现）、诗库、我的；数字落到对应内容流。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 两个核心数字：写了多少句 / 关联多少首，就地展开对应内容流
    assert "data-stat=\"written\"" in app and "data-stat=\"poems\"" in app
    assert "data-expand=\"written\"" in app and "data-expand=\"poems\"" in app

    # 诗库「我遇到的诗」视图：scope 透传 + mine 模式 + /me/overview 全量 poems
    assert "path === '/library'" in app and "query.get('scope')" in app
    assert "renderLibrary(q, myEpoch, scope)" in app
    assert "function mineLayout(" in app and "async function loadMine(" in app
    assert "scope === 'mine'" in app and "mode === 'mine'" in app
    assert "id=\"mine-body\"" in app
    assert "api('/me/overview?poems_limit=500')" in app
    # 诗卡不再有独立写作入口：整张卡片点开全诗弹层，评论数徽章直达评论区
    assert '<span class="vc-write">' not in app and ".vc-write{" not in styles
    assert 'data-open-comments="1"' in app
    assert "showComments: Boolean(link.dataset.openComments)" in app
    assert ".node.encounter{" in styles and ".node .seed{" in styles and ".node .prev{" in styles

    # 讨论页：v0.104.0 起为讨论广场帖子流
    assert "function renderDiscoverPage(" in app
    assert "function plazaItemHtml(" in app and "讨论广场" in app and "我参与的" in app


def test_web_notifications_and_visibility_v042(client):
    """v0.42.0 加强用户联系：可见性单按钮 + 铃铛通知 + 跳通知定位 + 首页提示。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    html = client.get("/app/index.html").text

    # 铃铛 + 红点（收拢至「我的」页）
    assert 'id="notif-bell"' not in html
    assert "function refreshNotifBadge(" in app
    assert "function meToolsRow()" in app and 'id="notif-bell"' in app and 'id="notif-dot"' in app
    assert ".notif-bell{" in styles and ".notif-dot{" in styles

    # 通知列表：两类文案、点条目跳树定位 + 标记已读
    assert "function openNotificationSheet(" in app
    assert "在你的树上接力" in app and "回复了你的接续" in app
    assert "api('/notifications/read'" in app
    assert "focus=" in app and "navigate(`/tree/" in app
    assert "function focusNodeFromUrl(" in app
    assert "notif-focus" in app and ".cmt.notif-focus" in styles

    # 首页消息提醒条
    assert "id=\"home-notif\"" in app and "data-home-notif" in app
    assert "api('/notifications?limit=10')" in app

    # 可见性弹层从两按钮改为单按钮切换（乐观切换 + 失败回滚）
    assert "data-vis-toggle=" in app and "vis-switch" in app
    assert "classList.toggle('private', !isPrivate)" in app
    assert "已设为仅自己可见" in app
    assert ".vis-switch{" in styles


def test_web_reply_pop_overlay_v043(client):
    """v0.43.0 首页回复浮层：新回复更醒目、点一下直达、同条会话去重。"""
    from pathlib import Path

    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    html = client.get("/app/index.html").text
    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()

    # 首页取最新未读触发浮层（不再只看第一条，最新那条可能已读）
    assert "api('/notifications?limit=10')" in app
    assert "(data.items || []).find((n) => !n.is_read)" in app
    assert "maybePopNotification(item)" in app
    assert "function maybePopNotification(" in app

    # 同一条通知按 id 会话去重，避免反复打扰
    assert "shici.notif.shown" in app
    assert "shown.includes(item.id)" in app
    assert "shown.slice(-50)" in app

    # 点浮层直达那条回复：标记已读 + 跳树 focus；右上角关闭 + 自动收起
    assert "function openNotifTarget(" in app
    assert "data-np-close" in app
    assert "setTimeout(close, 9000)" in app

    # 样式：底部弹入动画、醒目徽标，字号走全局缩放
    assert ".notif-pop{" in styles and "@keyframes notifPopIn" in styles
    assert ".np-badge{" in styles and ".np-quote{" in styles
    assert "calc(13px * var(--font-scale) * var(--viewport-scale))" in styles

    # 资源版本号与 VERSION 一致
    assert f"app.js?v={version}" in html
    assert f"styles.css?v={version}" in html


def test_web_no_anchor_quote_in_replies_v0432(client):
    """v0.43.2 接力回复一律不显示挂诗引用块（天然挂诗/正文标红/自动匹配都不显示）。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # leafCard 里彻底移除引用块：无 showAnchor / quoteBlock 渲染。
    assert "showAnchor" not in app
    assert "quoteBlock" not in app
    assert "parentAnchorId" not in app
    # 接力卡片正文仍保留朱砂标红的关联诗句（可点开看全诗）。
    assert "renderLinkedText(item.content, item.verse_links, item.anchor || null)" in app
    # 死样式一并清掉。
    assert ".cmt-quote" not in styles
    assert ".q-head" not in styles and ".q-line" not in styles


def test_web_anchor_verse_highlight_and_update_prompt_v0440(client):
    """v0.44.0 主诗句正文标红（含历史数据兜底）+ 进入应用新版本弹窗。"""
    from pathlib import Path

    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()

    # 主诗句标红：写入保留主诗 link + 历史数据按 anchor 在正文定位补链。
    assert "const links = st.links;" in app
    assert "function anchorLinkInText(" in app
    assert "function foldedChars(" in app
    assert "renderLinkedText(item.content, item.verse_links, item.anchor || null)" in app
    assert "data-verse-id" in app and 'class="vlink poem-look"' in app

    # 进入应用新版本弹窗：拉取 changelog、对比 seenVersion、单个「知道了」关闭按钮。
    assert "function promptNewVersionOnLaunch(" in app
    assert "promptNewVersionOnLaunch();" in app
    assert "shici.seenVersion" in app
    assert "data-close>知道了" in app
    assert "data-ver-later" not in app and "data-ver-go" not in app
    assert ".ver-sheet{" in styles and ".ver-badge{" in styles

    # 资源版本号与 VERSION 一致
    html = client.get("/app/index.html").text
    assert f"app.js?v={version}" in html and f"styles.css?v={version}" in html


def test_web_public_trees_all_v0450(client):
    """v0.45.0 发现页直接列出全部公共树；v0.48.0 起合并进 /discover/feed 聚合。"""
    app = client.get("/app/app.js").text
    assert "api('/discover/feed')" in app
    assert "plazaItemsHtml" in app and "plazaItemHtml" in app
    assert "rankItems.slice(0, 3)" not in app
    assert "trees.slice(0, 6)" not in app
    assert "renderDemoPublicTrees" not in app
    assert "DEMO_HOME" not in app


def test_web_version_prompt_centered_single_close_v0460(client):
    """v0.46.0 新版本提醒弹层居中 + 单关闭按钮，关闭即标记已读。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "el.classList.add('ver-overlay');" in app
    assert "onClose: () => localStorage.setItem('shici.seenVersion', latest)" in app
    assert ".sheet-overlay.ver-overlay{align-items:center}" in styles
    assert ".sheet-overlay.ver-overlay.on .sheet{transform:none}" in styles


def test_web_discover_complete_verse_v0470(client):
    """v0.47.0 发现页诗句按整诗段落补全半句，与手账页一致。"""
    app = client.get("/app/app.js").text
    assert "const rootFirst = root.content || (Array.isArray(root.paragraphs) && root.paragraphs[0]) || '';" in app
    # v0.104.6 起讨论条目诗句退为一行引用，正文为主；整句补全仍用于树页/主题页/全诗弹层
    assert "pp-line" in app and "completeVerse(rootFirst || root.title || '', root.paragraphs)" in app
    assert "completeVerse(" in app
    assert 'data-verse-id="${esc(root.verse_id || \'\')}"' in app


def test_web_poem_sheet_pick_sentence_and_branch_v0500(client):
    """v0.50.0 全诗弹层按完整语义句点选，写评论既起新树又挂回原树、双向可链接。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # 逐句映射 + 按完整语义句点选（同一句各分句共享 group，不再点出半句）
    assert "/poems/${encodeURIComponent(verse.poem_id)}/verses" in app
    assert "function poemSheetLines(verse, focusLine, byNorm, picks = [])" in app
    assert 'data-pick-group="${gid}"' in app
    assert 'data-pick-content="${esc(sentence)}"' in app
    assert ".clause.pickable{cursor:pointer}" in styles
    assert ".clause.picked{color:var(--accent);font-weight:600}" in styles
    # 委托只在树页带上下文，避免首页误带残留 activeTree
    assert r"/^#\/tree\//.test(location.hash) && activeTree" in app
    assert "openPoemSheet({" in app and "showComments: Boolean(link.dataset.openComments)" in app
    # v0.87.0 一诗一树：mode:'branch' 仍以选中句为锚点，但只在同一棵树内接力
    assert "openWriteSheet({ mode: 'branch', tree, parent: parent || null, anchorVerse: chosen," in app
    assert "/branches`" in app
    assert "已接到树上" in app
    assert "anchorVerse = null" in app
    assert "explicit: pickedAnchor ||" in app
    # 双向可链接：原树节点显示分支入口，新树顶部显示来源
    assert "node.linked_tree" in app
    assert "tree.source" in app
    assert ".cmt-branch{" in styles and ".tree-source{" in styles


def test_web_tree_source_in_header_and_branch_comment_v0520(client):
    """v0.52.0 去掉无用视图切换图标、「挂自」挪到顶栏原眼睛位置；挂接节点仍直接显示评论正文。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # 视图切换入口移除，顶栏不再有眼睛图标，也不显示「公共视图／树主视图」文字
    assert "view-toggle" not in app
    assert "view-toggle" not in styles
    assert "ME_ICONS.visibility" in app  # 「我的」页可见性设置仍用该图标
    assert ">公共视图<" not in app and ">树主视图<" not in app
    # 「挂自《…》」占据顶栏右侧 .tree-actions，醒目朱砂胶囊
    assert '<div class="tree-actions">${source}</div>' in app
    assert "↗ 挂自 " in app
    assert "${source}\n      <div class=\"poem-title" not in app
    assert ".tree-source{" in styles and "color:var(--accent);background:var(--accent-soft)" in styles
    # 挂接节点正文照常渲染，仅留简洁进树入口、不再显示新树根诗句
    assert '<span class="cb-label">↗ 已另起一树' in app
    assert "cb-line" not in app and ".cmt-branch .cb-line" not in styles


def test_web_write_never_blocked_v0540(client):
    """v0.102.0 无命中给推荐但不自动挂诗；提交前补识别，没选推荐则写入自由想法树。"""
    app = client.get("/app/app.js").text
    # 提交前若防抖识别还没回来，现场补一次（超时不阻塞）；不再自动取推荐第一首。
    assert "detect.runNow()" in app
    assert "new Promise((resolve) => setTimeout(resolve, 700))" in app
    # 推荐候选只展示供点选，不选就不挂诗（不再自动取 suggestions[0]）
    assert "不点则不挂诗" in app and "不挂诗，只写下想法" in app
    assert "api('/trees/free', { method: 'POST', body: {} })" in app
    assert "还没找到可以依托的诗句" not in app
    # 联想候选文案保持「点一句作为线索」
    assert "点一句作为这首诗的线索" in app
    # v0.102.2：不挂诗时主按钮不再叫「接到树上」，改为「写下想法」；挂上诗后切回
    assert "function submitLabel()" in app
    assert "return anchor && anchor.verse_id && anchor.content ? '接到树上' : '写下想法';" in app
    assert "updateSubmitLabel();" in app
    # v0.102.3：识别到多首诗时不替用户选第一首——列出候选让用户挑（也可选都不挂），
    # 锚点提示始终带上挂靠诗名与作者；未选择时提交被拦住
    assert "const poemGroups = (links) => {" in app
    assert "这段文字里提到 ${st.anchorChoices.length} 首诗，挂到哪首？" in app
    assert 'data-anchor-pick="${i}"' in app and "data-anchor-skip" in app
    assert "都不挂，只记想法" in app
    assert "if (st.anchorChoices.length > 1 && !st.explicit && !st.anchorSkipped) return '先选挂哪首';" in app
    assert "toast('先选挂到哪首诗，或选「都不挂」');" in app
    assert "if (!primary && st.links.length && !st.anchorSkipped) {" in app
    assert "const book = anchor.title ? `《${esc(anchor.title)}》` : '';" in app
    # 首页点选的推荐视为用户已选，不被弹层里的正文识别结果覆盖
    assert "&& presetAnchor.match !== 'recommend'," in app
    assert "const by = anchor.author ? `<span class=\"anchor-by\">${esc(anchor.author)}</span>` : '';" in app


def test_web_full_line_everywhere_v0560(client):
    """v0.56.0 所有诗句展示统一补全半句，不出现「国破山河在，」这类逗号半句卡。"""
    app = client.get("/app/app.js").text
    # 统一辅助：从段落把半句补成完整语义句
    assert "function fullLine(item)" in app
    assert "return completeVerse(seed, paras) || seed;" in app
    # 全站诗句卡统一走 poemCard：整句补全打头 + 虚线 + 署名
    assert "const line = fullLine(item);" in app
    assert 'data-focus="${esc(line)}">${disp(line)}</div>' in app
    # 主题页树卡、手动关联命中、联想推荐、以此句入树弹层
    assert "const shown = completeVerse(root.content || '', root.paragraphs)" in app
    assert "<b>${disp(fullLine(item))}</b>" in app
    assert "<b>${disp(fullLine(it))}</b>" in app
    assert 'class="picked-poem">「${disp(fullLine(item))}」' in app
    # 写作弹层主诗锚点展示也补全（锚点本身保留原短句供标红匹配）
    assert "completeVerse(anchor.content, anchor.paragraphs || [])" in app


def test_web_api_has_timeout_and_get_retry_v0630(client):
    """v0.63.1/v0.64.0：fetch 加超时 + 只读请求重试，网关挂起不再永久转圈。

    超时须覆盖 fetch 与响应体读取全过程：网关有时只送到响应头、body 挂起，
    若只读完头就清定时器，response.json() 仍会永久等待（搜索检索/联想卡住）。
    """
    app = client.get("/app/app.js").text
    assert "const ctrl = new AbortController();" in app
    assert "const withHardTimeout = (promise, onTimeout)" in app
    assert "await withHardTimeout(attempt, () => ctrl.abort())" in app
    assert "const readOnly = method === 'GET'" in app
    assert "/verses\\/(search|associate)" in app
    assert "const tries = readOnly ? 2 : 1;" in app
    assert "if (ctrl.signal.aborted) throw err;" in app
    assert "data: await resp.json()" in app
    assert "载入超时，请点重试" in app


def test_web_library_subscription_unified_v0660(client):
    """v0.66.0 诗库页订阅收敛：诗人只一组、与打卡同源、去重不重复、未订阅不显示「还差」。"""
    app = client.get("/app/app.js").text
    # 后端已把 poet:<名> 映射成打卡诗单 author:<名>，前端不再摆两组重叠诗人
    assert "POET_PRESETS" not in app
    assert "想学完的诗人" not in app
    assert "诗人 · 订阅即打卡" in app
    assert 'data-toggle="poet|${esc(p.value)}"' in app
    assert "poets.has(a) || cols.has(`author:${a}`)" in app
    # 切换诗人时清理等价旧诗单订阅，避免双份数据
    assert "const oldCol = kind === 'poet' ? `author:${value}` : ''" in app
    # 顶部 chip 过滤与 poet 同源的 collection:author:<名>
    assert "poets.has(s.value.slice(7))" in app
    # 订阅流顶部不重复列来源串（上方 chip 已展示）也不带标题行；
    # 「换一批」放顶栏右端、「＋ 订阅」在左端
    assert "data.sources" not in app
    assert 'class="chip-btn refresh" data-feed-refresh>↻ 换一批' in app
    assert "api(`/discover?limit=8&offset=${feedOffset}`)" in app
    feed_layout = app[app.index("function feedLayout()"):app.index("// 人物志独立列表页")]
    assert feed_layout.index("data-open-subs") < feed_layout.index("data-feed-refresh")
    assert "srcHead" not in app
    assert ".chip-btn.refresh{" in client.get("/app/styles.css").text
    # 未订阅诗单不显示「还差 X 首」（只有已订阅才谈还差）
    assert "${c.subscribed ? `<span>${c.remaining ? `还差 ${c.remaining} 首`" in app
    assert '<span class="chal-tag">已订阅</span>' in app


def test_web_sushi_chronicle_embedded_v0790(client):
    """v0.79.0 苏轼年谱长卷：原样排版静态片段独立路由接入，不与人物志/批注冲突。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    doc = client.get("/app/chronicle_sushi.html").text
    cover = client.get("/app/chronicle_sushi_cover.jpg")
    assert cover.status_code == 200 and cover.content[:2] == b"\xff\xd8"
    # 独立路由与入口（苏轼人物主页的资料卡、长文页底部）
    assert "const CHRONICLE_SLUGS = { '苏轼': 'sushi' };" in app
    assert "path.startsWith('/chronicle/')" in app
    assert "await renderChronicle(" in app
    assert 'href="#/chronicle/${esc(CHRONICLE_SLUGS[data.author])}"' in app
    assert "kind: '年谱', title: '苏轼一生年谱长卷'" in app
    assert "href: `#/chronicle/${esc(slug)}`" in app
    # 年谱页不挂人物志批注监听；返回与来源署名齐备
    chronicle = app[app.index("async function renderChronicle("):app.index("// 划选批注：桌面端")]
    assert "bindProfileSelection" not in chronicle
    assert "./chronicle_sushi.html?v=0.107.0" in chronicle
    assert "原载：若夫水与月" in chronicle
    # v0.83.0：年谱页顶部只剩一个大标题，去掉 kicker 与副标题
    assert '<header class="chronicle-head"><h2>苏轼一生年谱长卷</h2></header>' in chronicle
    assert "人物志 · 年谱" not in chronicle and "七卷逐年细目" not in chronicle
    # 独立样式作用域，不改原有 pf-* 规则
    assert ".chronicle-doc{" in styles
    assert ".chronicle-entry{" in styles
    # 正文原样保留：七卷、逐年细目、六处底色高亮、征引与本地封面
    for s in ("1036", "1101", "卷一", "卷七", "征　引", "孔凡礼《苏轼年谱》",
              "background-color:#FAF6F0", "./chronicle_sushi_cover.jpg"):
        assert s in doc
    assert doc.count("background-color:#FAF6F0") >= 6
    # 公众号运营尾巴不进应用
    assert "阅读原文" not in doc
    assert "关于本号" not in doc
    assert "在看" not in doc


def test_web_inspire_people_feature_v0810(client):
    """v0.81.0 人物志展示框：首页改版后暂不展示，组件、文案与后端展示数据保留备用。"""
    import re
    from server.profiles_data import PROFILES, profile_prose

    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # 首页三块（查诗词 / 写想法 / 读人物）替代旧轮播展示框；组件与文案保留
    home = app[app.index("async function renderHome(myEpoch)"):app.index("async function renderMyPath(")]
    assert 'id="home-search-box"' in home and 'id="home-write-box"' in home and 'id="home-people-box"' in home
    assert "peopleFeatureCard()" not in home
    assert "function peopleFeatureCard()" in app
    assert 'class="pfeat"' in app and 'pfeat-badge' not in app
    assert "既读诗，也读人" in app
    assert "<a class=\"pfeat-hit\" href=\"#/profile/${encodeURIComponent('苏轼')}\">" in app
    assert 'class="pfeat-all" href="#/people">全部人物志 ›' in app
    assert "href=\"#/profile/${encodeURIComponent('苏轼')}\"" in app
    # 展示文字直接摘苏轼长文「黄州」段原文，与 profiles_data.py 一致
    prose = re.sub(r"\[\[(?:v:[^|\]]+\|)?([^\]]+)\]\]", r"\1", "\n".join(profile_prose(PROFILES[0])))
    excerpt = app.split("const PEOPLE_FEATURE_EXCERPT = '")[1].split("';")[0]
    assert excerpt in prose
    # 心事与诗词数保留（现位于「我的 · 我的诗路」），写引导删除
    assert "pathHero(written, poemsCount)" in app
    assert "function pathHero(" in app and "<span>句心事</span>" in app and "<span>首诗词</span>" in app
    assert "write-prompt" not in app and "此刻，你想说什么？" not in app
    assert ".pfeat{" in styles and ".pfeat-hit{" in styles and ".pfeat-all{" in styles
    assert ".write-prompt{" not in styles


def test_web_people_compact_rows_v0810(client):
    """v0.81.0：诗库只做订阅打卡；人物志列表紧凑一行一人，按钮直达长文/年谱/诗作。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "libSegbar" not in app and "data-lib-seg" not in app
    assert 'id="lib-sub-bar" class="sub-bar"' in app
    assert 'id="feed-body"' in app and 'id="challenge-body" class="merge-block"' in app
    assert "await Promise.all([loadSubs(), loadFeed(), loadChallenges()])" in app
    assert "path === '/people'" in app and "await renderPeople(" in app
    assert "path.startsWith('/people/')" in app and "await renderPerson(" in app
    assert "const PEOPLE_ROSTER = [" in app
    assert "data-open-person" not in app
    # 人物志群像页：处境对照 / 按活法看人物 / 深读 / 读者笔下（v0.101.7）
    people = app[app.index("async function renderPeople("):app.index("// 人物主页：")]
    assert "/people/guide" in people
    assert 'class="pg-scene-rail"' in people and 'class="pg-people-grid"' in people
    assert "guidePersonCard" in people and "pg-person-card" in app
    assert "pg-deep-card" in people and "pg-work-card" in people
    assert 'class="prow"' not in people and "gm-module" not in people
    # 返回路径统一回人物志列表；底栏高亮跟随灵感页
    assert 'data-back-to="#/people">‹ 返回人物志<' in app
    tab = app[app.index("function setActiveTab("):app.index("function goBack(")]
    assert "path === '/people' || path.startsWith('/people/')" in tab
    assert ".pg-scene-card{" in styles and ".pg-person-card{" in styles and ".pm-card{" in styles


def test_web_people_feature_tap_and_author_entry_v0820(client):
    """v0.82.0：灵感页人物志展示框中间任意处可点；作者页人物志入口修为块级窄条。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    feat = app[app.index("function peopleFeatureCard()"):app.index("// 繁体 -> 简体")]
    # 标签与正文都包在原生链接里，底部按钮仍在链接之外，两个出口互不干扰
    assert '<a class="pfeat-hit" href="#/profile/${encodeURIComponent(\'苏轼\')}">' in feat
    assert '<p class="pfeat-text">' in feat
    assert feat.index('</a>') < feat.index('<div class="pfeat-foot">')
    assert '<a class="pfeat-all" href="#/people">全部人物志 ›' in feat
    # 作者页人物志入口收敛为一行窄条（不再重复堆大标题与副标题）
    author = app[app.index("async function renderAuthorIndex("):app.index("async function renderDynastyIndex(")]
    assert 'class="pf-entry author-profile-entry"' in author
    assert "pf-entry-title" not in author and "pf-entry-sub" not in author
    assert '<a class="pf-entry-kicker" href="#/people">人物志 · ${disp(author)} ›</a>' in author
    # .pf-entry 曾漏 display:block 导致 <a> 内联破版，这里显式钉住
    assert ".pf-entry{\n  display:block;" in styles
    assert ".author-profile-entry{\n  display:flex;" in styles


def test_web_material_cross_links_v0840(client):
    """v0.84.0：长文 / 年谱 / 诗作按人物已收录资料相互跳转，其他人物自动适配。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    helper = app[app.index("function personMaterialLinks("):app.index("// 灵感页常驻人物志展示")]
    assert "if (CHRONICLE_SLUGS[key])" in helper
    assert "exclude = ''" in helper and "it.kind !== exclude" in helper
    # 作者页：人物志列表 + 长文/年谱（排除当前诗作）
    author = app[app.index("async function renderAuthorIndex("):app.index("async function renderDynastyIndex(")]
    assert "personMaterialLinks(author, briefs, '诗作')" in author
    assert '<a class="pf-entry-kicker" href="#/people">人物志 · ${disp(author)} ›</a>' in author
    assert '<span class="author-links">' in author
    # 年谱页：按 slug 反查作者，排除当前年谱后补长文/诗作，加人物志列表
    chronicle = app[app.index("async function renderChronicle("):app.index("// 辛弃疾长篇小说")]
    assert "Object.keys(CHRONICLE_SLUGS).find((k) => CHRONICLE_SLUGS[k] === slug)" in chronicle
    assert "personMaterialLinks(author, (pdata.items || []), '年谱')" in chronicle
    assert 'href="#/people">回到人物志</a>' in chronicle
    assert "async function renderNovel(" not in chronicle
    # 长文页已有年谱入口与全部诗作入口
    profile = app[app.index("async function renderProfile("):app.index("async function renderChronicle(")]
    assert 'href="#/chronicle/${esc(CHRONICLE_SLUGS[data.author])}"' in profile
    assert "data-profile-author=" in profile
    assert ".author-links a{" in styles


def test_web_xinqiji_novel_v0850(client):
    """v0.85.0：辛弃疾长篇小说原样收录，按章分批加载，接入人物志与互跳体系。"""
    app = client.get("/app/app.js").text
    index_html = client.get("/app/novel_xinqiji/index.html").text
    # 映射与路由
    assert "const NOVEL_SLUGS = { '辛弃疾': 'xinqiji' };" in app
    assert "xinqiji: { title: '刀与词 · 稼轩自叙'" in app
    assert "path.startsWith('/novel/')" in app and "await renderNovel(" in app
    assert "async function renderNovel(" in app and "function initNovelPaging(" in app
    assert "./novel_xinqiji/index.html?v=0.107.0" in app
    # 互跳体系：人物志列表、人物主页、作者页、小说页
    helper = app[app.index("function personMaterialLinks("):app.index("// 灵感页常驻人物志展示")]
    assert "if (NOVEL_SLUGS[key])" in helper and "kind: '小说'" in helper
    people = app[app.index("async function renderPeople("):app.index("async function renderPerson(")]
    assert "#/novel/${esc(m.slug)}" in people and 'pg-deep-mini' in people
    person = app[app.index("async function renderPerson("):app.index("async function renderProfile(")]
    assert "kind: '小说', title: NOVEL_META[novelSlug].title" in person
    novel = app[app.index("async function renderNovel("):app.index("// 划选批注：桌面端")]
    assert "personMaterialLinks(author, (pdata.items || []), '小说')" in novel
    assert 'href="#/people">回到人物志</a>' in novel
    # 分批加载：首屏 2 章、按章 fetch、目录 data-goto 补齐后滚动、IntersectionObserver 自动续读
    paging = app[app.index("function initNovelPaging("):app.index("// 划选批注：桌面端")]
    assert "let loaded = 2;" in paging and "const TOTAL = 40;" in paging
    assert "fetch(`./novel_xinqiji/ch${loaded + 1}.html`)" in paging
    assert "data-goto" in paging and "scrollIntoView" in paging
    assert "IntersectionObserver" in paging
    # 原样排版静态资源：样式严格作用域化，不污染全站，也不用 #chN 与 SPA 路由打架
    assert ':root{' not in index_html and '.novel-doc{--nv-paper:' in index_html
    assert '.novel-doc .cover h1{' in index_html and '.novel-doc p{' in index_html
    assert 'href="#ch' not in index_html and 'data-goto="ch1"' in index_html
    assert 'data-goto="ch40"' in index_html
    assert '稼轩<br/>自叙' in index_html and '刀与词' in index_html
    assert '我不是词人。我到死都以为，自己是个军人。' in index_html
    assert 'id="ch1"' in index_html and 'id="ch2"' in index_html
    for n in range(1, 41):
        chapter = client.get(f"/app/novel_xinqiji/ch{n}.html")
        assert chapter.status_code == 200
        assert f'id="ch{n}"' in chapter.text
    # 全量正文与原著规模一致：40 章、2881 段
    total_p = index_html.count('<p') + sum(
        client.get(f"/app/novel_xinqiji/ch{n}.html").text.count('<p') for n in range(3, 41)
    )
    assert total_p == 2881


def test_web_novel_toc_layout_and_jump_v0860(client):
    """v0.86.0：手机目录单栏不折行、常驻目录按钮随时跳章、记住上次阅读章节。"""
    app = client.get("/app/app.js").text
    css = client.get("/app/styles.css").text
    index_html = client.get("/app/novel_xinqiji/index.html").text
    style = index_html[index_html.index("<style>"):index_html.index("</style>")]
    media = style[style.index("@media(max-width:680px)"):]
    # 目录排版：手机真正单栏（带 .novel-doc 前缀，不被桌面双栏压制），行高收紧、禁字体放大
    assert "-webkit-text-size-adjust:100%" in style
    assert ".novel-doc .toc ul{" in style and "grid-template-columns:1fr 1fr;gap:2px 20px;}" in style
    assert ".novel-doc .toc ul{grid-template-columns:1fr;gap:0;}" in media
    assert ".novel-doc .toc li{font-size:14px;line-height:1.5" in media
    assert ".novel-doc .toc a{padding:9px 4px;line-height:1.5;}" in media
    assert "\n .toc ul{" not in media and "\n p{" not in media
    # 常驻目录浮钮 + 目录抽屉 + 上次进度条
    assert 'data-novel-toc>☰ 目录</button>' in app
    assert 'id="novel-resume" class="novel-resume"' in app
    assert "function openNovelTocSheet(" in app and "openNovelTocSheet(cur, jumpToChapter)" in app
    assert "async function jumpToChapter(n)" in app and "async function fillTo(n)" in app
    assert "Promise.all(nums.map(" in app and "el.scrollIntoView({ behavior: 'instant', block: 'start' })" in app
    assert "localStorage.setItem(KEY" in app and "data-novel-resume" in app
    assert "novelCleanup = () => {" in app and "window.removeEventListener('scroll', onScroll)" in app
    assert ".novel-toc-fab{" in css and ".ntoc-sheet{" in css and ".novel-resume{" in css
    assert "./novel_xinqiji/index.html?v=0.107.0" in app


def test_web_novel_progress_and_inplace_refresh_v010041(client):
    """v0.100.41：小说记住段内精确位置、刷新不丢继续读、评论后就地刷新批注不跳回开头。"""
    app = client.get("/app/app.js").text
    novel = app[app.index("async function renderNovel("):app.index("// 划选批注：桌面端")]
    paging = app[app.index("function initNovelPaging("):app.index("// 划选批注：桌面端")]
    # 评论提交/编辑/删除后就地刷新批注与计数，不整页重绘
    assert "const refreshNotes = async () => {" in novel
    assert "unannotateMaterialBlocks(root)" in novel
    assert "annotateMaterialBlocks(root, material.blocks, material.anchors, 0)" in novel
    assert "const root = $('#novel-body');" in novel
    assert novel.count("onDone: refreshNotes") >= 3
    assert "onDone: () => renderNovel(slug, myEpoch)" not in novel
    # 进度：记章号 + 视口阅读线所在段落与块内偏移，继续读精确落回上次位置
    assert "const READ_LINE = 140;" in paging
    assert "const readPosition = () => {" in paging
    assert "block = blocks[pick].dataset.pfBlock || '';" in paging
    assert "off = Math.round(READ_LINE - r.top);" in paging
    assert "const scrollToPosition = (pos) => {" in paging
    assert "async function jumpToProgress(pos)" in paging
    assert "jumpToProgress(saved)" in paging
    # 刷新不清掉旧进度：初始化稳定前忽略滚动事件、手动接管 scrollRestoration、回到封面才清进度
    assert "history.scrollRestoration = 'manual'" in paging
    assert "if (!armed || restoring) return;" in paging
    assert "window.scrollY <= 4" in paging and "clearProgress();" in paging
    assert "window.addEventListener('pagehide', flushSave)" in paging
    assert "if (resumeBar && saved && (saved.ch > 1 || saved.block || Math.abs(saved.chOff) > 80))" in paging


def test_web_comment_deeplink_focus_anchor_v010043(client):
    """v0.100.43：评论卡深链直达原文划线处，小说按需补齐到锚点所在章节，不再只弹评论层。"""
    app = client.get("/app/app.js").text
    # 深链参数消费后直接定位并高亮原文划线，四类资料页口径一致
    assert 'async function focusNoteAnchor(anchorKey, blockKey, options = {})' in app
    assert "target.scrollIntoView({ behavior: 'instant', block: 'center' })" in app
    assert "target.scrollIntoView({ behavior: 'smooth', block: 'center' })" in app
    for fn_name in ("renderWork", "renderProfile", "renderChronicle", "renderNovel"):
        seg = app[app.index(f"async function {fn_name}("):]
        assert "focusNoteAnchor(deep.anchorKey, '', { instant: true, hold: 3600 })" in seg[:16000], fn_name
    # 小说：先初始化分页，再按需逐批补齐到锚点所在章节，不一次展开全 40 章
    novel = app[app.index("async function renderNovel("):app.index("function initNovelPaging(")]
    assert novel.index("initNovelPaging(myEpoch, slug, material);") < novel.index("focusNoteAnchor(deep.anchorKey")
    assert "novelEnsureAnchor = async (anchorKey) => {" in app
    assert "const target = Math.min(TOTAL, loaded + 4);" in app
    assert "if (!target && novelEnsureAnchor) target = await novelEnsureAnchor(anchorKey);" in app
    # 深链进入不再自动弹评论层拦截原文
    assert "anchorKey: deep.anchorKey" not in app


def test_web_one_poem_one_tree_v0870(client):
    """v0.87.0：一诗一树，选句接力不再另起树；树卡高亮随最近/点选的接力切换。"""
    app = client.get("/app/app.js").text
    # 选句写评论留在原树，文案不再提新树
    assert "已接到树上" in app and "新树已挂到原树" not in app
    assert "以此句入树" in app and "以此起树" not in app
    assert "const label = st.explicit ? (st.explicitAuto ? matchLabel(st.explicitSource) : '所选句') : '承接';" in app
    assert "mode === 'branch' ? '写下并挂回原树'" not in app
    # 树卡：默认高亮最近一条接力的锚点句，点某条接力时切到该句
    assert "// 一诗一树：默认高亮最近一次接力所锚的诗句" in app
    assert "const recentAnchor = nodes.length" in app
    assert "function highlightRootPoemLine(line)" in app
    assert "highlightRootPoemLine(node.anchor.content)" in app


def test_web_font_base_116_is_standard_v0882(client):
    """v0.88.2：以旧版 116% 为新标准字号，视觉不变、标准档显示 100%，增减按 ±10% 重设。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "const FONT_BASE = 1.16;" in app
    assert "const FONT_SCALES = [0.80, 0.90, 1, 1.10, 1.20, 1.30];" in app
    assert "const FONT_LABELS = ['很小', '偏小', '标准', '偏大', '较大', '很大'];" in app
    assert "const FONT_STEP_KEY = 'shici.fontStepV2';" in app
    assert "const LEGACY_FONT_SCALES = [0.85, 0.92, 1, 1.08, 1.16, 1.25];" in app
    assert "--font-scale:1.16;" in styles
    # 标准档在第 3 档（index 2），实际视觉系数 = 1.16 * 1 = 1.16，与旧版 116% 完全一致
    assert "localStorage.setItem(FONT_STEP_KEY, '2');" in app
    assert "FONT_BASE * FONT_SCALES[session.fontStep]" in app
    assert "FONT_LABELS[session.fontStep]} · ${Math.round(FONT_SCALES[session.fontStep] * 100)}%" in app


def test_web_prominent_search_entry_v0883(client):
    """v0.88.3：顶栏检索区明确告知 93 万首全库检索，朱砂强调配色 + 实心「查诗词」按钮。"""
    html = client.get("/app/").text
    styles = client.get("/app/styles.css").text
    app = client.get("/app/app.js").text
    assert 'id="global-q"' in html
    assert "全库检索" in html and "93 万首诗词" in html and "诗句、作者、词牌随便查" in html
    assert "输入诗句、作者或词牌…" in html
    assert 'data-search-go' in html and ">查诗词</button>" in html
    assert ".search-lead{" in styles and ".search-go{" in styles
    assert "linear-gradient(100deg,#fffdf8 0%,#fbece4 100%)" in styles
    assert "rgba(168,80,58,.45)" in styles
    assert "[data-search-go]" in app and "93 万首诗词随便查" in app


def test_web_home_search_first_and_muted_others_v0885(client):
    """v0.88.5：首页突出查诗词，标题改「查诗词，写评论。」，其余入口与角标淡化。"""
    html = client.get("/app/").text
    styles = client.get("/app/styles.css").text
    app = client.get("/app/app.js").text
    assert "<h1>查诗词 · 写评论</h1>" in html
    assert "<title>诗词互联</title>" in html  # PWA 应用名保持
    # 苏轼旁「人物志」三字取消，展示框整块仍可点
    assert "pfeat-badge" not in app and 'class="pfeat-who">苏轼 · 从眉山到儋州' in app
    assert '<a class="pfeat-hit" href="#/profile/${encodeURIComponent(\'苏轼\')}">' in app
    # 「全部人物志」按钮淡化：透明底 + 浅边框 + 墨灰字，不再实心朱砂
    assert ".pfeat-all{" in styles
    block = styles.split(".pfeat-all{")[1].split("}")[0]
    assert "color:var(--ink-2)" in block and "background:transparent" in block
    assert "var(--line)" in block and "var(--accent)" not in block
    # 移到「我的」页后的铃铛与简繁芯片保持黑白灰
    bell = styles.split(".notif-bell{")[1].split("}")[0]
    chip = styles.split(".script-chip{")[1].split("}")[0]
    assert "color:var(--ink-2)" in bell and "background:#f1eee9" in bell
    assert "color:var(--ink-2)" in chip
    assert "background:var(--ink-2);color:#fff" in styles
    # 首页心事/诗词数转墨色，「既读诗，也读人」在 v0.89.0 提为朱砂实心主按钮
    assert "color:var(--ink);font-weight:600" in styles.split(".mp-stat b{")[1].split("}")[0]
    read = styles.split(".pfeat-read{")[1].split("}")[0]
    assert "color:#fff;background:var(--accent)" in read and "font-weight:700" in read
    assert ".mypath .sec-title em{color:var(--ink-2)}" in styles


def test_web_home_title_and_tools_consolidated_v0887(client):
    """v0.88.7：顶栏改「查诗词 · 写评论」，右上角控件收进「我的」，展示框与首页文案重排。"""
    html = client.get("/app/").text
    styles = client.get("/app/styles.css").text
    app = client.get("/app/app.js").text
    # 1. 标题无句号、中间圆点
    assert "<h1>查诗词 · 写评论</h1>" in html
    assert "查诗词，写评论。" not in html
    # 2. 顶栏不显示铃铛、简繁、头像；三者进入「我的」页
    assert "header-actions" not in html and 'id="notif-bell"' not in html
    assert 'id="script-chip"' not in html and 'id="user-chip"' not in html
    # 消息在「我的」主页面，简体繁体在设置二级页，夜间模式为主页面开关
    assert 'id="me-msg-row"' in app and 'id="notif-bell"' in app
    assert 'id="me-script-row"' in app and 'id="me-theme-row"' in app
    assert ".me-switch.on{" in styles
    btn_row_rule = styles.split(".me-btn-row{")[1].split("}")[0]
    assert "background:var(--card)" in btn_row_rule and "background:transparent" not in btn_row_rule
    assert app.count('class="me-item me-item-link me-btn-row"') == app.count("me-btn-row")
    assert "event.target.closest('#me-msg-row')" in app
    assert "bell: '<svg" in app and "${ME_ICONS.bell}" in app  # 消息行图标不能渲染成 undefined
    assert "function syncHeader()" in app and "userChip" not in app
    # 顶栏、二级返回条、页面与底栏统一纸色纹理，避免层叠底色断层
    assert "--paper-tex:" in styles
    for sel in (".app-header{", ".me-subhead{", ".tabbar{"):
        rule = styles[styles.index(sel):styles.index("}", styles.index(sel))]
        assert "background:var(--paper) var(--paper-tex);" in rule, sel
    # 3. 「读苏轼全篇 ›」按钮去掉，换成「既读诗，也读人」
    assert "读苏轼全篇" not in app
    assert '<a class="pfeat-read" href="#/profile/${encodeURIComponent(\'苏轼\')}">既读诗，也读人</a>' in app
    # 4. 「我写过的」移到心事数/诗词数上方
    home = app[app.index("async function renderMyPath("):app.index("function pathHero(")]
    assert home.index("<span>我写过的</span>") < home.index("pathHero(written, poemsCount)")
    assert home.index("pathHero(written, poemsCount)") < home.index("<span>我遇到的诗</span>")


def test_web_comment_tab_and_page_v0889(client):
    """v0.89.0：评论 tab 与订阅 tab 对调；v0.104.0：评论页改为讨论广场（帖子流）。"""
    html = client.get("/app/").text
    styles = client.get("/app/styles.css").text
    app = client.get("/app/app.js").text

    # 底栏：讨论在原诗库位、订阅在原发现位
    tabs = html[html.index('<nav class="tabbar"'):html.index('</nav>')]
    assert '<span>讨论</span>' in tabs and '<span>订阅</span>' in tabs
    assert '>诗库</span>' not in tabs and '>发现</span>' not in tabs
    assert tabs.index('data-tab="discover"') < tabs.index('data-tab="people"') < tabs.index('data-tab="library"')

    # 讨论广场：帖流页头 + 最新/热门 + 发帖入口 + 我参与的，不再保留旧推荐拼盘区块
    page = app[app.index("async function renderDiscoverPage("):app.index("/* ---------- 我参与的 ---------- */")]
    assert "讨论广场" in page and "data-plaza-sort" in page and "plaza-write" in page
    assert "data-compose" in page and "/discover/mine" in page
    assert "热门评论" not in page and "动人评价" not in page and "大家在评论什么" not in page
    assert "discover-invite" not in page and ".discover-invite" not in styles and ".invite-go" not in styles
    assert ".pitem{" in styles and ".plaza-box{" in styles
    assert "event.target.closest('[data-compose]')" in app


def test_web_search_load_more(client):
    """v0.89.8：搜索页支持「加载更多」分页，不再停在 20 首。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "data-search-more" in app
    assert "offset: isNew ? 0 : ctx.offset" in app
    assert "lib-more" in app and ".lib-more{" in styles


def test_web_dark_mode_toggle_v0910(client):
    """v0.91.0：我的页新增夜间/日间切换，持久化并覆盖关键深色样式。"""
    html = client.get("/app/").text
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    assert "shici.theme" in app and "function toggleTheme()" in app and "function applyTheme()" in app
    assert "document.documentElement.setAttribute('data-theme', 'dark')" in app
    assert 'id="theme-chip"' in app and "夜间模式" in app
    assert "event.target.closest('#theme-chip')" in app
    # 首屏防闪：index.html 内联脚本先于样式读取本地偏好
    assert "localStorage.getItem('shici.theme') === 'dark'" in html
    assert html.index("shici.theme") < html.index("styles.css")
    # 夜间样式覆盖关键组件与两处长文
    for sel in [
        'html[data-theme="dark"]{',
        'html[data-theme="dark"] .app-header{',
        'html[data-theme="dark"] .search{',
        'html[data-theme="dark"] .tabbar{',
        'html[data-theme="dark"] .chronicle-doc{',
        'html[data-theme="dark"] .novel-doc{',
    ]:
        assert sel in styles


def test_web_me_clean_layout_and_privacy_v0920(client):
    """v0.92.0：「我的」页去掉三行冗余入口，隐私页用评论口吻引导并逐条切换。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # 1. 圈出的三行入口不再出现在「我的」页
    me = app[app.index("async function renderMe("):app.index("function openAccountSheet(")]
    assert "诗库 · 起树" not in me and "今日发现" not in me
    assert "row(ME_ICONS.journal" not in me and "row(ME_ICONS.discover" not in me
    # 2. 入口改为「隐私」，不再用「树」的说法
    assert "树的公开 / 私密" not in app
    assert '<span class="me-label">隐私</span>' in app
    assert "评论可见范围" in app
    # 3. 隐私弹层有提示引导、统计与「仅自己可见」按钮
    assert "这里是你写过的每一条评论" in app
    assert "privacy-tip" in app and ".privacy-tip{" in styles
    assert "仅自己可见" in app
    assert "privacy-stat" in app and ".privacy-stat{" in styles
    assert "vis-note" in app and ".vis-note{" in styles
    # 4. 工具行标签不折行（微信式一行三列）
    assert ".me-tool-label{" in styles and "white-space:nowrap" in styles.split(".me-tool-label{")[1].split("}")[0]


def test_web_subscribe_other_poet_v0952(client):
    """v0.95.2：「订阅其他诗人」置顶并带按钮，回车/点击都能用，自定义诗人可显示可取消。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    sub = app[app.index("function openSubscriptionSheet("):app.index("// 诗单详情")]
    # 1. 置顶的独立订阅区 + 显式按钮
    assert 'class="sub-add"' in sub and "data-custom-add" in sub and ">订阅</button>" in sub
    assert sub.index('class="sub-add"') < sub.index("经典选本与教材")
    assert ".sub-add{" in styles and ".sub-add-row .btn{" in styles
    # 2. keydown 事件委托挂在容器上（render 重建输入框也不失效），不再用旧的直接绑定
    assert "box.onkeydown" in sub and "event.target.closest('[data-custom]')" in sub
    assert "custom.onkeydown" not in sub
    assert "if (event.target.closest('[data-custom-add]')) { addCustom(); return; }" in sub
    # 3. 自定义诗人并入诗人选项，避免添加后看不见、无法取消
    assert "const poetNames = [...new Set([...SUBSCRIPTION_AUTHORS, ...poets, ...legacyPoets])];" in sub
    assert "已订阅 ${value}" in sub


def test_web_sub_chip_collection_label_v0953(client):
    """v0.95.3：顶部订阅标签把诗单 id 显示成中文名（小学必背而非 primary）。"""
    app = client.get("/app/app.js").text
    assert "const SUBSCRIPTION_BOOK_NAMES = Object.fromEntries(SUBSCRIPTION_BOOKS);" in app
    assert "(SUBSCRIPTION_BOOK_NAMES[s.value] || s.value)" in app


def test_web_all_verse_cards_show_next_lines_v0954(client):
    """v0.95.4：全站诗句卡统一带「接下来的两三句」淡色预览（订阅流也不再只有主句）。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    # poemCard 默认补后续句预览，传 preview 可覆盖
    pcard = app[app.index("function poemCard("):app.index("// 兼容薄包装")]
    assert "preview === undefined ? nextLinesPreview(item, 2) : preview" in pcard
    assert 'class="prev"' in pcard
    # 订阅流、我遇到的诗、索引、检索卡都显式带预览
    assert app[app.index("function verseCard("):app.index("// 「我遇到的诗」卡")].count("nextLinesPreview(item, 2)") == 1
    assert app[app.index("function poemEncounterCard("):app.index("// 诗句后续句预览")].count("nextLinesPreview(item, 2)") == 1
    assert "nextLinesPreview(item, 2)" in app[app.index("function idxPoemCard("):app.index("function indexHead(")]
    assert "nextLinesPreview(item, 2)" in app[app.index("function libraryCard("):app.index("/* ---------- 我的 ---------- */")]
    # 主题页树卡也统一带后续句预览（评论页两块只显示评论，不再显示下一句）
    for fn_name, end_marker in [
        ("function themeTreeCard(", "/* ---------- 树页"),
    ]:
        body = app[app.index(fn_name):app.index(end_marker)]
        assert "nextLinesPreview(" in body, fn_name
        assert 'class="prev"' in body, fn_name
    feed = app[app.index("function plazaItemHtml("):app.index("async function renderDiscoverPage(")]
    assert "nextLinesPreview(" not in feed
    col = app[app.index("function openCollectionSheet("):app.index("function libraryCard(")]
    assert "nextLinesPreview(it, 2)" in col and "col-item-prev" in col
    # 预览样式覆盖所有卡片容器
    assert ".poem .prev,.ftree .prev{" in styles and ".col-item-prev{" in styles


def test_web_float_write_and_people_tab_v01006(client):
    """v0.100.6 正中凸起 tab 换人物志；v0.100.9 移除侧边常驻写一句并还原左右留白。"""
    html = client.get("/app/").text
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 侧边常驻按钮已移除，页面左右留白还原；页内「写一句」入口仍可用
    assert 'id="float-write"' not in html and '.float-write{' not in styles
    assert "const floatWrite = " not in app
    assert ".page{padding:10px 13px 16px" in styles
    assert ".page.tree-page{padding:8px 8px 20px}" in styles
    assert 'data-compose' in app and "openWriteSheet({ mode: 'free' })" in app

    # 人物志 tab 高亮：人物志及其子页面都归 people，不再归 home
    sat = app[app.index("function setActiveTab(path)"):app.index("function goBack()")]
    assert "? 'home'" in sat and "? 'people'" in sat
    cond = sat.split("? 'home'")[1].split("? 'people'")[0]
    assert "path === '/people'" in cond
    for prefix in ("/people/", "/profile/", "/chronicle/", "/novel/", "/work/"):
        assert repr(prefix) in cond


def test_annotation_sheet_hides_quote_and_widens_input_v01010(client):
    """v0.100.10 划线评论弹层隐藏划线原文；v0.100.11 去掉标题与条数提示、主评论更显眼、输入框再加宽。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    sheet = app[app.index("async function openAnnotationSheet("):app.index("function itemHtml(")]
    body = app[app.index("function renderBody()"):app.index("async function load(")]
    assert "pn-quote" not in body and "rd-meta" not in body
    assert "还没有人评论，来写第一条" not in body
    assert 'class="pn-top"' in sheet and "这一句 · 评论" not in sheet
    assert ".pn-quote{" not in styles
    compose = styles[styles.index(".pn-compose{"):styles.index(".pn-compose textarea{")]
    assert "margin:0 -10px" in compose and "padding:10px 4px" in compose
    # 全站评论统一走 .cmt 规格（头像/昵称/时间/12px正文/诗句链接/线索chip/···菜单）
    assert ".pn-item:not(.pn-reply){" not in styles
    assert ".pn-item{padding:8px 2px}" in styles
    cmt_text = styles[styles.index(".cmt-text{"):styles.index(".cmt-hidden{")]
    assert "font-weight:600" not in cmt_text
    assert "function commentCard(item, opts = {})" in app
    assert "renderLinkedText(item.content, item.verse_links, item.anchor || null)" in app
    assert "clueChips(item.clues)" in app


def test_unified_comment_spec_everywhere_v01013(client):
    """v0.101.3：全站评论与回复共用一套图1规格，编辑输入共用同一套停笔识别组件。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 唯一共用实现
    assert app.count("function commentCard(item, opts = {})") == 1
    assert app.count("function bindCommentMenu(container, onAct)") == 1
    assert app.count("function detectBoxHtml()") == 1
    assert app.count("function bindDetectBox({ el, noteEl") == 1
    assert app.count("${renderLinkedText(item.content, item.verse_links, item.anchor || null)}") == 1
    assert app.count("clueChips(item.clues)") == 1
    assert app.count("commentCard(") == 6      # 1 定义 + 5 个展示点（v0.104.0 评论页改为讨论广场帖子流）
    assert app.count("detectBoxHtml()") == 10  # 1 定义 + 9 个正文输入点（统一识别）
    assert app.count("bindDetectBox({") == 10  # 1 定义 + 9 个正文输入点（统一识别）

    # 5 个展示点：树页、划线主评论+回复、共读、作者页、全诗弹层
    assert "return commentCard({ ...node, anchor }" in app
    assert "return commentCard(it, {" in app
    assert "commentCard(item, {" in app
    assert "commentMenuBtn('reply'" in app and "commentMenuBtn('edit'" in app
    assert "commentMenuBtn('delete'" in app
    assert "bindCommentMenu(body," in app and "bindCommentMenu(viewEl," in app

    # 图1规格：头像 / 昵称 / 时间 / 12px 正文 / 线索 chip / 「···」菜单
    assert '.cmt-avatar' in styles and '.cmt-more' in styles and '.cmt-menu' in styles
    cmt_text = styles[styles.index('.cmt-text{'):styles.index('.cmt-hidden{')]
    assert 'font-size:calc(12px' in cmt_text and 'line-height:1.5' in cmt_text
    assert 'font-weight:600' not in cmt_text
    assert '.cmt.acmt{' in styles and '.cmt-src,.cmt-edited{' in styles
    assert '.pn-item:not(.pn-reply){' not in styles
    assert '.rd-head{' not in styles and '.hl-text{' not in styles
    assert 'pn-quote' not in app

    # 编辑/回复/新建都走同一套 verse_links 提交
    assert "verse_links: links" in app
    assert "verse_links: editDetect ? editDetect.links() : undefined" in app


def test_comment_page_comment_only_and_valid_summary_cards_v01015(client):
    """v0.101.5：评论页摘要卡不显示诗句下一句；v0.104.0：改为讨论广场帖子卡，整卡可点走 data-card-href。"""
    app = client.get("/app/app.js").text

    # 讨论广场帖子卡：诗句引文/标题/正文摘要，不再带诗句后续句预览
    feed = app[app.index("function plazaItemHtml("):app.index("async function renderDiscoverPage(")]
    assert "nextLinesPreview(" not in feed and 'class="prev"' not in feed
    assert "pitem-poem" in feed and "pitem-foot" in feed

    # 摘要卡整卡可点改走 data-card-href，卡内线索 chip 的 <a> 不再与整卡 <a> 嵌套
    assert "tag: 'a'" not in app
    card = app[app.index("function commentCard(item, opts = {})"):app.index("function commentMenuBtn(")]
    assert "const href = opts.href || '';" in card
    assert 'data-card-href="${esc(href)}" role="link" tabindex="0"' in card
    assert "data-card-href=" in app and "opts.href" in app
    assert "event.target.closest('[data-card-href]')" in app
    assert "navigate(card.dataset.cardHref)" in app
    assert "!event.target.closest('a,button')" in app

    # 热门评论句卡诗句字号收敛，与卡片内评论正文/区块标题协调
    styles = client.get("/app/styles.css").text
    seed = styles[styles.index(".ftree-seed{"):styles.index(".ftree-meta{")]
    assert "font-size:calc(15px * var(--font-scale) * var(--viewport-scale));" in seed
    assert "letter-spacing:.6px;" in seed


def test_tree_action_binding_not_accumulated_v01020(client):
    """v0.102.0：viewEl 跨路由复用，评论/接力动作只能保留一份监听；否则点一次会弹出多张旧树的弹层。"""
    app = client.get("/app/app.js").text
    start = app.index("function bindCommentMenu(")
    block = app[start:start + 400]
    assert "container.__cmtOnAct = onAct;" in block
    assert "if (container.__cmtBound) return;" in block
    assert "container.__cmtBound = true;" in block
    assert "viewEl.__cmtOnAct = null;" in app


def test_comment_page_latest_and_home_my_entry_v01030(client):
    """v0.103.0：评论页最新；v0.104.0：讨论广场帖子流、首页入口直达「我参与的」。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 讨论广场：最新/热门排序切换、帖子卡带详情深链、右上角「我参与的」
    page = app[app.index("async function renderDiscover("):app.index("/* ---------- 我参与的 ---------- */")]
    assert 'data-plaza-sort="new"' in page and 'data-plaza-sort="hot"' in page
    assert 'href="#/discover/mine"' in page and "我参与的 ›" in page
    card = app[app.index("function plazaItemHtml("):app.index("function plazaItemsHtml(")]
    assert "data-card-href" in card and "/post/${encodeURIComponent(post.tree_id)}" in card
    assert "reply_count" in card and "last_active_at" in card
    mine = app[app.index("function drawDiscussionsMine("):app.index("async function renderDiscoverMine(")]
    assert "data-mine-tab" in mine and "我发的帖" in mine and "我的回复" in mine

    # 首页写想法：底部左侧入口直达「我参与的」，可看自己写的想法和评论
    home = app[app.index("async function renderHome("):app.index("const writeEl = $('#home-write-input'")]
    assert '<a class="write-mine" id="home-write-mine" href="#/discover/mine">我写的想法和评论 ›</a>' in home
    assert ".write-foot{display:flex;align-items:center;justify-content:space-between;" in styles
    assert ".write-mine{" in styles


def test_discussions_plaza_v01040(client):
    """v0.104.0：讨论广场前端契约——帖子详情/楼中楼、纯文字帖公开、仅自己可见、我参与的。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 路由：帖子详情 / 我参与的；底栏在详情页隐藏、换底部回帖栏
    route = app[app.index("async function route("):app.index("async function refreshCurrent(")]
    assert "path === '/discover/mine'" in route and "path.startsWith('/post/')" in route
    assert "document.body.classList.remove('post-open');" in app
    assert "body.post-open .tabbar{display:none}" in styles
    assert ".post-reply-bar{" in styles and ".reply{" in styles and ".subs{" in styles

    # v0.104.2：讨论页顶部收敛——去掉副标题；诗句引文用站内正文无衬线字体
    assert "plaza-sub" not in app[app.index("async function renderDiscover("):app.index("/* ---------- 我参与的 ---------- */")]
    assert ".pitem{" in styles and ".pitem-poem{" in styles
    assert ".vquote" not in styles

    # 帖子详情：主帖 + 楼层 + 楼中楼 + 直接回帖
    post = app[app.index("function drawPost("):app.index("async function renderPost(")]
    # v0.104.4：详情页挂诗区复用树页诗卡（居中诗题 + 朝代·作者 + 整诗分行），去掉逐句一行的大字引用块
    assert "post-poem-card" in post and "root-poem" in post and "bylineChips" in post
    assert "vquote" not in post and "pf-from" not in post
    assert ".post-poem-card{" in styles
    assert "postMainNode(tree)" in post and "postFloors(tree, main)" in post
    assert 'class="floor"' in app and "楼中楼" not in app
    assert "data-reply-to=" in app and "回复 @${replyTarget.name}：" in app
    assert 'id="post-reply-input"' in post and 'id="post-reply-send"' in post
    assert 'data-back-to="/discover"' in post
    assert "poem-title" in post and "byline" in post
    # v0.104.5：作者行移到正文之后（post-byline），不再占顶部空间
    assert 'class="p-head post-byline"' in post
    # v0.104.9：详情页诗卡回到正文上面（列表仍正文为主）
    assert post.index("post-poem-card") < post.index('class="pf-text"') < post.index('class="p-head post-byline"')
    assert "</article>\n    ${verse}" not in post
    assert ".post-full .post-byline{" in styles
    # v0.104.6：帖子正文为主体，挂诗退为次要（列表一条朱砂细线引用，详情整首诗卡在正文上面）
    plaza_card = app[app.index("function plazaItemHtml("):app.index("function plazaItemsHtml(")]
    assert "pitem-poem" in plaza_card and "${title}${body}${poem}${foot}" in plaza_card
    assert "pa-lab" not in plaza_card
    # v0.105.0：挂诗引用完整换行显示；无回复只写「暂无回复」，不重复文案
    assert ".pitem{" in styles and ".ptab.on::after{" in styles
    poem_css = styles[styles.index(".pitem-poem{"):styles.index(".pitem-poem .pp-line{")]
    assert "text-overflow:ellipsis" not in poem_css and "white-space:nowrap" not in poem_css
    src_css = styles[styles.index(".pitem-poem .pp-src{"):styles.index(".pitem-poem .pp-src{") + 120]
    assert "margin-left:5px" in src_css and "color:var(--ink-3)" in src_css
    assert "还没有回复" not in plaza_card and "来抢沙发" not in plaza_card and "暂无回复" in plaza_card
    # v0.104.8：红色留给诗句——挂诗行诗句标红加重，头像改中性色
    assert "color:var(--accent);font-weight:600;letter-spacing:.3px" in styles[styles.index(".pitem-poem .pp-line{"):styles.index(".pitem-poem .pp-src{")]
    ava = styles[styles.index(".pitem-ava{"):styles.index(".pitem-name{")]
    assert "accent" not in ava and "var(--co)" not in ava
    # 公开纯文字帖从 /tree 进入也走帖子详情
    tree_fn = app[app.index("async function renderTree("):app.index("function drawTree(")]
    assert "tree.visibility === 'public' && !(tree.root && tree.root.verse_id)" in tree_fn and "drawPost(tree);" in tree_fn

    # 写想法弹层：公开到广场 / 仅自己可见；纯文字帖新建空根公开树
    write = app[app.index("function openWriteSheet("):app.index("// 兼容旧入口名")]
    assert "const freeCompose = !editNode && !tree && mode === 'free';" in write
    assert 'data-vis="public"' in write and 'data-vis="private"' in write
    assert "谁能看到" in write and "仅自己可见" in write
    assert "st.visibility === 'private' ? '只存给自己' : '发到讨论广场'" in write
    assert "body: { root_verse_id: '', visibility: 'public' }," in write
    assert "已发到讨论广场" in write and "已存为私密想法" in write
    assert ".write-vis{" in styles and ".write-vis-note{" in styles
    assert "公开到广场：不挂诗，按纯文字帖发。" in write

    # 我参与的：我发的帖 / 我的回复
    mine = app[app.index("async function renderDiscoverMine("):app.index("/* ---------- 帖子详情")]
    assert "api('/me/discussions')" in mine and 'data-back-to="/discover"' in mine
    assert "function plazaReplyItem(" in app and 'data-card-href="/post/' in app


def test_discussions_plaza_layout_v01050(client):
    """v0.105.0：讨论广场主页面改为首页区块白卡 + 扁平条目；详情页与「我参与的」保持 v0.104.10 原样。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    # 主页面：整页收进一张区块白卡，红竖条标题 + 红胶囊按钮 + 下划线页签 + 灰字「我参与的」
    page = app[app.index("async function renderDiscover("):app.index("/* ---------- 我参与的 ---------- */")]
    assert '<section class="hb plaza-box${plazaTab === \'topics\' ? \' plaza-topics\' : \'\'}"' in page
    assert '<h2>讨论广场</h2>' in page and 'class="plaza-write" type="button" data-compose' in page
    assert '<div class="plaza-tabs">' in page and 'class="ptab' in page
    assert 'href="#/discover/mine"' in page and "我参与的 ›" in page
    assert 'class="plaza-list" id="plaza-list"' in page
    assert "plazaItemsHtml(listEl.__posts)" in page
    # v0.107.0：待续话题不再套卡片框（框中框），容器收窄、话题平铺分隔线
    assert "classList.toggle('plaza-topics', plazaTab === 'topics')" in page
    assert ".plaza-box.plaza-topics{padding:11px 4px 5px}" in styles
    assert ".plaza-topics .tp-card{background:none;border:0;border-top:1px solid var(--line)" in styles
    assert ".plaza-topics .tp-card.tp-open{border-left:3px solid var(--accent);padding-left:9px}" in styles

    # 扁平条目：正文最多 3 行，挂诗改朱砂细线引用（去「挂」标签），无回复写「暂无回复」
    item = app[app.index("function plazaItemHtml("):app.index("async function renderDiscoverPage(")]
    assert 'class="pitem"' in item and 'data-card-href="${href}"' in item
    assert "${title}${body}${poem}${foot}" in item
    assert '<span class="pp-line">' in item and '<span class="pp-src">' in item
    assert "pa-lab" not in item and "来抢沙发" not in item and "暂无回复" in item
    assert "plazaItemsHtml(posts)" in item

    assert ".plaza-box{padding:11px 12px 5px}" in styles
    assert ".plaza-box .plaza-write{" in styles and "background:var(--accent);color:#fff" in styles
    assert ".ptab.on::after{" in styles and ".pitem{" in styles
    assert "-webkit-line-clamp:3" in styles[styles.index(".pitem-body{"):styles.index(".pitem-poem{")]
    assert "border-left:2px solid var(--accent-soft)" in styles[styles.index(".pitem-poem{"):styles.index(".pitem-foot{")]
    assert ".pitem-poem::after{display:none}" in styles
    assert ".plaza-box .empty-box{border:none;background:none" in styles

    # 详情页保持原样：仍用 post-poem-card / pf-text / post-byline / post-reply-bar
    post = app[app.index("function drawPost("):app.index("async function renderPost(")]
    assert "post-poem-card" in post and 'class="pf-text"' in post and 'class="p-head post-byline"' in post
    assert 'id="post-reply-input"' in post


def test_discussions_mine_layout_v010414(client):
    """v0.104.14：「我参与的」与广场主页面统一为区块白卡 + 扁平条目，删掉副标题废话。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text

    mine = app[app.index("function drawDiscussionsMine("):app.index("async function renderDiscoverMine(")]
    assert '<section class="hb plaza-box">' in mine
    assert '<h2>我参与的</h2>' in mine and 'class="plaza-write" type="button" data-compose' in mine
    assert '<div class="plaza-tabs">' in mine and 'class="ptab' in mine
    assert 'href="#/discover"' in mine and "‹ 讨论广场" in mine
    assert 'class="plaza-list"' in mine and "plazaItemHtml" in mine and "plazaReplyItem" in mine
    # 副标题与旧页面头/独立卡片容器均已移除
    assert "plaza-sub" not in app and "你发的帖子，和你回过的帖" not in app
    assert "plaza-head" not in app and "plaza-bar" not in app and "mine-reply" not in app
    assert "plazaPostCard" not in app and "plazaListHtml" not in app

    # 我的回复条目走同一套扁平条目结构
    reply = app[app.index("function plazaReplyItem("):app.index("function drawDiscussionsMine(")]
    assert 'class="pitem"' in reply and 'data-card-href="/post/' in reply
    assert 'class="pitem-head"' in reply and 'class="pitem-body"' in reply and 'class="pitem-src"' in reply

    assert ".pitem-src{" in styles and ".pitem-src b{" in styles
    assert ".plaza-head{" not in styles and ".post-card{" not in styles and ".mine-reply{" not in styles
    assert ".p-anchor{" not in styles and ".p-rep{" not in styles and ".p-foot{" not in styles


def test_post_detail_body_font_v010413(client):
    """v0.104.13：帖子详情正文字号收敛到 13px（原 14px 偏大），行高同步收紧。"""
    styles = client.get("/app/styles.css").text
    pf = styles[styles.index(".pf-text{"):styles.index(".pf-text{") + 170]
    assert "font-size:calc(13px * var(--font-scale) * var(--viewport-scale))" in pf
    assert "line-height:1.78" in pf


def test_bottom_safe_area_v010415(client):
    """v0.104.15：贴底元素给系统手势条留兜底高度，不再压住底栏 tab 与回帖栏。"""
    styles = client.get("/app/styles.css").text
    tabbar = styles[styles.index(".tabbar{"):styles.index(".tab{")]
    assert "padding:5px 0 max(16px,env(safe-area-inset-bottom,0px))" in tabbar
    bar = styles[styles.index(".post-reply-bar{"):styles.index(".post-reply-bar input{")]
    assert "padding:8px 12px max(16px,env(safe-area-inset-bottom,0px))" in bar
    assert "padding-bottom:calc(78px + env(safe-area-inset-bottom,0px))" in styles
    assert ".page.post-page{padding-bottom:calc(112px + env(safe-area-inset-bottom,0px))}" in styles


def test_desktop_home_layout_v010416(client):
    """v0.104.16：桌面首页收成居中窄栏，人物志网格不再被拉伸成大片空白。"""
    styles = client.get("/app/styles.css").text
    rule = styles[styles.index("v0.104.16"):]
    assert "body.on-home .home-page{width:100%;max-width:760px;margin:0 auto;padding:16px 0 32px}" in rule
    assert "body.on-home #home-people-box{flex:none}" in rule
    assert "body.on-home #home-people-box .people-grid{flex:none;grid-auto-rows:auto}" in rule
    # 手机端不受影响：规则都在桌面断点内
    assert rule.index("@media(min-width:820px)") < rule.index("body.on-home .home-page{")


def test_echo_s2_assets(client):
    """「回响」S2：待续主轴与三块辅线的前端逻辑、样式与接口均在位。"""
    app = client.get("/app/app.js").text
    styles = client.get("/app/styles.css").text
    for needle in (
        "/me/pending", "/me/echo", "/me/links", "/me/taste",
        "/echo/pending", "/echo/first", "ecRenderTreePend", "ecPostAnswer",
    ):
        assert needle in app
    assert "ecLoad(body, myEpoch, isNew)" in app
    assert ".ec-main{" in styles and ".ec-pend-q{" in styles and ".ec-tree-card{" in styles
    assert "--subtle:#faf6ef" in styles and "--subtle:#241f19" in styles
    # 回归：辅线区块不能用 .sub，否则撞上回复楼层的全局 .sub{display:flex}
    assert 'class="ec-sec sub"' not in app
    assert ".ec-sec{display:block;min-width:0" in styles
    # 回归：待续展开/补一句的键必须统一为稳定字符串 id，不能混用数字索引
    assert "const key = String(i);" in app
    assert "ecPendingHtml(p, p.id, true)" in app
    assert "data-ec-topics" in app  # 我的诗路收成一行，待续归位到讨论广场
    assert "const key = String(pend.dataset.ecPend);" in app
    assert "const key = String(send.dataset.ecSend);" in app
    # 回归：带 data-verse-id 的诗句按钮不能被全局 button 拦截挡住弹层
    assert "if (btn && !btn.matches('[data-verse-id]')) return;" in app


def test_every_body_textarea_shares_unified_detection(client):
    """全局正文输入必须共用停笔识别区；只有意见反馈等非正文输入单独例外。"""
    import re

    app = client.get("/app/app.js").text
    for m in re.finditer(r"<textarea", app):
        tag = app[m.start():m.start() + 140].split(">")[0]
        if "fb-content" in tag or "we-detect-proxy" in tag:
            continue
        ctx = app[max(0, m.start() - 300):m.start() + 700]
        assert "detectBoxHtml()" in ctx, tag
    # 作品就地编辑的 contenteditable 段落：同一模板内必须挂统一识别区
    ce = app.index('contenteditable="true"')
    assert "detectBoxHtml()" in app[ce:ce + 4000]
