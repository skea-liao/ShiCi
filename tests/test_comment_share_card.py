"""评论分享为图片：全站统一入口、诗句全文（过长后略）与导出交互的契约。"""


def test_comment_share_card_assets_and_behavior(client):
    html = client.get("/app/index.html").text
    app = client.get("/app/app.js").text
    card = client.get("/app/share-card.js").text
    styles = client.get("/app/styles.css").text

    # 独立模块与版本戳同步预加载
    assert "./share-card.js?v=" in html
    assert "./share-card.js?v=" in app
    assert "import { openShareCard } from './share-card.js?v=" in app
    assert html.count("?v=0.100.") >= 5

    # 全站统一入口：只有 commentCard 一处生成分享按钮，所有评论卡都带分享键
    assert app.count('<button class="cmt-share" type="button" data-act="share"') == 1
    assert app.count("function registerCommentShare(data)") == 1
    assert 'data-share-key="${esc(shareKey)}"' in app
    assert "if (act === 'share') return;" in app
    assert "commentShareRegistry.get(card.dataset.shareKey)" in app
    assert "if (data) openShareCard({ ...data, simplified: session.script === 'simplified' });" in app
    assert "poem: tree.root || null," in app
    # 显眼的朱砂胶囊按钮：带「分享图片」文案，落在正文下方操作行（与线索 chip 同行）
    assert "<span>分享图片</span></button>" in app
    assert '<div class="cmt-foot">${clueChips(item.clues)}${shareBtn}</div>' in app

    # 繁简统一：复用站内异体字规范化与 t2s 映射，默认简体、跟随站内偏好
    assert "import { T2S } from './t2s.js?v=" in card
    assert "import { normalizeText } from './variants.js?v=" in card
    assert "function cardText(value, simplified = true)" in card
    assert "function normalizeShareData(raw)" in card

    # 诗句全文：优先锚点/引用诗，取 /poems/{id} 全文；过长按行数与字数截断标「后略」
    assert "const API = '/api/v1';" in card
    assert "await fetch(`${API}/poems/${encodeURIComponent(poemId)}`)" in card
    assert "async function searchPoemByTitle(title, author)" in card
    assert "data.anchor?.poem_id" in card and "links[0]?.poem_id" in card
    assert "MAX_POEM_LINES = 24" in card and "MAX_POEM_CHARS = 180" in card
    assert "MAX_LINE_CHARS = 14" in card
    assert "后略（全诗共 ${poemSel.total} 句）" in card
    assert "selectPoemLines(poem.paragraphs)" in card
    # 逐句短句按标点合并排版，避免《如梦令》因行数虚高被误截断
    assert "if (buf && (bufEnds || tooLong))" in card
    # 顶部「一句一世界」，去掉顶部「评」印章；底部改为品牌两句，不显示来源与保存提示
    assert "ctx.fillText('一句一世界', contentX, y);" in card
    assert "'评'" not in card
    assert "诗词互联 · 一句一世界" not in card
    # 全卡统一左右对齐网格：顶栏、评论、线索、落款同起于 contentX，印章与两行文案垂直居中
    assert "ctx.fillText('以诗达意，以文会友', contentX, footY + 2);" in card
    assert "ctx.fillText('93万首诗词，随便查', contentX, footY + 23);" in card
    assert "seal(ctx, cardX + cardW - INNER - 26, footY + 5, 26, '诗');" in card
    assert "wrapText(ctx, commentShown, contentW)" in card
    assert "drawRichLine(ctx, line, contentX, y, contentW, shifted" in card
    assert "let cx = contentX;" in card
    assert "sourceText(" not in card
    assert "长按保存，回站内读全诗与更多评论" not in card

    # 视觉：宣纸风 2x 高清长图，诗句标红加粗、评论正文标红保持常规
    assert "const DPR = 2;" in card
    assert "ctx.scale(DPR, DPR)" in card
    assert "findPhraseRanges(line, linkPhrases)" in card
    assert "const allRanges = directRanges.length ? directRanges : bodyRanges;" in card
    # 标红整句连标点着色，标点不独占一行，且按原文下标映射高亮区间避免换行错位
    assert "function expandPunctuation(ranges, text)" in card
    assert "return expandPunctuation(mergeRanges(ranges), text);" in card
    assert "const NO_LINE_START = " in card
    assert "lines.push({ text: line.slice(0, -1), start });" in card
    assert "base += raw.length + 1;" in card
    assert "for (const { text: line, start } of commentLines)" in card
    assert "for (const { text: line } of titleLines)" in card
    assert "const poemBoldFont = `700 15.5px ${SERIF}`;" in card
    assert "align: 'center', font: poemFont, accentFont: poemBoldFont" in card
    assert "ctx.font = p.hi ? accentFont : font;" in card
    assert "font: bodyFont,\n      color: C.ink," in card
    assert "seal(ctx," in card
    assert "canvas.toDataURL('image/png')" in card

    # 预览与导出：长按保存 + 下载按钮 + 支持时系统分享
    assert ".share-overlay" in styles and ".share-img" in styles and ".cmt-share" in styles
    assert ".cmt-foot{" in styles and "border-radius:14px" in styles
    assert "background:linear-gradient(180deg,#fbece4" in styles
    assert "长按图片保存" in card
    assert "data-share-download" in card and "a.download" in card
    assert "navigator.canShare" in card and "navigator.share({ files: [file]" in card
