"""v0.7.1 页面原型冒烟测试：静态站点挂载与入口重定向。"""

from __future__ import annotations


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


def test_web_unknown_asset_returns_404(client):
    response = client.get("/app/not-a-real-file.js")
    assert response.status_code == 404
