/* 诗词互联 · 添加到桌面（PWA）引导逻辑，无构建原生 ES 模块 */

let deferredPrompt = null;
let installed = false;

const isStandalone = () =>
  window.matchMedia('(display-mode: standalone)').matches ||
  window.matchMedia('(display-mode: minimal-ui)').matches ||
  window.navigator.standalone === true;

const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) ||
  (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

/**
 * 识别内置（套壳）浏览器：微信、QQ、微博、抖音等。
 * 这类 WebView 不支持 PWA 安装，其「添加到桌面」只是网页快捷方式。
 * 返回 'wechat' | 'qq' | 'weibo' | 'douyin' | 'other' | null。
 */
export function inAppBrowser() {
  const ua = navigator.userAgent.toLowerCase();
  if (/micromessenger/.test(ua)) return 'wechat';
  if (/qq\//.test(ua) || /mqqbrowser/.test(ua)) return 'qq';
  if (/weibo/.test(ua)) return 'weibo';
  if (/douyin|aweme|tiktok/.test(ua)) return 'douyin';
  // 常见通用 App 内 WebView 标记
  if (/;.*\s(baiduboxapp|ucbrowser| Quark|alipayclient|dingtalk)/i.test(ua)) return 'other';
  return null;
}

/**
 * 初始化：捕获浏览器的「可安装」事件，并在已以桌面 App 运行时标记 installed。
 * 需在页面脚本加载早期调用。
 */
export function initPWA() {
  installed = isStandalone();
  window.addEventListener('beforeinstallprompt', (event) => {
    // 阻止 Chrome 自带的迷你安装条，改由应用内按钮触发，体验统一
    event.preventDefault();
    deferredPrompt = event;
    window.dispatchEvent(new CustomEvent('shici:installable', { detail: { canInstall: true } }));
  });
  window.addEventListener('appinstalled', () => {
    installed = true;
    deferredPrompt = null;
    window.dispatchEvent(new CustomEvent('shici:installable', { detail: { canInstall: false } }));
  });

  // 注册 Service Worker，补齐 PWA 完整性信号（失败不影响主应用）
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('./sw.js', { scope: './' }).catch(() => {});
    });
  }
}

/** 当前是否已在桌面 App（standalone）模式运行 */
export function isInstalled() {
  return installed || isStandalone();
}

/** 是否具备「一键安装」条件（Android / Chrome 捕获到 beforeinstallprompt） */
export function canPromptInstall() {
  return !!deferredPrompt && !isInstalled();
}

/**
 * 触发安装。返回：
 *  - 'native'  已调起原生安装流程（Android/Chrome）
 *  - 'ios'     需引导用户手动「分享 → 添加到主屏幕」（iOS）
 *  - 'inapp'   微信/QQ 等内置浏览器，需先在浏览器中打开
 *  - 'unsupported' 当前浏览器不支持
 */
export async function promptInstall() {
  if (isInstalled()) return 'installed';
  if (inAppBrowser()) return 'inapp';
  if (deferredPrompt) {
    try {
      deferredPrompt.prompt();
      const choice = await deferredPrompt.userChoice;
      deferredPrompt = null;
      return choice && choice.outcome === 'accepted' ? 'native' : 'dismissed';
    } catch {
      deferredPrompt = null;
      return 'unsupported';
    }
  }
  if (isIOS()) return 'ios';
  return 'unsupported';
}

export { isIOS };
