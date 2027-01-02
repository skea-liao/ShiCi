"""评论分享为图片：全站统一入口、诗句全文（过长后略）与导出交互的契约。"""

from pathlib import Path


def test_comment_share_card_assets_and_behavior(client):
    html = client.get("/app/index.html").text
    app = client.get("/app/app.js").text
    card = client.get("/app/share-card.js").text
    styles = client.get("/app/styles.css").text
    version = (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()

    # 独立模块与版本戳同步预加载
    assert "./share-card.js?v=" in html
    assert "./share-card.js?v=" in app
    assert "import { openShareCard } from './share-card.js?v=" in app
    assert html.count(f"?v={version}") >= 5

    # 全站统一入口：只有 commentCard 一处生成分享按钮，所有评论卡都带分享键
    assert app.count('<button class="cmt-share" type="button" data-act="share"') == 1
    assert app.count("function registerCommentShare(data)") == 1
    assert 'data-share-key="${esc(shareKey)}"' in app
    assert "if (act === 'share') return;" in app
    assert "commentShareRegistry.get(card.dataset.shareKey)" in app
    assert "if (data) openShareCard({ ...data, simplified: session.script === 'simplified' });" in app
    assert "poem: tree.root || null," in app
    # 轻量小图标：无文字，紧挨「···」放在评论头部，不抢正文
    assert "<span>分享图片</span>" not in app
    assert '<span class="cmt-head-acts">${starBtn}${shareBtn}${hasMenu ?' in app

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
    # 组诗合集（《归园田居五首》等）按服务端 stanzas 精确分首，只取引用句所在那一首并补「·其N」
    assert "function selectSeriesPoem(poem, linkPhrases)" in card
    assert "(Array.isArray(poem?.stanzas) ? poem.stanzas : [])" in card
    assert "stanzas: (Array.isArray(p.stanzas) ? p.stanzas : [])" in card
    assert "const seriesSel = selectSeriesPoem(poem, linkPhrases);" in card
    assert "const poemSel = seriesSel || selectPoemLines(poem.paragraphs);" in card
    assert "const suffix = label && !/其[一二三四五六七八九十]/.test(title) ? `·${label}` : '';" in card
    assert "…… 后略（这一首共 ${poemSel.total} 句）" in card
    # 逐句短句按标点合并排版，避免《如梦令》因行数虚高被误截断
    assert "if (buf && (bufEnds || tooLong))" in card
    # 顶部「一句一世界」，去掉顶部「评」印章；底部改为品牌两句，不显示来源与保存提示
    assert "ctx.fillText('一句一世界', contentX, y);" in card
    assert "'评'" not in card
    assert "诗词互联 · 一句一世界" not in card
    # 全卡统一左右对齐网格：顶栏、评论、线索同起于 contentX；落款左侧文案 + 印章，右侧二维码
    assert "ctx.fillText('以诗达意，以文会友', contentX, textTop);" in card
    assert "ctx.fillText('93万首诗词，随便查', contentX, textTop + 22);" in card
    assert "seal(ctx, contentX + brandW + 14, textTop + 4, 26, '诗');" in card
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
    assert ".cmt-head-acts{" in styles and "gap:2px" in styles
    assert ".cmt-share svg{width:14px;height:14px}" in styles
    assert "长按图片保存" in card
    assert "data-share-download" in card and "a.download" in card
    assert "navigator.canShare" in card and "navigator.share({ files: [file]" in card


def test_comment_share_card_qr_and_full_sentence_highlight(client):
    """分享图：右下角站点二维码（扫码进站）与半句引用扩展到完整句标红。"""
    import pathlib
    import re

    card = client.get("/app/share-card.js").text

    # 半句引用（如「国破山河在」）在诗句全文中扩展到所在完整句标红；
    # 评论正文继续只标用户实际写下的引用，不扩句。
    assert "const SENTENCE_END = /[。！？!?；;]/;" in card
    assert "function expandRangesToSentence(text, ranges)" in card
    assert "const ranges = expandRangesToSentence(line, findPhraseRanges(line, linkPhrases));" in card
    assert "const directRanges = findPhraseRanges(commentShown, linkPhrases);" in card
    # 引用已带句末标点时不向左带红上一句
    assert "if (!closed) {" in card
    assert "while (a > 0 && !SENTENCE_END.test(text[a - 1])) a--;" in card
    assert "while (b < text.length && !SENTENCE_END.test(text[b])) b++;" in card

    # 二维码：内嵌 25×25 矩阵，深墨逐格绘制在白底圆角块上，下方「扫码进站」
    assert "const SHARE_QR = [" in card
    assert "// 分享图右下角二维码：内容为站内网址 http://101.34.205.36:8100/app/" in card
    assert "25×25 模块、ECC M，由 scripts/gen_share_qr.py 生成" in card
    rows = re.findall(r"^  '([01]{25})',$", card, re.M)
    assert len(rows) == 25
    assert "const QR_SIZE = 62.5;" in card and "const QR_PAD = 3.5;" in card
    assert "const FOOT_H = 136;" in card
    assert "function drawShareQr(ctx, x, y, size)" in card
    assert "for (let r = 0; r < n; r++)" in card and "if (row[c] === '1') ctx.fillRect(" in card
    assert "drawShareQr(ctx, qrBoxX + QR_PAD, qrBoxY + QR_PAD, QR_SIZE);" in card
    assert "ctx.fillStyle = C.qrPaper;" in card and "ctx.fillStyle = C.qrInk;" in card
    assert "ctx.fillStyle = C.ink2;" in card
    assert "ctx.font = `700 10px ${SANS}`;" in card
    assert "ctx.fillText('扫码进站', qrBoxX + QR_BOX / 2, qrBoxY + QR_BOX + 6);" in card
    assert "const qrBoxX = contentX + contentW - QR_BOX;" in card
    assert "+ FOOT_H" in card

    # 生成脚本：换网址（如正式域名）时重跑生成新矩阵
    script = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "gen_share_qr.py"
    assert script.exists()
    src = script.read_text(encoding="utf-8")
    assert "ERROR_CORRECT_M" in src and "DEFAULT_URL" in src
    assert "http://101.34.205.36:8100/app/" in src
