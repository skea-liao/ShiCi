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
    assert "if (data) openShareCard(data);" in app
    assert "poem: tree.root || null," in app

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
    # 顶部「一句一世界」，去掉顶部「评」印章与底部重复落款
    assert "ctx.fillText('一句一世界', contentX, y);" in card
    assert "'评'" not in card
    assert "诗词互联 · 一句一世界" not in card

    # 视觉：宣纸风 2x 高清长图，诗句与评论正文里引用的诗句都朱砂标红
    assert "const DPR = 2;" in card
    assert "ctx.scale(DPR, DPR)" in card
    assert "findPhraseRanges(line, linkPhrases)" in card
    assert "const allRanges = directRanges.length ? directRanges : bodyRanges;" in card
    assert "sourceText(data, poem)" in card
    assert "seal(ctx," in card
    assert "canvas.toDataURL('image/png')" in card

    # 预览与导出：长按保存 + 下载按钮 + 支持时系统分享
    assert ".share-overlay" in styles and ".share-img" in styles and ".cmt-share" in styles
    assert "长按图片保存" in card
    assert "data-share-download" in card and "a.download" in card
    assert "navigator.canShare" in card and "navigator.share({ files: [file]" in card
