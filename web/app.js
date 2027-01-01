/* 诗词互联 · 页面原型与手机端交互（无构建、原生 ES 模块） */

import { T2S } from './t2s.js?v=0.107.2';
import { normalizeText } from './variants.js?v=0.107.2';
import { initPWA, isInstalled, promptInstall, inAppBrowser } from './pwa.js?v=0.107.2';
import { openShareCard } from './share-card.js?v=0.107.2';

const API = '/api/v1';

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const viewEl = $('#view');
const toastEl = $('#toast');
const globalQ = $('#global-q');

// 字号档位：以旧版 116% 为新标准（视觉系数 FONT_BASE = 1.16，老用户字号不跳变），
// 档位按相对标准 ±10% 等比增减，标准居中；界面百分比也以新标准为 100%。
const FONT_BASE = 1.16;
const FONT_SCALES = [0.80, 0.90, 1, 1.10, 1.20, 1.30];
const FONT_LABELS = ['很小', '偏小', '标准', '偏大', '较大', '很大'];
const FONT_STEP_KEY = 'shici.fontStepV2';
const LEGACY_FONT_SCALES = [0.85, 0.92, 1, 1.08, 1.16, 1.25];

function initialFontStep() {
  const clamp = (n) => Math.max(0, Math.min(FONT_SCALES.length - 1, n));
  const v2 = parseInt(localStorage.getItem(FONT_STEP_KEY), 10);
  if (Number.isFinite(v2)) return clamp(v2);
  // 老用户按旧档位对应的视觉系数迁到最接近的新档：旧 116% 精确落到新标准档
  const v1 = parseInt(localStorage.getItem('shici.fontStep'), 10);
  if (Number.isFinite(v1)) {
    const legacy = LEGACY_FONT_SCALES[clamp(v1)];
    let best = 2;
    let diff = Infinity;
    FONT_SCALES.forEach((s, i) => {
      const d = Math.abs(FONT_BASE * s - legacy);
      if (d < diff) { diff = d; best = i; }
    });
    localStorage.setItem(FONT_STEP_KEY, String(best));
    return best;
  }
  localStorage.setItem(FONT_STEP_KEY, '2');
  return 2;
}

const session = {
  token: localStorage.getItem('shici.token') || '',
  user: readJSON('shici.user'),
  script: localStorage.getItem('shici.script') || 'simplified', // simplified | traditional
  theme: localStorage.getItem('shici.theme') === 'dark' ? 'dark' : 'light', // light | dark
  fontStep: initialFontStep(),
  // 管理后台令牌仅存 sessionStorage：关掉页面即失效，不污染普通登录态
  adminToken: (() => { try { return sessionStorage.getItem('shici.adminToken') || ''; } catch (_) { return ''; } })(),
};

function applyFontScale() {
  document.documentElement.style.setProperty('--font-scale', String(FONT_BASE * FONT_SCALES[session.fontStep]));
  const label = $('#font-scale-label');
  if (label) label.textContent = `${FONT_LABELS[session.fontStep]} · ${Math.round(FONT_SCALES[session.fontStep] * 100)}%`;
}

function adjustFontScale(delta) {
  const next = Math.max(0, Math.min(FONT_SCALES.length - 1, session.fontStep + delta));
  if (next === session.fontStep) {
    toast(delta < 0 ? '已是最小字号' : '已是最大字号');
    return;
  }
  session.fontStep = next;
  localStorage.setItem(FONT_STEP_KEY, String(next));
  applyFontScale();
}

// 尽早应用，避免首屏闪一下默认字号与日间模式
applyFontScale();
applyTheme();

// 单独收录的年谱长卷（原样排版静态片段），按作者映射到路由 slug
const CHRONICLE_SLUGS = { '苏轼': 'sushi' };
// 单独收录的长篇小说（按章分批加载的静态片段），按作者映射到路由 slug
const NOVEL_SLUGS = { '辛弃疾': 'xinqiji' };
const NOVEL_META = {
  xinqiji: { title: '刀与词 · 稼轩自叙', sub: '四卷四十章 · 约 19.9 万字 · 第一人称长篇小说' },
};
// 人物志自定义素材扩展位：某位人物另有专题/图文/影像等资料时，按作者名登记
// { kind, title, sub, cta, href }，renderPerson 会与长文、年谱、全部诗作一并展示。
const PEOPLE_EXTRA_MATERIALS = {};

// 按人物已收录资料生成互跳链接：长文 / 年谱 / 小说 / 诗作；exclude 为当前所在页，不重复给自身链接。
// 长文看 /profiles，年谱看 CHRONICLE_SLUGS，小说看 NOVEL_SLUGS；日后新增资料只需补这几处，各页自动长出链接。
function personMaterialLinks(author, profs, exclude = '') {
  const key = String(author || '').trim();
  const items = [];
  if ((profs || []).some((p) => p.author === key || p.id === key)) {
    items.push({ kind: '长文', label: '长文', href: `#/profile/${encodeURIComponent(key)}` });
  }
  if (CHRONICLE_SLUGS[key]) {
    items.push({ kind: '年谱', label: '年谱', href: `#/chronicle/${esc(CHRONICLE_SLUGS[key])}` });
  }
  if (NOVEL_SLUGS[key]) {
    items.push({ kind: '小说', label: '小说', href: `#/novel/${esc(NOVEL_SLUGS[key])}` });
  }
  items.push({ kind: '诗作', label: '诗作', href: `#/author/${encodeURIComponent(key)}` });
  return items.filter((it) => it.kind !== exclude);
}

// 灵感页常驻人物志展示：直接摘苏轼长文「黄州」段原文（与 server/profiles_data.py 一致）
const PEOPLE_FEATURE_EXCERPT = '黄州团练副使是有职无事的闲官。苏轼把每月的钱分成三十份挂在屋梁上，每天用画叉挑一份下来用。元丰四年（1081），故人马正卿替他向郡里求得城东一块荒废的营地，他带着家人开荒种地，自号东坡居士；元丰五年（1082）二月筑雪堂。';

// 人物志列表固定人序与代表句；长文/年谱按实际收录出按钮，诗作常驻。
const PEOPLE_ROSTER = [
  { author: '苏轼', dynasty: '北宋', verse: '一蓑烟雨任平生' },
  { author: '李白', dynasty: '唐', verse: '举杯邀明月，对影成三人' },
  { author: '杜甫', dynasty: '唐', verse: '会当凌绝顶，一览众山小' },
  { author: '陶渊明', dynasty: '东晋', verse: '采菊东篱下，悠然见南山' },
  { author: '辛弃疾', dynasty: '南宋', verse: '醉里挑灯看剑，梦回吹角连营' },
  { author: '白居易', dynasty: '唐', verse: '同是天涯沦落人，相逢何必曾相识' },
  { author: '王维', dynasty: '唐', verse: '行到水穷处，坐看云起时' },
  { author: '李清照', dynasty: '宋', verse: '知否，知否？应是绿肥红瘦' },
  { author: '陆游', dynasty: '南宋', verse: '王师北定中原日，家祭无忘告乃翁' },
  { author: '屈原', dynasty: '战国', verse: '路漫漫其修远兮，吾将上下而求索' },
  { author: '李商隐', dynasty: '唐', verse: '此情可待成追忆，只是当时已惘然' },
  { author: '杜牧', dynasty: '唐', verse: '停车坐爱枫林晚，霜叶红于二月花' },
];

// 灵感页首屏人物志展示框：登录/未登录新用户一进来都能看见，读一段好文，一键看全部人物。
// 整块上半部（人物志标签 + 节选正文）都是原生链接，点任意处直达苏轼长文全篇。
function peopleFeatureCard() {
  return `<section class="pfeat" data-pfeat-card aria-label="人物志">
    <a class="pfeat-hit" href="#/profile/${encodeURIComponent('苏轼')}">
      <div class="pfeat-top"><span class="pfeat-who">苏轼 · 从眉山到儋州</span></div>
      <p class="pfeat-text">${disp(PEOPLE_FEATURE_EXCERPT)}……</p>
    </a>
    <div class="pfeat-foot">
      <a class="pfeat-read" href="#/profile/${encodeURIComponent('苏轼')}">既读诗，也读人</a>
      <a class="pfeat-all" href="#/people">全部人物志 ›</a>
    </div>
  </section>`;
}

// 首页人物志轮播：自动抓取后端按吸引力挑好的 长文/年谱/小说/共建 片段轮流播放。
const PFEAT_AUTO_MS = 2 * 60 * 1000; // 自动轮播间隔：2 分钟
let pfeatGuidePaused = false; // 新手开屏指引打开时暂停首页人物志轮播
let pfeatCleanup = null;
let pfeatCache = { at: 0, items: [] };

function mountPeopleFeatureCarousel(myEpoch) {
  const card = $('[data-pfeat-card]', viewEl);
  if (!card) return;

  const start = (rawItems) => {
    if (epoch !== myEpoch || !card.isConnected || !Array.isArray(rawItems) || !rawItems.length) return;
    const items = rawItems;
    const topEl = $('.pfeat-top', card);
    const whoEl = $('.pfeat-who', card);
    const textEl = $('.pfeat-text', card);
    const hitEl = $('.pfeat-hit', card);
    const readBtn = $('.pfeat-read', card);
    if (!topEl || !whoEl || !textEl || !hitEl || !readBtn) return;

    const kindEl = document.createElement('span');
    kindEl.className = 'pfeat-kind';
    const dotsEl = document.createElement('span');
    dotsEl.className = 'pfeat-dots';
    dotsEl.innerHTML = items.map((_, i) =>
      `<button type="button" class="pfeat-dot${i === 0 ? ' on' : ''}" data-pfeat-dot="${i}" aria-label="看第 ${i + 1} 条"></button>`
    ).join('');
    topEl.append(kindEl, dotsEl);

    let idx = 0;
    let timer = 0;
    let gesture = null;
    let suppressClickUntil = 0;
    let hoverPause = false;

    const apply = (next, animate = true) => {
      idx = (next + items.length) % items.length;
      const it = items[idx];
      whoEl.textContent = dispText(it.heading || `${it.author} · ${it.kind_label}`);
      whoEl.title = it.heading || '';
      kindEl.textContent = it.kind_label || '人物志';
      kindEl.dataset.kind = it.kind || 'profile';
      textEl.innerHTML = disp(it.excerpt || it.text || '');
      hitEl.href = it.href || '#/people';
      readBtn.href = hitEl.href;
      $$('.pfeat-dot', dotsEl).forEach((d, i) => d.classList.toggle('on', i === idx));
      if (animate) {
        const stage = $('.pfeat-hit', card);
        stage.classList.remove('pfeat-anim');
        void stage.offsetWidth;
        stage.classList.add('pfeat-anim');
      }
    };

    const inView = () => {
      const r = card.getBoundingClientRect();
      const h = window.innerHeight || document.documentElement.clientHeight || 800;
      return r.bottom > 70 && r.top < h - 40;
    };

    const restartTimer = () => {
      if (timer) clearInterval(timer);
      timer = setInterval(() => {
        if (document.hidden || epoch !== myEpoch || !card.isConnected) return;
        if (pfeatGuidePaused || hoverPause || !inView()) return;
        apply(idx + 1);
      }, PFEAT_AUTO_MS);
    };
    // 手动切换后重新计满 2 分钟，避免刚手动切完就被自动轮播切走。
    const manualSwitch = (next) => {
      restartTimer();
      apply(next);
    };

    apply(0, false);
    restartTimer();

    dotsEl.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-pfeat-dot]');
      if (!btn) return;
      event.preventDefault();
      manualSwitch(Number(btn.dataset.pfeatDot) || 0);
    });

    // 左右滑动/拖动：触摸与桌面鼠标统一走 Pointer Events，纵向滚动不劫持。
    const onPointerDown = (event) => {
      if (event.pointerType === 'mouse' && event.button !== 0) return;
      if (event.target.closest('[data-pfeat-dot]')) return;
      gesture = { id: event.pointerId, x: event.clientX, y: event.clientY, active: false };
      try { card.setPointerCapture(event.pointerId); } catch (_) { /* 合成事件无活动指针 */ }
    };
    const onPointerMove = (event) => {
      if (!gesture || gesture.id !== event.pointerId) return;
      const dx = event.clientX - gesture.x;
      const dy = event.clientY - gesture.y;
      if (gesture.active) return;
      if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) {
        gesture = null; // 明确纵向滚动，交还页面滚动
        return;
      }
      if (Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy) * 1.2) gesture.active = true;
    };
    const finishGesture = (event, cancelled) => {
      if (!gesture || gesture.id !== event.pointerId) return;
      const g = gesture;
      gesture = null;
      if (cancelled || !g.active) return;
      const dx = event.clientX - g.x;
      const dy = event.clientY - g.y;
      if (Math.abs(dx) >= 36 && Math.abs(dx) > Math.abs(dy) * 1.2) {
        suppressClickUntil = Date.now() + 600;
        manualSwitch(idx + (dx < 0 ? 1 : -1)); // 左滑下一条，右滑上一条
      }
    };
    const onPointerUp = (event) => finishGesture(event, false);
    const onPointerCancel = (event) => finishGesture(event, true);
    const onClickCapture = (event) => {
      if (Date.now() >= suppressClickUntil) return;
      suppressClickUntil = 0;
      event.preventDefault();
      event.stopPropagation();
    };
    const onDragStart = (event) => event.preventDefault();
    const onMouseEnter = () => { hoverPause = true; };
    const onMouseLeave = () => { hoverPause = false; };

    card.addEventListener('pointerdown', onPointerDown);
    card.addEventListener('pointermove', onPointerMove);
    card.addEventListener('pointerup', onPointerUp);
    card.addEventListener('pointercancel', onPointerCancel);
    card.addEventListener('click', onClickCapture, true);
    card.addEventListener('dragstart', onDragStart);
    card.addEventListener('mouseenter', onMouseEnter);
    card.addEventListener('mouseleave', onMouseLeave);

    pfeatCleanup = () => {
      if (timer) clearInterval(timer);
      card.removeEventListener('pointerdown', onPointerDown);
      card.removeEventListener('pointermove', onPointerMove);
      card.removeEventListener('pointerup', onPointerUp);
      card.removeEventListener('pointercancel', onPointerCancel);
      card.removeEventListener('click', onClickCapture, true);
      card.removeEventListener('dragstart', onDragStart);
      card.removeEventListener('mouseenter', onMouseEnter);
      card.removeEventListener('mouseleave', onMouseLeave);
    };
  };

  const cached = pfeatCache.items.length && Date.now() - pfeatCache.at < 5 * 60 * 1000;
  if (cached) { start(pfeatCache.items); return; }
  api('/people/featured', { token: '' })
    .then((data) => {
      const items = Array.isArray(data && data.items) ? data.items : [];
      if (items.length) pfeatCache = { at: Date.now(), items };
      start(items);
    })
    .catch(() => { /* 接口不可用时保留首帧静态苏轼卡 */ });
}

/* ---------- 新手开屏指引（未登录首次进入） ---------- */

const ONBOARDING_DONE_KEY = 'shici.onboarding.v1.done';
const PENDING_WRITE_KEY = 'shici.pendingWrite';
let onboardingState = null;

function normalizeHash(hash) {
  const raw = String(hash || '');
  return (!raw || raw === '#') ? '#/' : (raw.startsWith('#') ? raw : `#${raw}`);
}
function currentHash() { return normalizeHash(location.hash); }
function onboardingDone() {
  try { return localStorage.getItem(ONBOARDING_DONE_KEY) === '1'; } catch (_) { return false; }
}
function markOnboardingDone() {
  try { localStorage.setItem(ONBOARDING_DONE_KEY, '1'); } catch (_) { /* 隐私模式忽略 */ }
}

// 未登录点「写评论」时记住意图，登录成功后自动回到原页并打开写作弹层。
function pickPendingVerse(v) {
  if (!v || (!v.verse_id && !v.content)) return null;
  return {
    verse_id: v.verse_id || '',
    content: v.content || '',
    author: v.author || '',
    title: v.title || '',
    dynasty: v.dynasty || '',
  };
}
function stashPendingWrite(options = {}) {
  let payload;
  if (options.type === 'annotation') {
    payload = {
      type: 'annotation',
      scope: options.scope || 'profile',
      targetId: options.targetId || '',
      returnPath: options.returnPath || currentHash(),
    };
  } else {
    const tree = options.tree || null;
    const fallback = options.anchorVerse || options.verse
      || (tree && (tree.__rootVerse || tree.root)) || null;
    payload = {
      type: 'write',
      mode: options.mode || 'reply',
      returnPath: options.returnPath || currentHash(),
      verse: pickPendingVerse(options.verse),
      anchorVerse: pickPendingVerse(options.anchorVerse),
      fallbackVerse: pickPendingVerse(fallback),
      presetVerse: pickPendingVerse(options.presetVerse),
      presetText: options.presetText || '',
      treeId: tree && tree.id ? tree.id : '',
      parentId: options.parent && options.parent.id ? options.parent.id : '',
    };
  }
  try { sessionStorage.setItem(PENDING_WRITE_KEY, JSON.stringify(payload)); } catch (_) { /* 忽略 */ }
  return payload;
}
function readPendingWrite() {
  try {
    const raw = sessionStorage.getItem(PENDING_WRITE_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw);
    return data && typeof data === 'object' ? data : null;
  } catch (_) { return null; }
}
function clearPendingWrite() {
  try { sessionStorage.removeItem(PENDING_WRITE_KEY); } catch (_) { /* 忽略 */ }
}
function takePendingWrite() {
  const data = readPendingWrite();
  if (data) clearPendingWrite();
  return data;
}
function resumePendingWrite(pending) {
  if (!pending) return;
  if (pending.type === 'annotation') {
    openAnnotationSheet({
      scope: pending.scope || 'profile',
      targetId: pending.targetId || '',
      onDone: refreshCurrent,
    });
    return;
  }
  let mode = pending.mode || 'free';
  let tree = null;
  let parent = null;
  if (mode === 'reply' || mode === 'branch') {
    if (pending.treeId && activeTree && activeTree.id === pending.treeId) {
      tree = activeTree;
      parent = pending.parentId
        ? (activeTree.nodes || []).find((n) => n.id === pending.parentId) || null
        : null;
    } else {
      // 原树上下文未能恢复时退回「因诗写」，不阻断用户继续落笔。
      const fallback = pending.anchorVerse || pending.verse || pending.fallbackVerse;
      if (fallback) { mode = 'verse'; } else { mode = 'free'; }
    }
  }
  openWriteSheet({
    mode,
    tree,
    parent,
    verse: pending.verse || pending.fallbackVerse || null,
    anchorVerse: pending.anchorVerse || null,
    presetVerse: pending.presetVerse || null,
    presetText: pending.presetText || '',
  });
}
// 登录成功后的统一出口：有未完成写作意图则回原页续写，否则照常刷新。
function finishLoginAndResume() {
  const pending = takePendingWrite();
  if (!pending) { route(); return; }
  const target = normalizeHash(pending.returnPath || '#/');
  afterRouteOnce = { hash: target, fn: () => resumePendingWrite(pending) };
  if (currentHash() === target) {
    history.replaceState(null, '', target);
    route();
  } else {
    navigate(target);
  }
}

const OB_ICONS = {
  search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-4-4"></path></svg>',
  comment: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h16v11H9l-5 4V5z"></path><path d="M8 9h8M8 12h5"></path></svg>',
  book: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5c2.5-.7 5.2-.6 8 1 2.8-1.6 5.5-1.7 8-1v13c-2.5-.7-5.2-.6-8 1-2.8-1.6-5.5-1.7-8-1v-13z"></path><path d="M12 6.5v13"></path></svg>',
  brush: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20c2.5-.5 4-1.8 5-4l8.5-8.5a2.1 2.1 0 0 0-3-3L6 13c-2.2 1-3.5 2.5-4 5 1 .7 1.3 1.3 2 2z"></path><path d="M13.5 6.5l3 3"></path></svg>',
};

const OB_STEPS = [
  {
    seal: '壹',
    quote: '众里寻他千百度',
    title: '诗句、作者、词牌，都能直接搜',
    icon: OB_ICONS.search,
    targets: [
      { sel: '.hb .search', pad: 5, radius: 24, label: '查诗词', place: 'bottom', align: 'start' },
      { sel: '.search-zone .search', pad: 5, radius: 24, label: '顶部搜索栏', place: 'bottom', align: 'start' },
    ],
  },
  {
    seal: '贰',
    quote: '奇文共欣赏，疑义相与析',
    title: '想看评论，两条路都顺',
    icon: OB_ICONS.comment,
    targets: [
      { sel: '.tabbar [data-tab="discover"]', pad: 8, tab: true, fixedBottom: true },
      { sel: '.pitem', smallSel: '.pitem-head', smallPad: 5, smallRadius: 10, pad: 4, radius: 14 },
    ],
  },
  {
    seal: '叁',
    quote: '既读诗，也读人',
    title: '读诗，也读写诗的人',
    icon: OB_ICONS.book,
    targets: [
      { sel: '.tabbar [data-tab="people"]', pad: 7, tab: true, fixedBottom: true },
      { sel: '.pg-person-card', pad: 5, radius: 12 },
    ],
  },
  {
    seal: '肆',
    quote: '我手写我口',
    title: '读到心里有触动，就写一句',
    icon: OB_ICONS.brush,
    targets: [{ sel: '#home-body .plaza-write', pad: 4, radius: 12 }],
  },
];

function onboardingStepHash(step, originalHash) {
  if (step === 0) return originalHash;
  return step === 2 ? '#/people' : '#/discover';
}

function onboardingCardHtml(step) {
  const s = OB_STEPS[step];
  const logged = Boolean(session.token);
  const dots = OB_STEPS.map((_, i) =>
    `<button type="button" class="ob-dot${i === step ? ' on' : ''}" data-ob-dot="${i}" aria-label="第 ${i + 1} 页"${i === step ? ' aria-current="step"' : ''}></button>`
  ).join('');
  let body = '';
  if (step === 0) {
    body = `<p class="ob-desc">记得半句就搜半句，简体、繁体都能认。输入后点「查诗词」，原文、全诗和评论一起出来。</p>
      <div class="ob-mock ob-mock-search" aria-hidden="true">
        <div class="ob-mock-input"><span class="ob-mock-glass">${OB_ICONS.search}</span><span>一蓑烟雨任平生</span><i class="ob-mock-caret"></i></div>
        <div class="ob-mock-hint"><span class="ob-mock-kicker">搜到</span><b>苏轼《定风波》</b><em>全诗与评论</em></div>
      </div>`;
  } else if (step === 1) {
    body = `<div class="ob-ways">
        <div class="ob-way"><span class="ob-way-n">1</span><p><b>逛讨论广场</b>　点底部第 2 个「讨论」，看大家新发的帖子和回复。</p></div>
        <div class="ob-way"><span class="ob-way-n">2</span><p><b>看某首诗的评论</b>　点诗句文字，弹出全诗，下面就是「关于这首诗的评论」。</p></div>
      </div>
      <div class="ob-mock ob-mock-quote" aria-hidden="true"><span class="ob-mock-red">暮投石壕村，有吏夜捉人。</span><i>→</i><span class="ob-mock-count">7 条评论</span></div>`;
  } else if (step === 2) {
    body = `<p class="ob-desc">点底部正中的圆形书本图标进人物志。苏轼有长文、年谱，辛弃疾有小说，还有大家上传的「共建」文章，选中文字还能划线共评。</p>
      <div class="ob-tags" aria-hidden="true">
        <span>长文 · 读一生</span><span>年谱 · 看行踪</span><span>小说 · 入其境</span><span>共建 · 共批注</span>
      </div>
      <p class="ob-fine">首页「读人物」点姓名，就能读长文、年谱与小说。</p>`;
  } else {
    const tip = logged
      ? '你已登录，点任意写作入口就能直接发布。'
      : '写评论需要登录。点写作入口会先去「我的」用手机号登录或注册，登录成功后自动回到写作弹层继续写。';
    body = `<div class="ob-ways ob-ways-3">
        <div class="ob-way"><span class="ob-way-n">1</span><p><b>为某句诗而写</b>　点诗句 → 全诗弹层底部「写评论」，可先选句再落笔。</p></div>
        <div class="ob-way"><span class="ob-way-n">2</span><p><b>随手写感想</b>　首页「写想法」直接写，诗句会自动匹配；或讨论页「＋ 写想法」发帖。</p></div>
        <div class="ob-way"><span class="ob-way-n">3</span><p><b>接着聊 / 划线批注</b>　诗树页点「＋ 接着写」；人物志文章里选中文字就能划线批注。</p></div>
      </div>
      <div class="ob-login-tip"><span>登录说明</span><p>${tip}</p></div>`;
  }
  const prevBtn = `<button type="button" class="ob-btn ghost" data-ob-prev${step === 0 ? ' disabled tabindex="-1" aria-hidden="true"' : ''}>上一步</button>`;
  const foot = step < OB_STEPS.length - 1
    ? `<div class="ob-foot">${prevBtn}<div class="ob-dots" aria-label="指引进度">${dots}</div>
        <button type="button" class="ob-btn primary" data-ob-next>下一步</button></div>`
    : `<div class="ob-foot ob-foot-end">${prevBtn}<div class="ob-dots" aria-label="指引进度">${dots}</div><span class="ob-foot-spacer"></span></div>
      <div class="ob-final-acts">
        <button type="button" class="ob-btn primary" data-ob-primary>${logged ? '去写第一句' : '登录 / 注册，去写第一句'}</button>
        <button type="button" class="ob-btn ghost" data-ob-return>先随便看看</button>
      </div>`;
  return `<div class="ob-card-in">
    <div class="ob-top">
      <span class="ob-seal" aria-hidden="true">${s.seal}</span>
      <span class="ob-count">新手入门 · ${step + 1} / ${OB_STEPS.length}</span>
      <button type="button" class="ob-skip" data-ob-skip>跳过</button>
    </div>
    <div class="ob-quote">「${s.quote}」</div>
    <div class="ob-head"><span class="ob-ico" aria-hidden="true">${s.icon}</span><h3 class="ob-title">${s.title}</h3></div>
    <div class="ob-body">${body}</div>
    ${foot}
  </div>`;
}

function clearOnboardingSpotlight() {
  const st = onboardingState;
  if (!st) return;
  const scrim = $('.ob-scrim', st.root);
  const ringsEl = $('.ob-rings', st.root);
  if (ringsEl) ringsEl.innerHTML = '';
  if (scrim) {
    scrim.removeAttribute('viewBox');
    scrim.innerHTML = '<rect class="ob-scrim-bg" x="0" y="0" width="100%" height="100%"></rect>';
  }
}

function positionOnboardingSpotlight() {
  const st = onboardingState;
  if (!st) return;
  const step = OB_STEPS[st.step];
  const card = $('.ob-card', st.root);
  const scrim = $('.ob-scrim', st.root);
  const ringsEl = $('.ob-rings', st.root);
  if (!step || !card || !scrim || !ringsEl) return;
  const w = window.innerWidth;
  const h = window.innerHeight;
  const cardRect = card.getBoundingClientRect();
  const header = $('.app-header');
  const headerBottom = header ? Math.max(0, header.getBoundingClientRect().bottom) : 0;
  const holes = [];

  const shortScreen = h < 720;
  for (const def of step.targets) {
    const useSmall = shortScreen && def.smallSel;
    const el = $(useSmall ? def.smallSel : def.sel);
    if (!el) continue;
    let r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    // 卡片以上、顶部栏以下的空间不够时，把底层页面轻轻上移，避免目标被讲解卡挡住。
    if (!def.fixedBottom && r.bottom > cardRect.top - 12) {
      const minTop = headerBottom + 10;
      const need = r.bottom - (cardRect.top - 16);
      const canMove = Math.max(0, r.top - minTop);
      const move = Math.min(need, canMove);
      if (move > 0) {
        window.scrollBy(0, move);
        r = el.getBoundingClientRect();
      }
    }
    const pad = useSmall && def.smallPad != null ? def.smallPad : (def.pad == null ? 6 : def.pad);
    const x = Math.max(4, r.left - pad);
    const y = Math.max(4, r.top - pad);
    const x2 = Math.min(w - 4, r.right + pad);
    const y2 = Math.min(h - 2, r.bottom + pad);
    holes.push({
      x, y, w: Math.max(2, x2 - x), h: Math.max(2, y2 - y),
      rx: useSmall && def.smallRadius != null ? def.smallRadius : (def.radius == null ? 14 : def.radius),
      def, rect: r,
    });
  }

  const maskHoles = holes.map((ho) =>
    `<rect x="${ho.x.toFixed(1)}" y="${ho.y.toFixed(1)}" width="${ho.w.toFixed(1)}" height="${ho.h.toFixed(1)}" rx="${ho.rx}" fill="#000"></rect>`
  ).join('');
  scrim.setAttribute('viewBox', `0 0 ${w} ${h}`);
  scrim.setAttribute('width', String(w));
  scrim.setAttribute('height', String(h));
  scrim.innerHTML = `<defs><mask id="ob-mask" maskUnits="userSpaceOnUse" x="0" y="0" width="${w}" height="${h}">
      <rect x="0" y="0" width="${w}" height="${h}" fill="#fff"></rect>${maskHoles}</mask></defs>
    <rect class="ob-scrim-bg" x="0" y="0" width="${w}" height="${h}" mask="url(#ob-mask)"></rect>`;

  ringsEl.innerHTML = holes.map((ho, i) =>
    `<div class="ob-ring${ho.def.tab ? ' ob-ring-tab' : ''}" style="left:${ho.x.toFixed(1)}px;top:${ho.y.toFixed(1)}px;width:${ho.w.toFixed(1)}px;height:${ho.h.toFixed(1)}px;border-radius:${ho.rx}px"></div>`
    + (ho.def.label ? `<div class="ob-tag" data-ob-tag="${i}">${ho.def.label}</div>` : '')
  ).join('');
  $$('.ob-tag', ringsEl).forEach((tagEl) => {
    const ho = holes[Number(tagEl.dataset.obTag)];
    if (!ho) return;
    const tw = tagEl.offsetWidth;
    const th = tagEl.offsetHeight;
    let left;
    let top;
    if (ho.def.place === 'right') {
      // 底部 tab 的位置标签放在 tab 右侧，避开上方讲解卡。
      left = ho.x + ho.w + 10;
      top = ho.y + ho.h / 2 - th / 2;
      if (left + tw > w - 10) left = ho.x - tw - 10;
    } else {
      top = ho.def.place === 'top' ? ho.rect.top - th - 10 : ho.rect.bottom + 10;
      left = ho.def.align === 'center'
        ? ho.rect.left + ho.rect.width / 2 - tw / 2
        : ho.rect.left;
      if (ho.def.place !== 'top' && top + th > cardRect.top - 8) top = ho.rect.top - th - 10;
    }
    left = Math.max(10, Math.min(w - tw - 10, left));
    top = Math.max(8, Math.min(h - th - 8, top));
    tagEl.style.left = `${left.toFixed(1)}px`;
    tagEl.style.top = `${top.toFixed(1)}px`;
  });
}

function teardownOnboarding() {
  const st = onboardingState;
  if (!st) return;
  onboardingState = null;
  pfeatGuidePaused = false;
  window.removeEventListener('resize', st.onResize);
  window.removeEventListener('popstate', st.onPop);
  if (st.root && st.root.parentNode) st.root.remove();
}

// 关闭并回到进入指引前的页面与滚动位置（跳过 / 先随便看看 / 点遮罩不关，必须点按钮）。
function closeOnboardingToOrigin() {
  const st = onboardingState;
  if (!st) return;
  markOnboardingDone();
  const target = st.originalHash;
  const willRoute = currentHash() !== target;
  teardownOnboarding();
  const restore = () => window.scrollTo(0, st.savedScrollY);
  if (willRoute) afterRouteOnce = { hash: target, fn: restore };
  history.back();
  if (!willRoute) requestAnimationFrame(restore);
}

// 最后一页主动去登录 / 去写作：用目标页替换当前这条指引历史，不留下多余返回步骤。
function completeOnboardingTo(dest, after) {
  const st = onboardingState;
  if (!st) return;
  markOnboardingDone();
  teardownOnboarding();
  const target = normalizeHash(dest);
  history.replaceState(null, '', target);
  afterRouteOnce = { hash: target, fn: after || (() => {}) };
  route();
}

function openOnboarding({ auto = false, returnHash = '' } = {}) {
  if (onboardingState) return;
  if (auto && (session.token || onboardingDone())) return;
  const originalHash = normalizeHash(returnHash || location.hash);
  const root = document.createElement('div');
  root.className = 'ob-root';
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-modal', 'true');
  root.setAttribute('aria-label', '新手入门指引');
  root.innerHTML = `<svg class="ob-scrim" aria-hidden="true"></svg>
    <div class="ob-rings" aria-hidden="true"></div>
    <section class="ob-card" tabindex="-1"></section>`;
  document.body.appendChild(root);
  pfeatGuidePaused = true;
  history.pushState({ shiciOnboarding: true }, '', location.href);

  const card = $('.ob-card', root);
  const st = {
    root, card,
    step: -1,
    originalHash,
    savedScrollY: window.scrollY || 0,
  };
  onboardingState = st;

  const setStep = async (next) => {
    const cur = onboardingState;
    if (!cur) return;
    const i = Math.max(0, Math.min(OB_STEPS.length - 1, next));
    if (i === cur.step) return;
    cur.step = i;
    card.innerHTML = onboardingCardHtml(i);
    card.setAttribute('aria-label', `新手入门 第 ${i + 1} 页，共 ${OB_STEPS.length} 页`);
    const bg = onboardingStepHash(i, cur.originalHash);
    if (currentHash() !== bg) {
      history.replaceState({ shiciOnboarding: true }, '', bg);
      clearOnboardingSpotlight();
      await route();
      if (!onboardingState || onboardingState !== cur || cur.step !== i) return;
    }
    positionOnboardingSpotlight();
    requestAnimationFrame(() => {
      if (onboardingState === cur && cur.step === i) positionOnboardingSpotlight();
    });
    setTimeout(() => {
      if (onboardingState === cur && cur.step === i) positionOnboardingSpotlight();
    }, 380);
  };
  st.setStep = setStep;

  root.addEventListener('click', (event) => {
    const btn = event.target.closest('button');
    if (!btn || !root.contains(btn)) return;
    if (btn.hasAttribute('data-ob-dot')) { setStep(Number(btn.dataset.obDot)); return; }
    if (btn.hasAttribute('data-ob-next')) { setStep(st.step + 1); return; }
    if (btn.hasAttribute('data-ob-prev')) { setStep(st.step - 1); return; }
    if (btn.hasAttribute('data-ob-skip') || btn.hasAttribute('data-ob-return')) {
      closeOnboardingToOrigin();
      return;
    }
    if (btn.hasAttribute('data-ob-primary')) {
      if (session.token) {
        completeOnboardingTo('#/discover', () => openWriteSheet({ mode: 'free' }));
      } else {
        stashPendingWrite({ mode: 'free', returnPath: '#/discover' });
        completeOnboardingTo('/me?from=write');
      }
    }
  });

  // 阻止底层滚动与误点；指引卡自身内容超高时仍可内部滚动。
  const allowCardScroll = (target) => {
    const c = target && target.closest ? target.closest('.ob-card') : null;
    return Boolean(c && c.scrollHeight > c.clientHeight + 1);
  };
  const stopWheel = (event) => { if (!allowCardScroll(event.target)) event.preventDefault(); };
  const stopTouchMove = (event) => { if (!allowCardScroll(event.target)) event.preventDefault(); };
  root.addEventListener('wheel', stopWheel, { passive: false });
  root.addEventListener('touchmove', stopTouchMove, { passive: false });

  // 指引卡左右滑翻页（与首页人物志轮播手势一致）。
  let swipe = null;
  const onPointerDown = (event) => {
    if (event.target.closest('button')) return;
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    swipe = { id: event.pointerId, x: event.clientX, y: event.clientY, active: false };
    try { card.setPointerCapture(event.pointerId); } catch (_) { /* 合成事件忽略 */ }
  };
  const onPointerMove = (event) => {
    if (!swipe || swipe.id !== event.pointerId || swipe.active) return;
    const dx = event.clientX - swipe.x;
    const dy = event.clientY - swipe.y;
    if (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx)) { swipe = null; return; }
    if (Math.abs(dx) > 12 && Math.abs(dx) > Math.abs(dy) * 1.2) swipe.active = true;
  };
  const finishSwipe = (event, cancelled) => {
    if (!swipe || swipe.id !== event.pointerId) return;
    const g = swipe;
    swipe = null;
    if (cancelled || !g.active) return;
    const dx = event.clientX - g.x;
    const dy = event.clientY - g.y;
    if (Math.abs(dx) >= 40 && Math.abs(dx) > Math.abs(dy) * 1.2) {
      if (dx < 0 && st.step < OB_STEPS.length - 1) setStep(st.step + 1);
      else if (dx > 0 && st.step > 0) setStep(st.step - 1);
    }
  };
  const onPointerUp = (event) => finishSwipe(event, false);
  const onPointerCancel = (event) => finishSwipe(event, true);
  card.addEventListener('pointerdown', onPointerDown);
  card.addEventListener('pointermove', onPointerMove);
  card.addEventListener('pointerup', onPointerUp);
  card.addEventListener('pointercancel', onPointerCancel);

  root.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') { event.preventDefault(); closeOnboardingToOrigin(); }
    else if (event.key === 'ArrowRight') {
      if (st.step < OB_STEPS.length - 1) { event.preventDefault(); setStep(st.step + 1); }
    } else if (event.key === 'ArrowLeft') {
      if (st.step > 0) { event.preventDefault(); setStep(st.step - 1); }
    }
  });

  // 系统返回键 = 关闭指引并回到原页；只占一条历史记录，不会连退四步。
  st.onPop = () => {
    const cur = onboardingState;
    if (!cur) return;
    markOnboardingDone();
    const target = normalizeHash(location.hash);
    const prevHash = onboardingStepHash(cur.step, cur.originalHash);
    const restore = () => window.scrollTo(0, cur.savedScrollY);
    teardownOnboarding();
    if (prevHash !== target) afterRouteOnce = { hash: target, fn: restore };
    requestAnimationFrame(restore);
    setTimeout(restore, 360);
  };
  window.addEventListener('popstate', st.onPop);
  st.onResize = () => {
    const cur = onboardingState;
    if (cur !== st) return;
    requestAnimationFrame(() => { if (onboardingState === st) positionOnboardingSpotlight(); });
  };
  window.addEventListener('resize', st.onResize);

  requestAnimationFrame(() => root.classList.add('on'));
  card.focus({ preventScroll: true });
  setStep(0);
}

// 首次未登录访问：首屏稳定后弹出一次；已看过、已登录都不再打扰。
function maybeAutoShowOnboarding() {
  if (session.token || onboardingDone()) return;
  const atHash = currentHash();
  setTimeout(() => {
    if (onboardingState || session.token || onboardingDone() || document.hidden) return;
    if (currentHash() !== atHash) return;
    if (document.querySelector('.sheet-overlay')) return;
    openOnboarding({ auto: true });
  }, 520);
}

// 繁体 -> 简体（逐字映射，未收录字原样保留）
function toSimple(text) {
  let out = '';
  for (const ch of String(text == null ? '' : text)) out += (T2S[ch] || ch);
  return out;
}

// 按用户偏好输出展示文本：先规范化异体字/异文，简体模式再转简，繁体模式原样。
function dispText(value) {
  const s = normalizeText(value);
  return session.script === 'simplified' ? toSimple(s) : s;
}

// 转义 + 简繁转换，用于所有诗词内容的渲染。
function disp(value) {
  return esc(dispText(value));
}

let epoch = 0;
let toastTimer = 0;
let headerTimer = 0;
let afterRouteOnce = null;
let activeTree = null;
let librarySearch = null;
let libraryResults = [];
let plazaSort = 'new';      // 讨论广场：最新 / 热门
let plazaMineTab = 'posts'; // 我参与的：我发的帖 / 我的回复

/* ---------- 基础工具 ---------- */

function readJSON(key) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function syncHeader() {
  // 铃铛、简繁、头像已移入「我的」页：这里只同步状态，不在顶栏渲染
  syncScript();
  syncTheme();
  refreshNotifBadge();
}

function clearSession() {
  session.token = '';
  session.user = null;
  localStorage.removeItem('shici.token');
  localStorage.removeItem('shici.user');
  syncHeader();
}

function esc(value) {
  return String(value == null ? '' : value).replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));
}

// 朝代/作者作为天然索引点：渲染为可点 chip，点击进对应索引页。
function bylineChips(dynasty, author) {
  const parts = [];
  if (dynasty) {
    parts.push(`<a class="idx-chip" data-idx-kind="dynasty" data-idx-val="${esc(dynasty)}" title="查看这个朝代的诗词">${disp(dynasty)}</a>`);
  }
  if (author) {
    parts.push(`<a class="idx-chip" data-idx-kind="author" data-idx-val="${esc(author)}" title="查看这位作者的诗词">${disp(author)}</a>`);
  }
  return parts.length
    ? parts.join('<span class="idx-sep"> · </span>')
    : '佚名';
}

// 内容衍生线索：用户接力正文里提到的朝代/作者/意象，自动成为可点索引。
// 与诗句高亮（朱砂加粗）区分：淡朱砂底小标签 + # 前缀；同一套 accent 色系，不引新颜色。
// 跳转由 kind 决定：dynasty/author 进现有索引页，imagery 进意象索引页。
function clueChip(kind, value, { preview = false } = {}) {
  const k = kind === 'dynasty' || kind === 'author' ? kind : 'imagery';
  const attr = preview ? '' : ` data-clue-kind="${k}" data-clue-val="${esc(value)}"`;
  const tag = preview ? 'span' : 'a';
  return `<${tag} class="clue-chip"${attr} title="${k === 'imagery' ? '顺着这条意象深入' : '查看' + k + '索引'}">#${disp(value)}</${tag}>`;
}

function clueChips(clues) {
  if (!Array.isArray(clues) || !clues.length) return '';
  return `<div class="clue-line">${clues.map((c) => clueChip(c.kind, c.value)).join('')}</div>`;
}

function truncate(value, max) {
  const chars = Array.from(String(value || ''));
  return chars.length > max ? `${chars.slice(0, max).join('')}…` : chars.join('');
}

function initials(name) {
  const chars = Array.from(String(name || '').trim());
  return chars[0] || '诗';
}

function norm(value) {
  return String(value || '').replace(/[，。！？、；：,.!?\s“”‘’「」《》]/g, '');
}

const pad2 = (value) => String(value).padStart(2, '0');

function parseDate(value) {
  if (!value) return null;
  const normalized = String(value).replace(/(\.\d{3})\d+/, '$1');
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

function fmtTime(value) {
  const date = parseDate(value);
  if (!date) return '—';
  const now = new Date();
  const time = `${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
  if (date.toDateString() === now.toDateString()) return `今天 ${time}`;
  return `${pad2(date.getMonth() + 1)}-${pad2(date.getDate())} ${time}`;
}

function shortTime(value) {
  const date = parseDate(value);
  if (!date) return '—';
  const now = new Date();
  if (date.toDateString() === now.toDateString()) return '今天';
  return `${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
}

function fmtNumber(value) {
  return Number(value || 0).toLocaleString('zh-CN');
}

function makeToken() {
  if (window.crypto && crypto.randomUUID) {
    return `c_${crypto.randomUUID().replace(/-/g, '').slice(0, 18)}`;
  }
  return `c_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`;
}

function sameLine(a, b) {
  const left = norm(a);
  const right = norm(b);
  return Boolean(left && right && (left === right || left.includes(right) || right.includes(left)));
}

// 把「半句」补全到完整语义句：往后拼到终止标点，并往前把同属一个复句的上半句也补上。
// verse.content 是按逗号切分的短句，直接用会出现「亡，」这种半句。
// 例如 seed「亡」补全为「兴，百姓苦，亡，百姓苦。」——往前补上「兴，百姓苦，」，
// 往后补上「百姓苦。」，凑成一个完整对仗。
function completeVerse(seed, paragraphs) {
  const raw = String(seed || '').trim();
  if (!raw) return raw;
  const END = /[。！？!?；;]$/;
  const paras = Array.isArray(paragraphs) ? paragraphs : [];
  if (!paras.length) return raw;
  const s = norm(raw);
  let idx = paras.findIndex((p) => {
    const n = norm(p);
    return n === s || n.startsWith(s);
  });
  if (idx < 0) idx = paras.findIndex((p) => norm(p).includes(s));
  if (idx < 0) return raw;

  // 往后：从命中句拼到终止标点（含）
  let end = idx;
  let tail = String(paras[end] || '').trim();
  while (end + 1 < paras.length && !END.test(tail)) {
    end += 1;
    tail += String(paras[end] || '').trim();
  }
  // 往前：只要上一句未以终止标点收尾，就把它整句补到开头，
  // 直到遇到终止句或到头，补全「兴，百姓苦；亡，百姓苦。」这类对仗的上半句。
  let start = idx;
  let head = '';
  while (start - 1 >= 0 && !END.test(String(paras[start - 1] || '').trim())) {
    start -= 1;
    head = String(paras[start] || '').trim() + head;
  }
  return (head + tail) || raw;
}

// 从任意诗句条目取「完整语义句」：verse.content 是按逗号切分的半句，
// 后端已给卡片/推荐/联想/主题树根补 paragraphs，前端据此补到终止标点收尾。
// 兼容 paragraphs 挂在 item 顶层或 item.poem 下；无段落时退回原 content。
function fullLine(item) {
  if (!item) return '';
  const seed = item.content || item.first_line || '';
  const paras = (Array.isArray(item.paragraphs) && item.paragraphs)
    || (item.poem && Array.isArray(item.poem.paragraphs) && item.poem.paragraphs)
    || [];
  return completeVerse(seed, paras) || seed;
}

// 把诗库 paragraphs 归一化成「语义句」。数据源分段粒度不统一：
// 有的按整句分段（暮投石壕村，有吏夜捉人。），有的按分句分段（北国风光，/ 千里冰封，/ 万里雪飘。）
// 统一按终止标点（。！？）合并成句，分号不断句，让每排容纳 2~3 个分句；
// 若源数据每句自带句号仍是一句一段，再由 groupIntoRows 把短语义句并排。
// 高亮仍用 sameLine 判断，合并后整句一起标红。
// 规则：不漏一两个字单独成行——净字数≤2 的孤句并入相邻句；叠字体（通篇皆短句）保留原样。
const netLen = (s) => String(s || '').replace(/[，。！？；、：,.!?;:\s]/g, '').length;
function groupIntoLines(paragraphs) {
  const arr = Array.isArray(paragraphs) ? paragraphs : [];
  if (!arr.length) return [];
  const joined = arr.map((p) => String(p || '').trim()).join('');
  const raw = (joined.match(/[^。！？]+[。！？]*/g) || [joined]).map((s) => s.trim()).filter(Boolean);
  if (raw.length <= 1) return raw;
  // 通篇都是短句（如叠字诗「雪，雪。/ 月，月。」）时保留原分段，不连成一行超长句
  if (!raw.some((s) => netLen(s) > 2)) return raw;
  const out = [];
  for (const seg of raw) {
    if (netLen(seg) <= 2 && out.length) out[out.length - 1] += seg; // 孤句并入前一句末尾
    else out.push(seg);
  }
  // 首句若是孤句（前面无句可并），并入后一句开头
  if (out.length > 1 && netLen(out[0]) <= 2) {
    out[1] = out[0] + out[1];
    out.shift();
  }
  return out;
}

// 把语义句按完整句边界并成「排」：短句诗（如曹操《陌上桑》「驾虹霓。乘赤云。」，
// 数据源每句自带句号、此前仍一句一行拉成长列）每排容纳 2~3 句，接近一行宽度即停。
// 长句（单句已达一行）仍独占一排；常规整句诗（两句已近一行）不受影响。
// 规则：不拆语义句、不出现半句/逗号结尾，每排最多 3 句、净字数不超过 17。
const ROW_NET = 17;
const ROW_MAX = 3;
function groupIntoRows(paragraphs) {
  const sentences = groupIntoLines(paragraphs);
  const rows = [];
  let row = [];
  let net = 0;
  for (const s of sentences) {
    const n = netLen(s);
    if (row.length && (net + n > ROW_NET || row.length >= ROW_MAX)) {
      rows.push(row);
      row = [];
      net = 0;
    }
    row.push(s);
    net += n;
  }
  if (row.length) rows.push(row);
  return rows;
}

// 渲染排：每排一个 .l，排内每个语义句一个 .s，高亮/点选粒度仍是完整语义句。
// 一排多句时只标红命中那一句，不会整排一起变红。
function renderRows(rows, focusLine, renderSentence) {
  return rows.map((row) => {
    const inner = row.map((s) =>
      `<span class="s${sameLine(s, focusLine) ? ' hi' : ''}">${renderSentence(s)}</span>`
    ).join('');
    return `<div class="l">${inner}</div>`;
  }).join('');
}

// 把一行诗按中文标点切成若干「分句」，每句包成独立 inline-block。
// 这样窄屏放不下时整句挪到下一行，不会把「高处不胜寒」这类分句拆散。
// 先 disp 整行再做简繁/异文转换，避免拆开后破坏短语级异文归一化。
// 规则：净字数≤1 的极短分句并入前一分句，避免换行时一两个字掉到下一行。
function clauseSpans(line) {
  const html = disp(line);
  let parts = html.match(/[^，。！？；、]+[，。！？；、]?|[，。！？；、]+/g) || [html];
  const merged = [];
  for (const part of parts) {
    if (netLen(part) <= 1 && merged.length) merged[merged.length - 1] += part;
    else merged.push(part);
  }
  parts = merged;
  return parts.map((part) => `<span class="clause">${part}</span>`).join('');
}

// 组诗（如「回乡偶书二首」）按首分段渲染：每首各自走 groupIntoLines 保持合句节奏，
// 首与首之间插一个淡色「其一/其二」小标 + 空行。后端只在能用分首版逐句精确还原时才给 stanzas，
// 拿不到就走单段逻辑，绝不会把诗切坏。focusLine 高亮仍在整诗范围内按 sameLine 判断。
function stanzaLines(stanzas, focusLine, renderClause = clauseSpans) {
  const groups = Array.isArray(stanzas) && stanzas.length > 1 ? stanzas : null;
  if (!groups) return null;
  return groups.map((st, idx) => {
    const paras = Array.isArray(st && st.paragraphs) ? st.paragraphs : [];
    const label = st && st.label ? disp(st.label) : '';
    const head = label
      ? `<div class="stanza-label">${label}</div>`
      : '';
    const gap = idx > 0 ? '<div class="stanza-gap"></div>' : '';
    const lines = renderRows(groupIntoRows(paras), focusLine, renderClause);
    return gap + head + lines;
  }).join('');
}

// 索引卡正文：所有诗句预览统一控制在一行内、且尽量接近一行，并保持原来的合句节奏。
// 三条原则同时满足：①不超过一行 ②尽量接近一行 ③断在完整语义句边界，不留半句/逗号结尾。
// 按 groupIntoLines 的「完整语义句」（。！？收尾）逐个累加净字数：加下一整句会超行就停在前一句，
// 因此像「行歌春满路，坐歌春满园。花前人自乐，…」会停在两句完整句，而非断在「花前人自乐，」。
// CSS 侧 white-space:nowrap 兜底防折行。
function leadLines(paragraphs) {
  const grouped = groupIntoLines(paragraphs);
  if (!grouped.length) return '';
  let out = '';
  let net = 0;
  const LIMIT = 16; // 接近一行的净字数（含标点约 18~19 显示字）
  for (const line of grouped) {
    const step = netLen(line);
    if (out && net + step > LIMIT) break; // 加下一整句会超行 → 停在前一个完整语义句边界
    out += line;
    net += step;
  }
  return out || grouped[0];
}

const MATCH_LABEL = {
  exact: '精确',
  prefix: '前缀',
  contains: '包含',
  variant: '异文',
  poem: '诗名',
  title: '诗名',
  author: '作者',
  dynasty: '朝代',
  fulltext: '全诗',
  fallback: '热门推荐',
};

/* ---------- 接口 ---------- */

// 网关单次往返约 240ms，目录类只读 GET（作者页/朝代页/意象页/线索/人物志列表）
// 短时间内反复进入不应重复等待：会话内记忆 2 分钟，命中直接返回，0 往返。
// 只缓公共只读目录；长文详情（含批注标记）、我的数据、版本记录不在此列。
const API_MEMO_TTL = 120000;
const apiMemo = new Map();
const MEMO_PATH = /^\/(authors|dynasties|imagery|clues)(\/|\?|$)|^\/profiles(\?|$)/;
function memoRead(path) {
  const hit = apiMemo.get(path);
  if (!hit) return undefined;
  if (Date.now() - hit.at > API_MEMO_TTL) {
    apiMemo.delete(path);
    return undefined;
  }
  return hit.json;
}
function memoWrite(path, data) {
  if (apiMemo.size >= 40) apiMemo.delete(apiMemo.keys().next().value);
  apiMemo.set(path, { at: Date.now(), json: JSON.stringify(data) });
}

async function api(path, { method = 'GET', body, token = session.token, timeout = 8000, headers: extraHeaders = null } = {}) {
  const memoKey = method === 'GET' && MEMO_PATH.test(path) ? path : null;
  if (memoKey) {
    const cached = memoRead(memoKey);
    if (cached !== undefined) return JSON.parse(cached);
  }
  const headers = { Accept: 'application/json', ...(extraHeaders || {}) };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  // 发布网关会覆盖 Authorization 头，因此同时把 token 放到 query，
  // 由后端 auth 兜底读取。本地直连时 Authorization 头依然优先。
  // GET 请求加时间戳并禁用缓存：内置/移动浏览器会启发式缓存 GET 响应，
  // 曾导致「版本记录」停留在旧版本（health 已是新版、changelog 仍是旧缓存）。
  const buildUrl = () => {
    let u = `${API}${path}`;
    if (token) u += `${path.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}`;
    if (method === 'GET') u += `${u.includes('?') ? '&' : '?'}__t=${Date.now()}`;
    return u;
  };
  const options = {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  };
  if (method === 'GET') options.cache = 'no-store';

  // 请求超时 + 只读请求自动重试一次：网关抖动或服务重启窗口可能让单个 fetch
  // 永久挂起，此前没有超时会让页面一直「载入中…」转圈。超时覆盖 fetch 与响应体
  // 读取全过程——网关有时只送到响应头、body 挂起，若只读完头就清掉定时器，
  // response.json() 仍会永久等待（搜索「检索中…/正在联想…」、点作者名「载入作者诗词…」即卡在此处）。
  // 更关键：部分移动 WebView 在响应头已到、body 挂起时，AbortController.abort()
  // 并不能中断 response.json() 的 Promise。因此用 Promise.race 给整次尝试加一道
  // 独立于 abort 的硬超时，到点必返回，杜绝无限转圈。
  // 写操作不重试，避免重复提交；检索/联想等只读 POST 与 GET 一样安全重试。
  const readOnly = method === 'GET'
    || (method === 'POST' && /^\/verses\/(search|associate)(\?|$)/.test(path));
  const tries = readOnly ? 2 : 1;
  const withHardTimeout = (promise, onTimeout) => new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      onTimeout();
      reject(new Error('timeout'));
    }, timeout);
    promise.then(
      (value) => { clearTimeout(timer); resolve(value); },
      (err) => { clearTimeout(timer); reject(err); },
    );
  });
  let response = null;
  let data = null;
  let lastErr = null;
  for (let i = 0; i < tries; i++) {
    const ctrl = new AbortController();
    try {
      const attempt = (async () => {
        const resp = await fetch(buildUrl(), { ...options, signal: ctrl.signal });
        try {
          return { resp, data: await resp.json() };
        } catch (err) {
          // 超时中断响应体读取时向上抛，触发重试/超时提示；非 JSON 响应交给状态判断。
          if (ctrl.signal.aborted) throw err;
          return { resp, data: null };
        }
      })();
      const result = await withHardTimeout(attempt, () => ctrl.abort());
      response = result.resp;
      data = result.data;
      lastErr = null;
      break;
    } catch (err) {
      lastErr = err;
    }
  }
  if (lastErr) {
    throw new Error(lastErr.message === 'timeout' || lastErr.name === 'AbortError'
      ? '载入超时，请点重试'
      : '网络连接失败，请确认服务已启动');
  }

  if (response.status === 204) return null;
  if (!response.ok) {
    if (response.status === 401 && token) clearSession();
    const error = new Error(
      (data && data.error && data.error.message) || `请求失败（${response.status}）`,
    );
    error.status = response.status;
    error.code = data && data.error ? data.error.code : undefined;
    throw error;
  }
  if (memoKey && data !== null) memoWrite(memoKey, data);
  return data;
}

/* ---------- 通用视图 ---------- */

function loading(label = '载入中…') {
  return `<div class="loading"><span class="spinner"></span>${esc(label)}</div>`;
}

function emptyState({ title = '暂无内容', text = '', cta = '', href = '' } = {}) {
  return `<div class="empty">
    ${esc(title)}
    ${text ? `<br>${esc(text)}` : ''}
    ${cta && href ? `<a class="btn ghost small" style="max-width:220px;margin:12px auto 0;display:block" href="${href}">${esc(cta)}</a>` : ''}
  </div>`;
}

function errorView(message) {
  return `<div class="empty">
    没有读到内容<br>${esc(message || '请稍后重试')}
    <button class="btn ghost small" data-retry style="max-width:180px;margin:12px auto 0">重试</button>
  </div>`;
}

function toast(message) {
  toastEl.textContent = message;
  toastEl.hidden = false;
  requestAnimationFrame(() => toastEl.classList.add('on'));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastEl.classList.remove('on');
    setTimeout(() => {
      toastEl.hidden = true;
    }, 240);
  }, 2200);
}

/* ---------- 消息提醒（铃铛） ---------- */
// 别人在自己的树上接力、或回复了自己的节点，会生成通知。
// 铃铛红点显示未读数；点开通知列表；点条目跳到对应树并定位高亮节点，同时标记已读。
let notifUnread = 0;

function refreshNotifBadge() {
  const bell = $('#notif-bell');
  const dot = $('#notif-dot');
  if (!bell) return;
  // 未登录隐藏铃铛。
  if (!session.token) {
    bell.hidden = true;
    return;
  }
  bell.hidden = false;
  api('/notifications/unread-count')
    .then((data) => {
      notifUnread = Number(data.count || 0);
      if (!dot) return;
      dot.hidden = notifUnread <= 0;
      dot.textContent = notifUnread > 99 ? '99+' : String(notifUnread);
      bell.setAttribute('aria-label', notifUnread ? `消息提醒，${notifUnread} 条未读` : '消息提醒');
    })
    .catch(() => { /* 离线不影响主流程 */ });
}

function notifText(item) {
  const who = esc(item.actor && item.actor.nickname ? item.actor.nickname : '诗友');
  if (item.kind === 'node_reply') return `<b>${who}</b> 回复了你的接续`;
  if (item.kind === 'tree_reply') return `<b>${who}</b> 在你的树上接力`;
  return `<b>${who}</b> 提到了你`;
}

async function openNotificationSheet() {
  const { el } = openSheet(`<div class="sheet-head"><b>消息提醒</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="notif-list">${loading('读取消息…')}</div>`);
  const list = $('.notif-list', el);
  try {
    const data = await api('/notifications');
    const items = data.items || [];
    if (!items.length) {
      list.innerHTML = '<div class="empty">还没有消息。别人接力你的树、回复你时，会出现在这里。</div>';
      return;
    }
    list.innerHTML = items.map((item) => `
      <button class="notif-item${item.is_read ? '' : ' unread'}" data-notif-id="${esc(item.id)}"
              data-tree="${esc(item.tree_id)}" data-node-id="${esc(item.node_id)}"
              data-view="${esc(item.view || 'public')}">
        <span class="notif-avatar">${esc(initials(item.actor && item.actor.nickname ? item.actor.nickname : '友'))}</span>
        <span class="notif-body">
          <span class="notif-line">${notifText(item)}</span>
          <span class="notif-quote">「${disp(item.content || '')}」</span>
          ${item.root_title ? `<span class="notif-ctx">《${disp(item.root_title)}》</span>` : ''}
          <time>${fmtTime(item.created_at)}</time>
        </span>
        ${item.is_read ? '' : '<span class="notif-new"></span>'}
      </button>`).join('');

    list.onclick = async (event) => {
      const btn = event.target.closest('[data-notif-id]');
      if (!btn) return;
      const notifId = btn.dataset.notifId;
      btn.classList.remove('unread');
      const mark = $('.notif-new', btn);
      if (mark) mark.remove();
      el.querySelector('[data-close]')?.click();
      openNotifTarget({
        id: notifId,
        tree_id: btn.dataset.tree,
        node_id: btn.dataset.nodeId,
        view: btn.dataset.view,
      });
    };
  } catch (error) {
    if (list) list.innerHTML = errorView(error.message);
  }
}

// 点通知/浮层后的统一动作：标记已读 → 跳到对应树并高亮那条回复。
function openNotifTarget(item) {
  api('/notifications/read', { method: 'POST', body: { ids: [item.id] } })
    .then(() => refreshNotifBadge())
    .catch(() => {});
  const view = item.view === 'owner' ? 'owner' : 'public';
  navigate(`/tree/${encodeURIComponent(item.tree_id)}?view=${view}&focus=${encodeURIComponent(item.node_id)}`);
}

// 首页新回复浮层：别人接力/回复时从底部弹入，点一下直达那条回复。
// 同一条通知只弹一次（按 id 记入 sessionStorage），刷新/再来首页不重复打扰。
function maybePopNotification(item) {
  if (!session.token || !item || !item.id) return;
  let shown = [];
  try {
    shown = JSON.parse(sessionStorage.getItem('shici.notif.shown') || '[]');
  } catch (_) {
    shown = [];
  }
  if (!Array.isArray(shown)) shown = [];
  if (shown.includes(item.id)) return;
  shown.push(item.id);
  try {
    sessionStorage.setItem('shici.notif.shown', JSON.stringify(shown.slice(-50)));
  } catch (_) { /* 隐私模式下不阻断 */ }

  const pop = document.createElement('div');
  pop.className = 'notif-pop';
  pop.setAttribute('role', 'status');
  pop.innerHTML = `
    <button class="np-close" type="button" data-np-close aria-label="关闭">×</button>
    <span class="np-avatar">${esc(initials(item.actor && item.actor.nickname ? item.actor.nickname : '友'))}</span>
    <span class="np-body">
      <span class="np-badge">新回复</span>
      <span class="np-line">${notifText(item)}</span>
      <span class="np-quote">「${disp(item.content || '')}」</span>
    </span>
    <span class="np-go">去查看 ›</span>`;
  document.body.appendChild(pop);

  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    pop.classList.add('out');
    setTimeout(() => pop.remove(), 280);
  };
  pop.addEventListener('click', (event) => {
    if (event.target.closest('[data-np-close]')) { close(); return; }
    close();
    openNotifTarget(item);
  });
  setTimeout(close, 9000);
}

// 树页渲染后：若 URL 带 focus 节点，滚动定位并短暂高亮，方便接着回。
function focusNodeFromUrl() {
  const focus = parseHash().query.get('focus');
  if (!focus) return;
  requestAnimationFrame(() => {
    const target = viewEl.querySelector(`[data-node="${CSS.escape(focus)}"]`);
    if (!target) return;
    target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    target.classList.add('notif-focus');
    setTimeout(() => target.classList.remove('notif-focus'), 2600);
  });
}

function syncScript() {
  const chip = $('#script-chip');
  if (!chip) return;
  const simple = session.script === 'simplified';
  chip.textContent = simple ? '简' : '繁';
  chip.classList.toggle('traditional', !simple);
  chip.setAttribute('aria-label', simple ? '当前简体，点击切换繁体' : '当前繁体，点击切换简体');
}

function toggleScript() {
  session.script = session.script === 'simplified' ? 'traditional' : 'simplified';
  localStorage.setItem('shici.script', session.script);
  syncScript();
  toast(session.script === 'simplified' ? '已切换为简体' : '已切换为繁体');
  route(); // 用新字体重新渲染当前页
}

/* ---------- 夜间模式 ---------- */

function syncTheme() {
  const chip = $('#theme-chip');
  const dark = session.theme === 'dark';
  if (chip) {
    chip.textContent = dark ? '夜' : '日';
    chip.classList.toggle('dark', dark);
    chip.setAttribute('aria-label', dark ? '当前夜间模式，点击切换日间模式' : '当前日间模式，点击切换夜间模式');
  }
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', dark ? '#16130f' : '#f7f3ec');
}

function applyTheme() {
  const dark = session.theme === 'dark';
  if (dark) document.documentElement.setAttribute('data-theme', 'dark');
  else document.documentElement.removeAttribute('data-theme');
  syncTheme();
}

function toggleTheme() {
  session.theme = session.theme === 'dark' ? 'light' : 'dark';
  localStorage.setItem('shici.theme', session.theme);
  applyTheme();
  toast(session.theme === 'dark' ? '已切换为夜间模式' : '已切换为日间模式');
}

/* ---------- 路由 ---------- */

function parseHash() {
  const raw = (location.hash || '#/').slice(1) || '/';
  const [path, queryString = ''] = raw.split('?');
  return { path: path || '/', query: new URLSearchParams(queryString) };
}

function navigate(path) {
  const target = path.startsWith('#') ? path : `#${path}`;
  if (location.hash === target) route();
  else location.hash = target;
}

// 深链打开某条划线评论：读取后立刻从地址栏摘掉 anchor/note，避免保存重绘再次弹层。
function consumeNoteDeepLink() {
  const { path, query } = parseHash();
  const anchor = query.get('anchor') || '';
  const note = query.get('note') || '';
  if (!anchor) return null;
  history.replaceState(null, '', `#${path}`);
  return { anchorKey: anchor, noteId: note };
}

function setActiveTab(path) {
  const tab = path === '/' || path === '/journal'
    ? 'home'
    : path === '/people' || path.startsWith('/people/') || path.startsWith('/profile/') || path.startsWith('/chronicle/')
      || path.startsWith('/novel/') || path.startsWith('/work/')
      ? 'people'
      : path.startsWith('/library') || path === '/new'
        ? 'library'
        : path === '/discover' || path === '/discover/mine' || path.startsWith('/post/') || path.startsWith('/theme/')
          ? 'discover'
          : path === '/me' || path.startsWith('/me/') || path === '/admin' || path === '/changelog' || path === '/recycle'
            ? 'me'
            : '';
  $$('.tab').forEach((el) => {
    el.classList.toggle('on', el.dataset.tab === tab);
  });
}

function goBack() {
  if (history.length > 1) history.back();
  else navigate('/');
}

let novelObserver = null;
let novelCleanup = null;
let novelFillAll = null;
let novelFillTo = null;
let novelEnsureAnchor = null;
let novelRefreshNotes = null;
let docReadCleanup = null;

// ---------- 阅读记录（「接着读」） ----------
// 每篇资料独立存「段落 key + 段内偏移」，另存一条全局「上次读到」指针；
// 首页「读人物 · 接着读」据此直接回到上次停下的位置（长文 / 年谱 / 小说 / 共建作品）。
const LAST_READ_KEY = 'shici.lastread';
const READ_DOC_PREFIX = 'shici.read.';
const READ_LINE = 140;

function readLastRead() {
  try {
    const raw = JSON.parse(localStorage.getItem(LAST_READ_KEY) || 'null');
    if (!raw || typeof raw !== 'object' || !raw.kind || !raw.id) return null;
    return raw;
  } catch (_) { return null; }
}

function writeLastRead(info) {
  if (!info || !info.kind || !info.id) return;
  try { localStorage.setItem(LAST_READ_KEY, JSON.stringify({ ...info, at: Date.now() })); }
  catch (_) {}
}

function clearLastReadIf(kind, id) {
  const cur = readLastRead();
  if (cur && cur.kind === kind && cur.id === id) {
    try { localStorage.removeItem(LAST_READ_KEY); } catch (_) {}
  }
}

function readDocProgress(kind, id) {
  try {
    const raw = JSON.parse(localStorage.getItem(`${READ_DOC_PREFIX}${kind}.${id}`) || 'null');
    return raw && typeof raw === 'object' ? raw : null;
  } catch (_) { return null; }
}

function writeDocProgress(kind, id, pos) {
  try { localStorage.setItem(`${READ_DOC_PREFIX}${kind}.${id}`, JSON.stringify({ ...pos, at: Date.now() })); }
  catch (_) {}
}

function resumeRequested() {
  const { query } = parseHash();
  return query.get('resume') === '1';
}

function clearResumeParam() {
  const { path, query } = parseHash();
  if (!query.has('resume')) return;
  query.delete('resume');
  const rest = query.toString();
  history.replaceState(null, '', `#${path}${rest ? `?${rest}` : ''}`);
}

// 正文阅读页接进度：只有用户真的滚动后才记录，进入页面归零 / 动画滚动不覆盖旧进度。
function bindDocReadProgress({ kind, id, title, detailOf, resume = false }) {
  if (docReadCleanup) { docReadCleanup(); docReadCleanup = null; }
  const blocks = () => viewEl.querySelectorAll('[data-pf-block]');
  const current = () => {
    const els = blocks();
    if (!els.length) return null;
    let lo = 0, hi = els.length - 1, pick = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (els[mid].getBoundingClientRect().bottom > READ_LINE) { pick = mid; hi = mid - 1; }
      else lo = mid + 1;
    }
    if (pick < 0) pick = els.length - 1;
    const el = els[pick];
    const r = el.getBoundingClientRect();
    const block = el.dataset.pfBlock || '';
    const off = Math.round(READ_LINE - r.top);
    const detail = detailOf ? detailOf(el) : '';
    return { block, off, detail, title };
  };
  const persist = (pos) => {
    if (!pos || !pos.block) return;
    writeDocProgress(kind, id, pos);
    writeLastRead({ kind, id, title: pos.title || title || '', detail: pos.detail || '' });
  };
  const restore = (saved) => {
    if (!saved || !saved.block) return false;
    const el = viewEl.querySelector(`[data-pf-block="${CSS.escape(saved.block)}"]`);
    if (!el) return false;
    const y = el.getBoundingClientRect().top + window.scrollY - READ_LINE + (Number(saved.off) || 0);
    window.scrollTo({ top: Math.max(0, y), behavior: 'instant' });
    return true;
  };

  let armed = false;
  let userActed = false;
  let restoring = false;
  let dirty = false;
  let saveTimer = 0;
  let armTimer = 0;
  const arm = () => { if (armed) return; armed = true; if (armTimer) { clearTimeout(armTimer); armTimer = 0; } };
  const onIntent = () => { userActed = true; arm(); };
  armTimer = setTimeout(arm, 350);
  const onScroll = () => {
    if (!armed || !userActed || restoring) return;
    dirty = true;
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = 0;
      if (!dirty || restoring) return;
      const pos = current();
      if (pos) { persist(pos); dirty = false; }
    }, 500);
  };
  const flush = () => {
    if (saveTimer) { clearTimeout(saveTimer); saveTimer = 0; }
    if (!dirty || restoring) return;
    const pos = current();
    if (pos) persist(pos);
    dirty = false;
  };
  const onVis = () => { if (document.visibilityState === 'hidden') flush(); };
  window.addEventListener('wheel', onIntent, { passive: true });
  window.addEventListener('touchstart', onIntent, { passive: true });
  window.addEventListener('pointerdown', onIntent, { passive: true });
  window.addEventListener('keydown', onIntent);
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('pagehide', flush);
  document.addEventListener('visibilitychange', onVis);

  const saved = readDocProgress(kind, id);
  if (resume) {
    restoring = true;
    window.scrollTo({ top: 0, behavior: 'instant' });
    const ok = restore(saved);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      restoring = false;
      clearResumeParam();
      if (ok) toast('已回到上次读到的位置');
    }));
  }

  const cleanup = () => {
    if (armTimer) clearTimeout(armTimer);
    if (saveTimer) clearTimeout(saveTimer);
    window.removeEventListener('wheel', onIntent);
    window.removeEventListener('touchstart', onIntent);
    window.removeEventListener('pointerdown', onIntent);
    window.removeEventListener('keydown', onIntent);
    window.removeEventListener('scroll', onScroll);
    window.removeEventListener('pagehide', flush);
    document.removeEventListener('visibilitychange', onVis);
  };
  docReadCleanup = cleanup;
  return cleanup;
}

// 「读到哪」摘要：优先取所在小节标题，没有标题时摘当前段开头几个字。
function readDetailSnippet(el) {
  const sec = el && el.closest('.pf-sec');
  const h = sec && sec.querySelector('.pf-h');
  if (h) return h.textContent.replace(/\s+/g, ' ').trim();
  const text = String((el && el.textContent) || '').replace(/\s+/g, '').trim();
  return text ? `读到「${text.slice(0, 12)}${text.length > 12 ? '…' : ''}」` : '';
}

async function route(options = {}) {
  const myEpoch = ++epoch;
  const { path, query } = parseHash();
  // 未登录离开登录页时，丢弃上一次「去登录再写评论」的临时意图，避免之后登录被意外弹出。
  if (!session.token && path !== '/me' && readPendingWrite()) clearPendingWrite();

  if (pfeatCleanup) { pfeatCleanup(); pfeatCleanup = null; }
  novelFillAll = null;
  novelFillTo = null;
  novelEnsureAnchor = null;
  novelRefreshNotes = null;
  if (novelObserver) { novelObserver.disconnect(); novelObserver = null; }
  if (novelCleanup) { novelCleanup(); novelCleanup = null; }
  if (docReadCleanup) { docReadCleanup(); docReadCleanup = null; }
  if (!options.keepScroll) window.scrollTo(0, 0);
  activeTree = null;
  librarySearch = null;
  libraryResults = [];
  viewEl.onclick = null;
  viewEl.__cmtOnAct = null;
  document.body.classList.remove('post-open');
  document.body.classList.toggle('on-home', path === '/' || path === '');
  setActiveTab(path);
  syncHeader();
  refreshNotifBadge();

  try {
    if (path === '/' || path === '') {
      // 灵感页合一：登录=我的诗路（我写过的 + 我遇到的诗），未登录=发现。
      await renderHome(myEpoch);
    } else if (path === '/discover/mine') {
      await renderDiscoverMine(myEpoch);
    } else if (path.startsWith('/post/')) {
      await renderPost(decodeURIComponent(path.slice('/post/'.length)), myEpoch);
    } else if (path === '/discover') {
      await renderDiscoverPage(myEpoch);
    } else if (path === '/journal') {
      // 兼容旧链接：「我写过的」已移入「我的 · 我的诗路」
      await renderMePath(myEpoch, 'written');
    } else if (path.startsWith('/theme/')) {
      await renderTheme(decodeURIComponent(path.slice('/theme/'.length)), myEpoch);
    } else if (path.startsWith('/tree/')) {
      await renderTree(decodeURIComponent(path.slice('/tree/'.length)), query, myEpoch);
    } else if (path === '/people') {
      await renderPeople(myEpoch);
    } else if (path.startsWith('/people/')) {
      await renderPerson(decodeURIComponent(path.slice('/people/'.length)), myEpoch);
    } else if (path.startsWith('/profile/')) {
      await renderProfile(decodeURIComponent(path.slice('/profile/'.length)), myEpoch);
    } else if (path.startsWith('/work/')) {
      await renderWork(decodeURIComponent(path.slice('/work/'.length)), myEpoch);
    } else if (path.startsWith('/chronicle/')) {
      await renderChronicle(decodeURIComponent(path.slice('/chronicle/'.length)), myEpoch);
    } else if (path.startsWith('/novel/')) {
      await renderNovel(decodeURIComponent(path.slice('/novel/'.length)), myEpoch);
    } else if (path.startsWith('/author/')) {
      await renderAuthorIndex(decodeURIComponent(path.slice('/author/'.length)), myEpoch);
    } else if (path.startsWith('/dynasty/')) {
      await renderDynastyIndex(decodeURIComponent(path.slice('/dynasty/'.length)), myEpoch);
    } else if (path.startsWith('/imagery/')) {
      await renderImageryIndex(decodeURIComponent(path.slice('/imagery/'.length)), myEpoch);
    } else if (path === '/new') {
      // 兼容旧链接：起节点已并入诗库检索页
      globalQ.value = '';
      await renderLibrary('', myEpoch);
    } else if (path === '/library') {
      const q = query.get('q') || '';
      const scope = query.get('scope') || '';
      globalQ.value = q;
      await renderLibrary(q, myEpoch, scope);
    } else if (path === '/recycle') {
      await renderRecycle(myEpoch);
    } else if (path === '/me/settings') {
      await renderMeSettings(myEpoch);
    } else if (path === '/me/path') {
      await renderMePath(myEpoch, query.get('focus') || '');
    } else if (path === '/me') {
      await renderMe(myEpoch);
    } else if (path === '/admin') {
      await renderAdmin(myEpoch);
    } else if (path === '/changelog') {
      await renderChangelog(myEpoch);
    } else {
      viewEl.innerHTML = `<section class="page">
        ${emptyState({ title: '页面不存在', text: '链接可能已经失效，回到主题榜看看吧。', cta: '回到主题榜', href: '#/' })}
      </section>`;
    }
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
  }
  const hook = afterRouteOnce;
  if (hook && normalizeHash(location.hash) === hook.hash) {
    afterRouteOnce = null;
    hook.fn(myEpoch);
  }
}

async function refreshCurrent() {
  const y = window.scrollY;
  await route({ keepScroll: true });
  requestAnimationFrame(() => window.scrollTo(0, y));
}

/* ---------- 灵感 · 我的诗路 ---------- */

// 首页「查诗词」热搜兜底词：/search/hot 真实数据不足时由接口补齐，冷启动也不空着。
const HOME_HOT_WORDS = ['明月', '相思', '苏轼', '如梦令', '长江', '李白', '春风', '江南'];
const HOME_HOT_BATCH = 8;
const HOME_PEOPLE_BATCH = 12;
// 首页人物板：首屏固定是当前综合排名前 12，3 列 4 行（每次回首页都重新拉取并重置）；
// 本页内点「换一批」才从没看过的人里随机抽，离开首页再回来重新从第一组开始。

function shuffledCopy(list) {
  const arr = list.slice();
  for (let i = arr.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

function homeResumePath(last) {
  if (!last || !last.kind || !last.id) return '';
  if (last.kind === 'novel') return `/novel/${encodeURIComponent(last.id)}?resume=1`;
  if (last.kind === 'profile') return `/profile/${encodeURIComponent(last.id)}?resume=1`;
  if (last.kind === 'work') return `/work/${encodeURIComponent(last.id)}?resume=1`;
  if (last.kind === 'chronicle') return `/chronicle/${encodeURIComponent(last.id)}?resume=1`;
  return '';
}

// 首页三块：查诗词 / 写想法 / 读人物。原来的提醒、热评流仍在「评论」tab，
// 我写过的 / 我遇到的诗 / 我的意象移入「我的 · 我的诗路」。
async function renderHome(myEpoch) {
  viewEl.onclick = null;
  viewEl.innerHTML = `<section class="page home-page">
    <section class="hb" id="home-search-box" aria-label="查诗词">
      <div class="hb-head"><h2>查诗词</h2><span class="hb-tip">93 万首，随便查</span></div>
      <div class="search" role="search">
        <button class="search-ico" type="button" id="home-search-ico" aria-label="搜索诗词"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-4-4"></path></svg></button>
        <input id="home-q" type="search" autocomplete="off" enterkeyhint="search" placeholder="输入诗句、作者或词牌…">
        <button class="search-go" type="button" id="home-search-go">查诗词</button>
      </div>
      <div class="hot-searches" id="home-hot-box">
        <span class="hot-lead">热搜</span>
        ${HOME_HOT_WORDS.map((w) => `<button type="button" data-home-hot="${esc(w)}">${esc(w)}</button>`).join('')}
      </div>
    </section>

    <section class="hb" id="home-write-box" aria-label="写想法">
      <div class="hb-head"><h2>写想法</h2><span class="hb-tip">有想法就写，诗句自动匹配</span></div>
      <textarea id="home-write-input" class="write-input" rows="2" maxlength="2000" placeholder="此刻的想法，写下来…"></textarea>
      ${detectBoxHtml()}
      <div class="write-match" id="home-write-match" hidden></div>
      <div class="write-foot">
        <a class="write-mine" id="home-write-mine" href="#/discover/mine">我写的想法和评论 ›</a>
        <button class="write-go" id="home-write-go" type="button">写下来</button>
      </div>
    </section>

    <section class="hb" id="home-people-box" aria-label="读人物">
      <div class="hb-head">
        <h2>读人物</h2>
        <span class="hb-acts">
          <button class="p-act primary" id="home-people-resume" type="button" data-people-resume><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4l13 8-13 8V4z"></path></svg>接着读</button>
          <button class="p-act" id="home-people-shuffle" type="button" data-people-shuffle>换一批 ⟳</button>
        </span>
      </div>
      <div class="resume-line" id="home-resume-line"></div>
      <div class="people-grid" id="home-people-grid" data-people-grid>${loading('整理人物…')}</div>
      <div class="people-foot">
        <a class="people-all" href="#/people">全部人物志 ›</a>
      </div>
    </section>
  </section>`;

  // 首页填满一屏：按「视口 − 页面顶部 − 底部固定栏」给页面设最小高度，
  // 读人物网格随剩余空间伸展吃掉底部留白。手机端有底部横栏，桌面端是左侧竖栏，
  // 只有底部 fixed 的导航才占高度；页面顶部用 offsetTop 量（滚动时不漂移）。
  const pageEl = viewEl.querySelector('.home-page');
  const fitHome = () => {
    if (!pageEl || !pageEl.isConnected) {
      window.removeEventListener('resize', fitHome);
      return;
    }
    const bar = document.querySelector('.tabbar');
    const barFixed = bar && getComputedStyle(bar).position === 'fixed';
    const barH = barFixed ? bar.getBoundingClientRect().height : 0;
    const top = pageEl.offsetTop;
    pageEl.style.minHeight = `${Math.max(0, Math.round(window.innerHeight - top - barH))}px`;
  };
  fitHome();
  window.addEventListener('resize', fitHome, { passive: true });

  const qEl = $('#home-q', viewEl);
  const goSearch = () => {
    const q = qEl.value.trim();
    if (!q) { qEl.focus(); toast('输入诗句、作者或词牌，93 万首诗词随便查'); return; }
    globalQ.value = q;
    navigate(`/library?q=${encodeURIComponent(q)}`);
  };
  const searchBtn = $('#home-search-go', viewEl);
  if (searchBtn) searchBtn.onclick = goSearch;
  const searchIco = $('#home-search-ico', viewEl);
  if (searchIco) searchIco.onclick = () => qEl.focus();
  if (qEl) qEl.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { event.preventDefault(); goSearch(); }
  });
  // 热搜：先用兜底词立即出图，再拉真实热搜替换；容器级委托，替换按钮后不用重绑
  const hotBox = $('#home-hot-box', viewEl);
  const drawHot = (words) => {
    if (!hotBox || !words.length) return;
    hotBox.innerHTML = `<span class="hot-lead">热搜</span>`
      + words.map((w) => `<button type="button" data-home-hot="${esc(w)}">${esc(w)}</button>`).join('');
  };
  if (hotBox) {
    hotBox.onclick = (event) => {
      const btn = event.target.closest('[data-home-hot]');
      if (!btn) return;
      qEl.value = btn.dataset.homeHot || '';
      goSearch();
    };
  }
  api(`/search/hot?limit=${HOME_HOT_BATCH}`, { token: '' }).then((data) => {
    if (epoch !== myEpoch || !hotBox || !hotBox.isConnected) return;
    const words = (Array.isArray(data && data.items) ? data.items : [])
      .map((it) => String((it && it.word) || '').trim())
      .filter(Boolean);
    drawHot(words);
  }).catch(() => {});

  const writeEl = $('#home-write-input', viewEl);
  const homeDetect = writeEl ? bindDetectBox({ el: $('#home-write-box', viewEl), noteEl: writeEl }) : null;
  const matchEl = $('#home-write-match', viewEl);
  const homeMatchTag = (it) => {
    if (!it) return '';
    if (it.match === 'detect') return '识别到诗句';
    if (it.match === 'snippet') return '短句匹配';
    if (it.match === 'imagery') return `意象·${it.reason || '匹配'}`;
    return '推荐';
  };
  const homeMatchStrong = (it) => !!it && it.match !== 'recommend';
  let homeMatch = { text: '', items: [], idx: 0, selected: false };
  let homeMatchSeq = 0;
  let homeMatchTimer = 0;
  const homeItem = () => homeMatch.items[homeMatch.idx] || null;
  const renderHomeMatch = () => {
    if (!matchEl) return;
    const it = homeItem();
    if (!it) {
      matchEl.hidden = true;
      matchEl.innerHTML = '';
      matchEl.classList.remove('is-picked', 'is-rec');
      return;
    }
    const strong = homeMatchStrong(it);
    matchEl.hidden = false;
    matchEl.classList.toggle('is-picked', homeMatch.selected);
    matchEl.classList.toggle('is-rec', !strong);
    matchEl.innerHTML = `<span class="wm-tag${strong ? '' : ' wm-rec'}">${esc(homeMatchTag(it))}</span>`
      + `<b>《${disp(it.title || '')}》</b><span class="wm-line">「${disp(fullLine(it))}」</span>`
      + (strong ? '' : `<span class="wm-pick">${homeMatch.selected ? '已选' : '点选'}</span>`)
      + (homeMatch.items.length > 1 ? '<button type="button" class="wm-cycle" data-wm-cycle>换</button>' : '');
  };
  const fetchHomeMatch = async (text) => {
    const seq = ++homeMatchSeq;
    try {
      const res = await api('/verses/associate', { method: 'POST', body: { text, limit: 3 } });
      if (seq !== homeMatchSeq || !viewEl.isConnected) return null;
      const items = Array.isArray(res.items) ? res.items : [];
      homeMatch = { text, items, idx: 0, selected: homeMatchStrong(items[0]) };
      renderHomeMatch();
      return items;
    } catch (_) {
      if (seq === homeMatchSeq) {
        homeMatch = { text, items: [], idx: 0, selected: false };
        renderHomeMatch();
      }
      return [];
    }
  };
  if (matchEl) matchEl.onclick = (event) => {
    const cycle = event.target.closest('[data-wm-cycle]');
    if (cycle) {
      event.stopPropagation();
      if (homeMatch.items.length > 1) {
        homeMatch.idx = (homeMatch.idx + 1) % homeMatch.items.length;
        homeMatch.selected = homeMatchStrong(homeItem());
        renderHomeMatch();
      }
      return;
    }
    const it = homeItem();
    // 强匹配默认已选；推荐必须由用户点一下才挂，不点提交就不挂诗。
    if (!it || homeMatchStrong(it)) return;
    homeMatch.selected = !homeMatch.selected;
    renderHomeMatch();
  };
  if (writeEl) writeEl.addEventListener('input', () => {
    clearTimeout(homeMatchTimer);
    const text = writeEl.value.trim();
    if (!text) {
      homeMatchSeq++;
      homeMatch = { text: '', items: [], idx: 0, selected: false };
      renderHomeMatch();
      return;
    }
    homeMatchTimer = setTimeout(() => fetchHomeMatch(text), 420);
  });
  const writeGo = $('#home-write-go', viewEl);
  if (writeGo) writeGo.onclick = async () => {
    clearTimeout(homeMatchTimer);
    const text = writeEl ? writeEl.value.trim() : '';
    if (!text) { toast('先写点想法吧'); if (writeEl) writeEl.focus(); return; }
    if (homeMatch.text !== text) await fetchHomeMatch(text);
    const fresh = homeMatch.text === text;
    const item = fresh && homeMatch.selected ? homeItem() : null;
    openWriteSheet({
      mode: 'free',
      presetText: text,
      presetVerse: item,
      presetSuggestions: fresh ? homeMatch.items : [],
      presetLinks: homeDetect ? homeDetect.links() : [],
    });
  };

  const resumeLine = $('#home-resume-line', viewEl);
  const last = readLastRead();
  if (resumeLine) {
    resumeLine.hidden = !last;
    resumeLine.innerHTML = last
      ? `<span class="resume-tag">上次读到</span><b>${disp(last.title || last.id || '')}</b><span class="r-txt">${last.detail ? `· ${disp(last.detail)}` : ''}</span>`
      : '';
  }
  const resumeBtn = $('[data-people-resume]', viewEl);
  if (resumeBtn) {
    resumeBtn.classList.toggle('is-empty', !last);
    resumeBtn.onclick = () => {
      const cur = readLastRead();
      if (!cur) { toast('还没有阅读记录，点下面人物开始读'); return; }
      const target = homeResumePath(cur);
      if (target) navigate(target);
    };
  }

  const gridEl = $('#home-people-grid', viewEl);
  const shuffleBtn = $('[data-people-shuffle]', viewEl);
  let homePeople = [];
  let homeShown = [];
  let homeSeen = new Set();
  const drawPeople = (list) => {
    if (!gridEl) return;
    if (!list.length) {
      gridEl.innerHTML = '<div class="empty" style="grid-column:1/-1">暂时没有可读的人物</div>';
      return;
    }
    gridEl.innerHTML = list.map((p) => `<a class="pcard" href="#/author/${encodeURIComponent(p.author)}" title="${esc(p.author)} · 共 ${Number(p.comment_count || 0)} 条评论">
      <span class="pcard-top"><b>${disp(p.author)}</b><em>${disp(p.dynasty || '')}</em></span>
      <span class="pcard-num"><b>${fmtNumber(p.comment_count || 0)}</b><span>评论</span></span>
    </a>`).join('');
  };
  if (shuffleBtn) shuffleBtn.onclick = () => {
    if (!homePeople.length) return;
    if (homePeople.length <= HOME_PEOPLE_BATCH) { toast('人物已经全部看过了'); return; }
    const shownSet = new Set(homeShown);
    const unseen = homePeople.filter((p) => !homeSeen.has(p.author));
    let picked = shuffledCopy(unseen).slice(0, HOME_PEOPLE_BATCH);
    if (picked.length < HOME_PEOPLE_BATCH) {
      // 本轮余下不足一屏：用其他不在当前屏的人补齐，然后开始新一轮
      const pickedSet = new Set(picked.map((p) => p.author));
      const filler = homePeople.filter((p) => !pickedSet.has(p.author) && !shownSet.has(p.author));
      picked = picked.concat(shuffledCopy(filler).slice(0, HOME_PEOPLE_BATCH - picked.length));
      homeSeen = new Set(picked.map((p) => p.author));
    } else {
      picked.forEach((p) => homeSeen.add(p.author));
    }
    // 随机抽中后仍按综合排序展示，保持和首屏一致的体感
    const rank = new Map(homePeople.map((p, i) => [p.author, i]));
    picked.sort((a, b) => (rank.get(a.author) ?? 0) - (rank.get(b.author) ?? 0));
    homeShown = picked.map((p) => p.author);
    drawPeople(picked);
  };
  try {
    const data = await api('/people/board', { token: '' });
    if (epoch !== myEpoch) return;
    // 接口已按综合分排序；每次进首页都从第一名重新取前 12 人，评论变化后自动反映
    homePeople = Array.isArray(data.items) ? data.items : [];
    const first = homePeople.slice(0, HOME_PEOPLE_BATCH);
    homeShown = first.map((p) => p.author);
    homeSeen = new Set(homeShown);
    drawPeople(first);
  } catch (error) {
    if (epoch === myEpoch && gridEl) {
      gridEl.innerHTML = '<div class="empty" style="grid-column:1/-1">人物载入失败，稍后再试</div>';
    }
  }
}

/* ---------- 我的诗路 · 灵感主屏 ---------- */

// 一屏只回答两个问题：我写了多少句、关联了多少首。
// 写引导在上，下面并列「我写过的」（具体评论）与「我遇到的诗」（诗句），
// 两个数字严格等于两个列表的长度，点数字直达对应内容流。
async function renderMyPath(myEpoch, focus, container = null) {
  const body = container || $('#me-path-body');
  if (!body) return;
  viewEl.onclick = null;
  body.innerHTML = `<div class="mypath">${loading('整理你的诗路…')}</div>`;

  try {
    const data = await api('/me/overview?recent_limit=500&poems_limit=500');
    if (epoch !== myEpoch) return;
    const stats = data.stats || {};
    const recent = data.recent || [];
    const poems = data.poems || [];
    const imagery = data.imagery || [];
    const starters = data.starters || [];
    const written = Number(stats.written ?? recent.length);
    const poemsCount = Number(stats.poems ?? poems.length);
    const isNew = !written && !poemsCount && !!starters.length;
    const SHOW = 6;
    let writtenOpen = focus === 'written';
    let poemsOpen = false;

    // 卡片点击进全诗弹层；列表仍留给替换/刷新时复用
    libraryResults = isNew ? starters : poems;

    body.innerHTML = `<div class="mypath">
      <div id="home-notif" data-home-notif hidden></div>

      ${isNew ? `
      <div class="mp-sec mp-primary">
        <div class="sec-title"><span>先借一句诗起笔</span><em>点卡片，看全诗 · 写评论</em></div>
        <div class="mp-poems" id="mp-starters">${starters.map((item, i) => poemEncounterCard(item, i)).join('')}</div>
      </div>` : `
      <div class="mp-sec mp-primary">
        <div class="sec-title"><span>我写过的</span><em>${written} 句</em></div>
        ${(written || poemsCount) ? pathHero(written, poemsCount) : ''}
        <div id="mp-recent"></div>
        <div id="mp-recent-more"></div>
      </div>

      <div class="mp-sec mp-primary">
        <div class="sec-title"><span>我遇到的诗</span><em>${poemsCount} 首</em></div>
        <div class="mp-poems" id="mp-poems"></div>
        <div id="mp-poems-more"></div>
      </div>`}

      ${imagery.length ? `
      <div class="mp-sec">
        <div class="sec-title"><span>我的意象</span><em>顺着写过的意象读诗</em></div>
        <div class="mp-imagery">${imagery.map(pathClueChip).join('')}</div>
      </div>` : ''}

      <div id="ec-root"></div>
    </div>`;

    function draw() {
      const rList = $('#mp-recent', body);
      const rMore = $('#mp-recent-more', body);
      const rItems = writtenOpen ? recent : recent.slice(0, SHOW);
      if (rList) rList.innerHTML = rItems.length
        ? rItems.map(pathRecentCard).join('')
        : '<div class="empty">写下第一句，这里就能接着写</div>';
      if (rMore) rMore.innerHTML = recent.length > SHOW
        ? `<button class="mp-expand" data-expand="written">${writtenOpen ? '收起' : `看全部 ${written} 句 ›`}</button>`
        : '';

      const pList = $('#mp-poems', body);
      const pMore = $('#mp-poems-more', body);
      const pItems = poemsOpen ? poems : poems.slice(0, SHOW);
      if (pList) pList.innerHTML = pItems.length
        ? pItems.map((item, i) => poemEncounterCard(item, i)).join('')
        : '<div class="empty">写下感想，遇见的诗会留在这里</div>';
      if (pMore) pMore.innerHTML = poems.length > SHOW
        ? `<button class="mp-expand" data-expand="poems">${poemsOpen ? '收起' : `看全部 ${poemsCount} 首 ›`}</button>`
        : '';
    }
    draw();
    // 「回响」S2：只追加在原有区块之后，原有布局与交互不动
    ecLoad(body, myEpoch, isNew);

    body.onclick = (event) => {
      if (ecHandleClick(event, body, myEpoch, isNew)) return;
      // 消息提醒条 → 打开通知列表
      if (event.target.closest('[data-home-notif]')) {
        openNotificationSheet();
        return;
      }
      // 两个数字 → 展开并定位到对应内容流
      const stat = event.target.closest('[data-stat]');
      if (stat) {
        event.preventDefault();
        const kind = stat.dataset.stat;
        if (kind === 'poems') {
          poemsOpen = true;
          draw();
          const el = $('#mp-poems', body);
          if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        } else {
          writtenOpen = true;
          draw();
          const el = $('#mp-recent', body);
          if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
        return;
      }
      const exp = event.target.closest('[data-expand]');
      if (exp) {
        if (exp.dataset.expand === 'written') writtenOpen = !writtenOpen;
        else poemsOpen = !poemsOpen;
        draw();
        return;
      }
      // 「我写过的」→ 回到这棵树续写（view=owner）
      const openBtn = event.target.closest('[data-open-tree]');
      if (openBtn) {
        event.preventDefault();
        const view = openBtn.dataset.view === 'public' ? 'public' : 'owner';
        navigate(`/tree/${encodeURIComponent(openBtn.dataset.openTree)}?view=${view}`);
      }
    };

    // 消息提醒条：有未读时在写引导下方显示一条，点开通知列表；
    // 新的别人回复同时弹一个醒目的小浮层（同一条只弹一次，见 maybePopNotification）。
    const notifBox = $('#home-notif', body);
    api('/notifications?limit=10')
      .then((data) => {
        if (epoch !== myEpoch || !notifBox || !data.unread_count) return;
        const item = (data.items || []).find((n) => !n.is_read);
        if (!item) return;
        notifBox.hidden = false;
        notifBox.innerHTML = `<span class="hn-dot"></span><span>${notifText(item)}</span><span class="hn-go">查看 ›</span>`;
        maybePopNotification(item);
      })
      .catch(() => {});
  } catch (error) {
    if (epoch === myEpoch) body.innerHTML = `<div class="mypath">${errorView(error.message)}</div>`;
  }
}

// 成就条：只留两句「N 句心事 · N 首诗词」，一行紧凑呈现；点左/右展开对应内容流。
function pathHero(written, poems) {
  return `<div class="mp-hero">
    <button class="mp-stat" data-stat="written"><b>${written}</b><span>句心事</span></button>
    <i class="mp-sep" aria-hidden="true"></i>
    <button class="mp-stat" data-stat="poems"><b>${poems}</b><span>首诗词</span></button>
  </div>`;
}

// 「我最近写的」卡片：显示我的接力正文 + 所属树根诗名，点卡片回树续写。
function pathRecentCard(item) {
  const tree = [item.tree_title, item.tree_author].filter(Boolean).join(' · ');
  return `<article class="mp-recent" data-open-tree="${esc(item.tree_id)}">
    <div class="mp-recent-text">${disp(item.content)}</div>
    <div class="mp-recent-meta">${tree ? `《${disp(tree)}》 · ` : '想法 · '}${fmtTime(item.created_at)} · <span class="mp-continue">续写 ›</span></div>
  </article>`;
}

// 全站诗句卡统一版式（公共树卡）：朱砂大字整句 + 虚线 + 诗名·作者｜补充 + 可选预览。
// 卡片上不再有独立写作按钮：整张卡片（或其中任一状态）点开都是完整诗文弹层，
// 在弹层里选句、看评论，再写评论。灵感页、订阅流、检索结果、联想、索引、
// 我遇到的诗、诗单详情全部走这一个函数。
function poemCard(item, opt = {}) {
  const { meta = '', preview } = opt;
  const line = fullLine(item);
  // 全站诗句卡统一：主句下方带「接下来的两三句」淡色预览（与检索结果一致）。
  // 调用方传 preview 可覆盖预览文案，传空串可关闭。
  const prevText = preview === undefined ? nextLinesPreview(item, 2) : preview;
  const byline = [item.dynasty, item.author].filter(Boolean).join(' · ') || '佚名';
  const title = item.title || '未题';
  const parts = [disp(title), disp(byline), meta ? disp(meta) : ''].filter(Boolean);
  // 两个轻状态：我评过/提到过（已遇）+ 目前公开评论数；零评论不显示数字，避免满屏 0。
  const cc = Number(item.comment_count || 0);
  const badges = [
    item.my_comment ? '<span class="pc-seen" title="我评过或提到过这首诗">已遇</span>' : '',
    cc > 0
      ? `<span class="pc-cc" role="button" tabindex="0" data-open-comments="1" data-verse-id="${esc(item.verse_id || '')}" data-verse-q="${esc(line)}" data-focus="${esc(line)}" title="查看这 ${cc} 条评论">${cc > 99 ? '99+' : cc} 条评论</span>`
      : '',
  ].filter(Boolean).join('');
  const stats = badges ? `<span class="pc-stats">${badges}</span>` : '';
  return `<article class="node encounter" data-verse-id="${esc(item.verse_id || '')}" data-verse-q="${esc(line)}" data-focus="${esc(line)}">
    <div class="seed poem-look" title="查看全诗" data-verse-id="${esc(item.verse_id || '')}" data-verse-q="${esc(line)}" data-focus="${esc(line)}">${disp(line)}</div>
    <div class="cnt"><span>${parts.join(' · ')}</span>${stats}</div>
    ${prevText ? `<div class="prev">${disp(prevText)}</div>` : ''}
  </article>`;
}

// 兼容薄包装：统一到 poemCard，保留函数名供检索联想/订阅流调用。
function verseCard(item, index) {
  return poemCard(item, { index, preview: nextLinesPreview(item, 2) });
}

// 「我遇到的诗」卡：公共树卡版式 + 后续诗句淡色预览。
function poemEncounterCard(item, index) {
  const meta = item.last_at ? fmtTime(item.last_at) : '';
  return poemCard(item, { index, meta, preview: nextLinesPreview(item, 2) });
}

// 诗句后续句预览（检索/索引卡补充一联，让卡片有层次但不堆整诗）。
// 兼容 paragraphs 挂在 item 顶层或 item.poem 下；优先取「当前整句之后」的
// 下一两行，检索命中诗中段时也能顺着往下读，而不是退回全诗开头。
function nextLinesPreview(item, max = 2) {
  const lines = (Array.isArray(item.paragraphs) && item.paragraphs.length)
    ? item.paragraphs
    : (item.poem && Array.isArray(item.poem.paragraphs) ? item.poem.paragraphs : []);
  const shown = fullLine(item);
  const hit = lines.findIndex((l) => sameLine(l, shown));
  const rest = (hit >= 0 ? lines.slice(hit + 1) : lines)
    .filter((l) => !sameLine(l, shown) && l && !/^[，。！？]$/.test(l));
  return rest.slice(0, max).join('　');
}

// 意象版图 chip：朝代/作者进现有索引页，意象进意象索引页（复用全局委托）。
function pathClueChip(clue) {
  const kind = clue.kind === 'dynasty' || clue.kind === 'author' ? clue.kind : 'imagery';
  const attr = kind === 'imagery' ? 'data-clue-kind' : 'data-idx-kind';
  const valAttr = kind === 'imagery' ? 'data-clue-val' : 'data-idx-val';
  return `<a class="mp-clue" ${attr}="${kind}" ${valAttr}="${esc(clue.value)}" title="查看相关诗词">#${disp(clue.value)}<i>${clue.count}</i></a>`;
}

// 评论独立页（底栏「评论」tab）：公共广场，鼓励每个人写下自己的解读。
/* ---------- 讨论广场（v0.104.0：树 = 帖、节点 = 楼） ---------- */

/* ---------- 讨论广场 · 待续话题（T1：话题为主、诗句标红、提出人淡化、无树概念） ---------- */
let plazaTab = 'topics';
const tpState = { items: [], open: '', lit: true, detects: {} };

function tpRelFor(p) {
  const text = (p.short || '') + (p.answers || []).map((a) => (a.quote || '') + (a.title || '')).join('');
  const map = [
    [/夫妻|一心|贫贱|生死/, /夫妻|一心|贫贱|生死/],
    [/劳动|门前土|炭|刈麦|百姓/, /劳动|门前土|炭|刈麦|百姓/],
    [/边塞|战士|黄河远上|夜光杯|雁飞/, /边塞|战士|黄河远上|夜光杯|雁飞/],
    [/心情|悠悠|知音|迷惘|失落/, /心情|悠悠|知音|迷惘|失落/],
  ];
  return tpState.items.filter((x) => String(x.id) !== String(p.id)).filter((x) => {
    const other = (x.short || '') + (x.answers || []).map((a) => (a.quote || '') + (a.title || '')).join('');
    for (const [a, b] of map) if (a.test(text) && b.test(other)) return true;
    return false;
  }).slice(0, 2);
}

function tpAnswerHtml(content) {
  const m = String(content || '').match(/^(「[^」]+」)([\s\S]*)$/);
  return m ? `<span class="tp-quote">${esc(m[1])}</span>${esc(m[2])}` : esc(content || '');
}

function tpCardHtml(p) {
  const key = String(p.id);
  const open = tpState.open === key;
  const rel = tpRelFor(p);
  const answers = p.answers || [];
  const replies = p.replies || [];
  const canAnswer = p.can_answer !== false;
  return `<article class="tp-card ${open ? 'tp-open' : ''}">
    <button type="button" class="tp-q" data-tp-open="${esc(key)}">
      <b>${esc(p.short || p.question)}</b><span class="tp-chev">›</span>
    </button>
    <div class="tp-meta">${esc(p.asker)} · ${esc(p.date || '')}${replies.length ? ` · ${replies.length} 条回答` : ''}</div>
    ${open ? `<div class="tp-body">
      ${answers.length ? `<button type="button" class="tp-lit ${tpState.lit ? 'on' : ''}" data-tp-lit><span>后来替你找到的 ${answers.length} 句</span><span class="tp-chev">›</span></button>
      ${tpState.lit ? `<div class="tp-verses">${answers.map((v) => `<button type="button" class="tp-v" data-tp-verse="${esc(v.verse_id || '')}" data-tp-q="${esc(v.quote || '')}" data-tp-a="${esc([v.author, v.title ? `《${v.title}》` : ''].filter(Boolean).join(''))}"><b>${disp(v.quote || '')}</b><span>${disp([v.author, v.title ? `《${v.title}》` : ''].filter(Boolean).join(''))}</span></button>`).join('')}</div>` : ''}` : ''}
      ${replies.map((r) => `<div class="tp-reply ${r.mine ? 'tp-mine' : ''}">${tpAnswerHtml(r.content)}<small>${esc(r.author)}</small></div>`).join('')}
      ${canAnswer ? `<div class="tp-compose">
        <textarea data-tp-input="${esc(key)}" placeholder="接一句你的回答…"></textarea>
        ${detectBoxHtml()}
        <div class="tp-acts"><button type="button" class="tp-send" data-tp-send="${esc(key)}">接上</button></div>
      </div>` : `<p class="tp-meta">登录后即可接一句</p>`}
      ${rel.length ? `<div class="tp-rel"><span>相关</span>${rel.map((x) => `<button type="button" data-tp-open="${esc(x.id)}">${esc(x.short)}</button>`).join('')}</div>` : ''}
    </div>` : ''}
  </article>`;
}

function tpBindDetects(root) {
  tpState.detects = {};
  root.querySelectorAll('.tp-compose').forEach((box) => {
    const ta = $('textarea', box);
    const key = ta && ta.dataset.tpInput;
    if (ta && key) tpState.detects[key] = bindDetectBox({ el: box, noteEl: ta });
  });
}

function tpRenderList(myEpoch) {
  const listEl = $('#plaza-list');
  if (!listEl) return;
  listEl.innerHTML = tpState.items.length
    ? tpState.items.map(tpCardHtml).join('')
    : '<div class="empty-box">还没有可接的话题。</div>';
  tpBindDetects(listEl);
  if (tpState.open) {
    const q = $(`[data-tp-open="${CSS.escape(tpState.open)}"]`, listEl);
    if (q) q.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }
}

function tpOpenVerseSheet(quote, src, myEpoch) {
  const { el, close } = openSheet(`<div class="sheet-head"><b>用这句接上</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="tp-sheet">
      <div class="sheet-q">${disp(quote)}</div>
      <div class="sheet-src">${disp(src)}</div>
      <div class="sheet-acts">
        <button type="button" class="btn tp-use" data-tp-use>用这句接上</button>
        <button type="button" class="btn ghost" data-close>关闭</button>
      </div>
    </div>`);
  const use = $('[data-tp-use]', el);
  if (use) use.onclick = () => {
    close();
    const ta = $(`[data-tp-input="${CSS.escape(tpState.open)}"]`);
    if (!ta) return;
    ta.value = '「' + quote + '」';
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    ta.focus();
  };
}

async function tpLoad(myEpoch) {
  try {
    const data = await api('/discover/topics');
    if (epoch !== myEpoch) return;
    tpState.items = data.items || [];
    if (!tpState.open) {
      const first = tpState.items.find((p) => (p.replies || []).length) || tpState.items[0];
      tpState.open = first ? String(first.id) : '';
    }
    tpState.lit = true;
    tpRenderList(myEpoch);
  } catch (error) {
    if (epoch !== myEpoch) return;
    const listEl = $('#plaza-list');
    if (listEl) listEl.innerHTML = errorView(error.message);
  }
}

async function tpPostAnswer(treeId, questionNodeId, text, links) {
  if (!session.token) { toast('登录后才能接一句'); navigate('/me?from=write'); return false; }
  try {
    await api(`/trees/${encodeURIComponent(treeId)}/nodes`, {
      method: 'POST',
      body: {
        parent_id: questionNodeId,
        type: 'note',
        content: text,
        anchor_verse_id: '',
        verse_links: links || [],
        client_token: 'tp-' + questionNodeId + '-' + Date.now(),
      },
    });
    toast('已接上');
    return true;
  } catch (error) {
    toast(error.message || '接上失败');
    return false;
  }
}

/* 广场与「我参与的」共用：区块内扁平条目——正文为主、挂诗为朱砂细线引用 */
function plazaItemHtml(post) {
  const root = post.root || {};
  const main = post.main || {};
  const author = main.author || {};
  const nickname = author.nickname || '匿名';
  const isText = post.kind === 'text';
  const priv = post.visibility === 'private';
  const rootFirst = root.content || (Array.isArray(root.paragraphs) && root.paragraphs[0]) || '';
  const shown = completeVerse(rootFirst || root.title || '', root.paragraphs) || rootFirst || root.title || '';
  const src = `${root.title ? `《${disp(root.title)}》` : ''}${root.author ? ` · ${disp(root.author)}` : ''}`;
  const tags = [];
  if (isText && !priv) tags.push('<span class="pitem-tag text">纯文字</span>');
  if (priv) tags.push('<span class="pitem-tag self">仅自己可见</span>');
  const titleText = priv && isText ? '我的想法' : (post.title || '');
  const title = titleText ? `<div class="pitem-title">${disp(titleText)}</div>` : '';
  const body = post.body ? `<div class="pitem-body">${disp(post.body)}</div>` : '';
  const poem = isText ? '' : `<div class="pitem-poem poem-look" title="查看全诗" data-verse-id="${esc(root.verse_id || '')}" data-verse-q="${esc(shown)}" data-focus="${esc(shown)}"><span class="pp-line">${disp(shown || '未题')}</span>${src ? `<span class="pp-src">${src}</span>` : ''}</div>`;
  const count = Number(post.reply_count || 0);
  const foot = count
    ? `<div class="pitem-foot"><span class="pf-rep">${count} 条回复</span><span>最后回复 · ${fmtTime(post.last_active_at)}</span></div>`
    : `<div class="pitem-foot"><span class="pf-rep zero">暂无回复</span><span></span></div>`;
  const href = priv
    ? `/tree/${encodeURIComponent(post.tree_id)}?view=owner`
    : `/post/${encodeURIComponent(post.tree_id)}`;
  return `<article class="pitem" data-card-href="${href}" role="link" tabindex="0">
    <div class="pitem-head">
      <span class="pitem-ava">${esc(initials(nickname))}</span>
      <span class="pitem-name">${esc(nickname)}</span>${tags.join('')}
      <time class="pitem-time">${fmtTime(main.created_at || post.created_at)}</time>
    </div>
    ${title}${body}${poem}${foot}
  </article>`;
}

function plazaItemsHtml(posts) {
  const list = (posts || []).slice();
  if (plazaSort === 'hot') {
    list.sort((a, b) => (Number(b.reply_count || 0) - Number(a.reply_count || 0))
      || String(b.last_active_at || '').localeCompare(String(a.last_active_at || '')));
  } else {
    list.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || ''))
      || String(b.last_active_at || '').localeCompare(String(a.last_active_at || '')));
  }
  if (!list.length) return '<div class="empty-box">广场上还没有帖子，来写第一条。</div>';
  return list.map(plazaItemHtml).join('');
}

async function renderDiscoverPage(myEpoch) {
  viewEl.onclick = null;
  viewEl.innerHTML = `<section class="page">
    <div id="home-body"></div>
  </section>`;
  await renderDiscover(myEpoch);
}

async function renderDiscover(myEpoch) {
  const body = $('#home-body');
  if (!body) return;
  viewEl.onclick = null;
  body.innerHTML = `
    <section class="hb plaza-box${plazaTab === 'topics' ? ' plaza-topics' : ''}">
      <div class="hb-head">
        <h2>讨论广场</h2>
        <button class="plaza-write" type="button" data-compose>＋ 写想法</button>
      </div>
      <div class="plaza-tabs">
        <div class="ptabs" role="tablist">
          <button type="button" class="ptab${plazaTab === 'topics' ? ' on' : ''}" data-plaza-tab="topics">待续话题</button>
          <button type="button" class="ptab${plazaTab === 'posts' ? ' on' : ''}" data-plaza-tab="posts">全部帖子</button>
        </div>
        <a class="plaza-mine" href="#/discover/mine">我参与的 ›</a>
      </div>
      <div class="tp-sorts" id="tp-sorts"${plazaTab === 'topics' ? ' hidden' : ''}>
        <button type="button" class="tp-sort${plazaSort === 'new' ? ' on' : ''}" data-plaza-sort="new">最新</button>
        <button type="button" class="tp-sort${plazaSort === 'hot' ? ' on' : ''}" data-plaza-sort="hot">热门</button>
      </div>
      <div class="plaza-list" id="plaza-list">${loading('…')}</div>
    </section>`;
  viewEl.onclick = (event) => {
    const tabBtn = event.target.closest('[data-plaza-tab]');
    if (tabBtn) {
      const next = tabBtn.dataset.plazaTab === 'posts' ? 'posts' : 'topics';
      if (next === plazaTab) return;
      plazaTab = next;
      body.querySelectorAll('[data-plaza-tab]').forEach((el) => el.classList.toggle('on', el.dataset.plazaTab === plazaTab));
      const box = body.querySelector('.plaza-box');
      if (box) box.classList.toggle('plaza-topics', plazaTab === 'topics');
      const sorts = $('#tp-sorts', body);
      if (sorts) sorts.hidden = plazaTab === 'topics';
      const listEl = $('#plaza-list');
      if (plazaTab === 'topics') tpLoad(myEpoch);
      else if (listEl) listEl.innerHTML = plazaItemsHtml(listEl.__posts || []);
      return;
    }
    const sortBtn = event.target.closest('[data-plaza-sort]');
    if (sortBtn) {
      const next = sortBtn.dataset.plazaSort === 'hot' ? 'hot' : 'new';
      if (next === plazaSort) return;
      plazaSort = next;
      body.querySelectorAll('[data-plaza-sort]').forEach((el) => el.classList.toggle('on', el.dataset.plazaSort === plazaSort));
      const listEl = $('#plaza-list');
      if (listEl && listEl.__posts) listEl.innerHTML = plazaItemsHtml(listEl.__posts);
      return;
    }
    const verse = event.target.closest('[data-tp-verse]');
    if (verse) { tpOpenVerseSheet(verse.dataset.tpQ, verse.dataset.tpA, myEpoch); return; }
    if (event.target.closest('[data-tp-lit]')) { tpState.lit = !tpState.lit; tpRenderList(myEpoch); return; }
    const open = event.target.closest('[data-tp-open]');
    if (open) {
      const k = String(open.dataset.tpOpen);
      tpState.open = tpState.open === k ? '' : k;
      tpState.lit = true;
      tpRenderList(myEpoch);
      return;
    }
    const send = event.target.closest('[data-tp-send]');
    if (send) {
      const k = String(send.dataset.tpSend);
      const ta = $(`[data-tp-input="${CSS.escape(k)}"]`);
      const val = ta ? ta.value.trim() : '';
      if (!val) { toast('先写一句'); return; }
      const p = tpState.items.find((x) => String(x.id) === k);
      if (!p) return;
      const links = tpState.detects[k] ? tpState.detects[k].links() : [];
      tpPostAnswer(p.tree_id, p.question_node_id, val, links).then((ok) => {
        if (ok) tpLoad(myEpoch);
      });
      return;
    }
  };

  try {
    const data = await api('/discover/feed');
    if (epoch !== myEpoch) return;
    const listEl = $('#plaza-list');
    if (!listEl) return;
    listEl.__posts = data.posts || [];
    if (plazaTab === 'topics') tpLoad(myEpoch);
    else listEl.innerHTML = plazaItemsHtml(listEl.__posts);
  } catch (error) {
    if (epoch !== myEpoch) return;
    const listEl = $('#plaza-list');
    if (listEl) listEl.innerHTML = errorView(error.message);
  }
}

/* ---------- 我参与的 ---------- */

function plazaReplyItem(item) {
  const post = item.post || {};
  const root = post.root || {};
  const isText = post.kind === 'text';
  const book = root.title ? `《${disp(root.title)}》` : '这首诗';
  const where = isText
    ? `在「${disp(post.title || truncate(post.body || '', 16) || '纯文字帖')}」下`
    : `在${book}的帖子下`;
  const me = (session.user && session.user.nickname) || '我';
  return `<article class="pitem" data-card-href="/post/${encodeURIComponent(item.tree_id)}" role="link" tabindex="0">
    <div class="pitem-head">
      <span class="pitem-ava">${esc(initials(me))}</span>
      <span class="pitem-name">${esc(me)}</span>
      <time class="pitem-time">${fmtTime(item.created_at)}</time>
    </div>
    <div class="pitem-body">${disp(item.content)}</div>
    <div class="pitem-src">${where}${item.reply_to ? ` 回复 <b>${esc(item.reply_to)}</b>` : ''}</div>
  </article>`;
}

function drawDiscussionsMine(data) {
  const posts = data.posts || [];
  const replies = data.replies || [];
  const tab = plazaMineTab === 'replies' ? 'replies' : 'posts';
  const listHtml = tab === 'posts'
    ? (posts.length ? posts.map(plazaItemHtml).join('') : '<div class="empty-box">还没有发过帖子。</div>')
    : (replies.length ? replies.map(plazaReplyItem).join('') : '<div class="empty-box">还没有回复过别人。</div>');
  viewEl.innerHTML = `<section class="page">
    <section class="hb plaza-box">
      <div class="hb-head">
        <h2>我参与的</h2>
        <button class="plaza-write" type="button" data-compose>＋ 写想法</button>
      </div>
      <div class="plaza-tabs">
        <div class="ptabs" role="tablist">
          <button type="button" class="ptab${tab === 'posts' ? ' on' : ''}" data-mine-tab="posts">我发的帖</button>
          <button type="button" class="ptab${tab === 'replies' ? ' on' : ''}" data-mine-tab="replies">我的回复</button>
        </div>
        <a class="plaza-mine" href="#/discover">‹ 讨论广场</a>
      </div>
      <div class="plaza-list">${listHtml}</div>
    </section>
  </section>`;
  viewEl.onclick = (event) => {
    const btn = event.target.closest('[data-mine-tab]');
    if (!btn) return;
    const next = btn.dataset.mineTab === 'replies' ? 'replies' : 'posts';
    if (next === plazaMineTab) return;
    plazaMineTab = next;
    drawDiscussionsMine(data);
  };
}

async function renderDiscoverMine(myEpoch) {
  viewEl.innerHTML = `<section class="page">${loading('载入…')}</section>`;
  let data;
  try {
    data = await api('/me/discussions');
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">
      <div class="back-row"><button class="back" type="button" data-back data-back-to="/discover">‹ 讨论广场</button></div>
      ${errorView(error.message)}
    </section>`;
    return;
  }
  if (epoch !== myEpoch) return;
  drawDiscussionsMine(data);
}

/* ---------- 帖子详情（主帖 + 楼层回复 + 楼内回复 + 底部回帖） ---------- */

function postMainNode(tree) {
  const nodes = (Array.isArray(tree.nodes) ? tree.nodes : [])
    .filter((n) => n && n.status !== 'deleted' && String(n.content || '').trim());
  const ownerId = (tree.owner && tree.owner.id) || '';
  return nodes.find((n) => n.author && n.author.id === ownerId) || nodes[0] || null;
}

function postFloors(tree, main) {
  const nodes = (Array.isArray(tree.nodes) ? tree.nodes : [])
    .filter((n) => n && n.status !== 'deleted' && n.id !== (main && main.id));
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const roots = [];
  const subs = new Map();
  for (const node of nodes) {
    let parent = node.parent_id && byId.has(node.parent_id) ? byId.get(node.parent_id) : null;
    if (parent) {
      let guard = 0;
      while (parent && parent.parent_id && byId.has(parent.parent_id) && guard < 20) {
        parent = byId.get(parent.parent_id);
        guard += 1;
      }
    }
    if (parent && parent.id !== node.id) {
      if (!subs.has(parent.id)) subs.set(parent.id, []);
      subs.get(parent.id).push(node);
    } else {
      roots.push(node);
      if (!subs.has(node.id)) subs.set(node.id, []);
    }
  }
  return { roots, subs, byId };
}

function postReplyHtml(node, floor, subs, byId) {
  const author = (node.author && node.author.nickname) || '匿名';
  const subHtml = (subs || []).map((sub) => {
    const subAuthor = (sub.author && sub.author.nickname) || '匿名';
    const parent = sub.parent_id && byId.get(sub.parent_id);
    const parentName = parent && parent.author ? parent.author.nickname : '';
    return `<div class="sub">
      <span class="p-ava sm">${esc(initials(subAuthor))}</span>
      <div class="sub-text"><b>${esc(subAuthor)}</b>${parentName ? ` 回复 <span class="to">@${esc(parentName)}</span>` : ''}：${renderLinkedText(sub.content || '', sub.verse_links || [], sub.anchor || null)}</div>
    </div>`;
  }).join('');
  return `<div class="reply" data-r="${esc(node.id)}">
    <span class="p-ava">${esc(initials(author))}</span>
    <div class="reply-body">
      <div class="reply-head"><b>${esc(author)}</b><span class="floor">${floor} 楼</span><time>${fmtTime(node.created_at)}</time></div>
      <div class="reply-text">${renderLinkedText(node.content || '', node.verse_links || [], node.anchor || null)}</div>
      <div class="reply-acts"><button type="button" data-reply-to="${esc(node.id)}" data-reply-name="${esc(author)}">回复</button></div>
      ${subHtml ? `<div class="subs">${subHtml}</div>` : ''}
    </div>
  </div>`;
}

function drawPost(tree) {
  document.body.classList.add('post-open');
  const root = tree.root || {};
  const isText = !root.verse_id;
  const main = postMainNode(tree);
  const backRow = `<div class="back-row">
      <button class="back" type="button" data-back data-back-to="/discover">‹ 讨论广场</button>
      <button class="back" type="button" data-share-post>分享</button>
    </div>`;
  if (!main) {
    viewEl.innerHTML = `<section class="page post-page">${backRow}<div class="empty-box">这条帖子还没有内容。</div></section>`;
    return;
  }
  const author = (main.author && main.author.nickname) || '匿名';
  const mainContent = String(main.content || '').trim();
  let title = '';
  let body = mainContent;
  if (isText) {
    const lines = mainContent.split('\n');
    if (lines.length > 1 && lines.slice(1).join('\n').trim()) {
      title = lines[0].trim();
      body = lines.slice(1).join('\n').trim();
    } else {
      const m = mainContent.match(/^(.{4,30}?[。！？!?])([\s\S]+)$/);
      if (m && m[2].trim()) {
        title = m[1].trim();
        body = m[2].trim();
      }
    }
  }
  const paras = Array.isArray(root.paragraphs) ? root.paragraphs.filter(Boolean) : [];
  const anchorLine = root.content || paras[0] || root.title || '';
  const rootVerse = tree.__rootVerse || null;
  // v0.104.4：详情页挂诗区复用树页诗卡排版（居中诗题 + 朝代·作者 + 整诗分行），不再逐句一行、大段朱砂字
  const stanzasForPost = (rootVerse && rootVerse.poem && rootVerse.poem.stanzas) || root.stanzas;
  const stanzaHtml = stanzaLines(stanzasForPost, anchorLine);
  const groupedLines = groupIntoLines(paras);
  const poemLines = stanzaHtml
    ? stanzaHtml
    : groupedLines.length
      ? renderRows(groupIntoRows(paras), anchorLine, clauseSpans)
      : `<div class="l">${disp(root.content || root.title || '未题')}</div>`;
  const prologue = ((rootVerse && rootVerse.prologue) || '').trim();
  const prologueHtml = prologue ? `<div class="poem-sheet-prologue">${disp(prologue)}</div>` : '';
  const byline = bylineChips(
    (rootVerse && rootVerse.dynasty) || root.dynasty,
    (rootVerse && rootVerse.author) || root.author
  );
  const poemTitle = (rootVerse && rootVerse.title) || root.title || '';
  const verse = isText ? '' : `<section class="root-card post-poem-card">
      <div class="poem-title poem-look" title="查看全诗" data-verse-id="${esc(root.verse_id || '')}" data-verse-q="${esc(anchorLine)}" data-focus="${esc(anchorLine)}">${disp(poemTitle || anchorLine || '未题')}</div>
      <div class="meta">${byline}</div>
      ${prologueHtml}
      <div class="root-poem">${poemLines}</div>
    </section>`;
  const floors = postFloors(tree, main);
  const count = floors.roots.reduce((n, r) => n + 1 + (floors.subs.get(r.id) || []).length, 0);
  const repliesHtml = floors.roots.length
    ? floors.roots.map((node, i) => postReplyHtml(node, i + 1, floors.subs.get(node.id) || [], floors.byId)).join('')
    : '<div class="empty-box">还没有回复，来说第一句。</div>';
  const tags = [
    isText ? '<span class="p-tag text">纯文字</span>' : '',
    tree.visibility === 'private' ? '<span class="p-tag self">仅自己可见</span>' : '',
  ].filter(Boolean).join('');
  const canReply = Boolean(tree.permissions && tree.permissions.can_reply) || !session.token;

  viewEl.innerHTML = `<section class="page post-page">
    ${backRow}
    <article class="post-full${isText ? ' text-post' : ''}">
      ${title ? `<h2 class="pf-title">${disp(title)}</h2>` : ''}
      ${verse}
      <div class="pf-text">${renderLinkedText(body, main.verse_links || [], main.anchor || null)}</div>
      <div class="p-head post-byline">
        <span class="p-ava${isText ? ' co' : ''}">${esc(initials(author))}</span>
        <b>${esc(author)}</b>${tags}
        <time>${fmtTime(main.created_at)}</time>
      </div>
    </article>
    <div class="sec-title"><span>全部回复 ${count}</span><em>按时间</em></div>
    <div class="replies-wrap">${repliesHtml}</div>
    ${canReply ? `<div class="post-reply-bar" id="post-reply-bar">
      <input id="post-reply-input" type="text" maxlength="2000" autocomplete="off" placeholder="写回复…" aria-label="写回复">
      <button type="button" id="post-reply-send">发送</button>
    </div>` : ''}
  </section>`;

  const input = $('#post-reply-input');
  const sendBtn = $('#post-reply-send');
  let replyTarget = null;
  let busy = false;
  viewEl.onclick = (event) => {
    const targetBtn = event.target.closest('[data-reply-to]');
    if (targetBtn) {
      replyTarget = { id: targetBtn.dataset.replyTo, name: targetBtn.dataset.replyName || '' };
      if (input) {
        input.placeholder = `回复 @${replyTarget.name}：`;
        input.focus();
      }
      return;
    }
    if (event.target.closest('[data-share-post]')) {
      const link = `${location.origin}${location.pathname}#/post/${encodeURIComponent(tree.id)}`;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(link).then(() => toast('链接已复制')).catch(() => toast('复制失败，可直接复制地址栏'));
      } else {
        toast('链接已复制');
      }
    }
  };
  const submit = async () => {
    if (busy) return;
    if (!session.token) {
      toast('登录后才能回复');
      navigate('/me?from=write');
      return;
    }
    const text = input ? input.value.trim() : '';
    if (!text) { toast('写点什么再发'); if (input) input.focus(); return; }
    busy = true;
    if (sendBtn) sendBtn.disabled = true;
    try {
      let links = [];
      try {
        const detected = await api('/verses/detect', { method: 'POST', body: { text } });
        links = (detected.items || []).map((it) => ({
          start: it.start, end: it.end, text: it.text || '',
          verse_id: it.verse_id, poem_id: it.poem_id || '',
          dynasty: it.dynasty || '', author: it.author || '',
          title: it.title || '', content: it.content || '',
        }));
      } catch (_) { links = []; }
      await api(`/trees/${encodeURIComponent(tree.id)}/nodes`, {
        method: 'POST',
        body: {
          parent_id: replyTarget ? replyTarget.id : main.id,
          type: 'note',
          content: text,
          verse_links: links,
          client_token: makeToken(),
        },
      });
      toast('回复成功');
      const fresh = await api(`/trees/${encodeURIComponent(tree.id)}`);
      fresh.__rootVerse = tree.__rootVerse || null;
      drawPost(fresh);
      window.scrollTo(0, document.body.scrollHeight);
    } catch (error) {
      toast(error.message);
      if (sendBtn) sendBtn.disabled = false;
      busy = false;
    }
  };
  if (sendBtn) sendBtn.onclick = submit;
  if (input) input.onkeydown = (event) => { if (event.key === 'Enter') { event.preventDefault(); submit(); } };
}

async function renderPost(treeId, myEpoch) {
  viewEl.innerHTML = `<section class="page">${loading('载入帖子…')}</section>`;
  let tree;
  try {
    tree = await api(`/trees/${encodeURIComponent(treeId)}`);
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
    return;
  }
  if (epoch !== myEpoch) return;
  if (tree.root && tree.root.verse_id) {
    tree.__rootVerse = await api(`/verses/${encodeURIComponent(tree.root.verse_id)}`, { token: '' }).catch(() => null);
  }
  if (epoch !== myEpoch) return;
  drawPost(tree);
}

/* ---------- 主题页 ---------- */

async function renderTheme(themeId, myEpoch) {
  viewEl.innerHTML = `<section class="page">${loading('载入主题…')}</section>`;

  try {
    const theme = await api(`/themes/${encodeURIComponent(themeId)}`);
    if (epoch !== myEpoch) return;

    const trees = theme.trees || [];
    viewEl.innerHTML = `<section class="page">
      <div class="back-row">
        <button class="back" data-back>← 返回</button>
      </div>
      <div class="theme-head">
        <div class="kicker">${esc(theme.date || '')}</div>
        <h2>${esc(theme.name)}</h2>
        <div class="chips">
          ${(theme.imagery_tags || []).map((tag) => `<span class="tag">${esc(tag)}</span>`).join('')}
        </div>
      </div>
      <div class="sec-title"><span>参与主题的树</span></div>
      ${trees.length
        ? trees.map(themeTreeCard).join('')
        : emptyState({ title: '还没有树', text: '这个主题下暂时没有公开回复。', cta: '去起一棵', href: '#/library' })}
    </section>`;
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
  }
}

function themeTreeCard(tree) {
  const root = tree.root || {};
  const shown = completeVerse(root.content || '', root.paragraphs) || root.content || '';
  const preview = nextLinesPreview({ content: shown, paragraphs: root.paragraphs }, 2);
  return `<a class="poem" href="#/tree/${encodeURIComponent(tree.tree_id)}">
    <div class="t poem-look" title="查看全诗" data-verse-q="${esc(root.title || shown)}" data-focus="${esc(shown)}">${disp(root.title || '未题')}</div>
    <div class="a">${disp([root.dynasty, root.author].filter(Boolean).join(' · ') || '佚名')}</div>
    <div class="l hi poem-look" title="查看全诗" data-verse-q="${esc(shown)}" data-focus="${esc(shown)}">${disp(shown)}</div>
    ${preview ? `<div class="prev">${disp(preview)}</div>` : ''}
    <div class="from">
      <span>${fmtNumber(tree.public_nodes)} 条接力 · 最近 ${fmtTime(tree.last_active_at)}</span>
    </div>
  </a>`;
}

/* ---------- 树页（公共 / 树主） ---------- */

async function renderTree(treeId, query, myEpoch) {
  const wantOwner = query.get('view') === 'owner';
  viewEl.innerHTML = `<section class="page">${loading('载入树…')}</section>`;

  let tree;
  let viewMode = 'public';
  try {
    if (wantOwner && session.token) {
      try {
        tree = await api(`/trees/${encodeURIComponent(treeId)}?view=owner`);
        viewMode = 'owner';
      } catch (error) {
        if (error.status !== 403) throw error;
        toast('仅树主可查看树主视图，已切换公共视图');
        tree = await api(`/trees/${encodeURIComponent(treeId)}`);
      }
    } else {
      tree = await api(`/trees/${encodeURIComponent(treeId)}`);
    }
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
    return;
  }

  let rootVerse = null;
  // v0.104.0：公开的纯文字帖统一走帖子详情（树 = 帖），不再显示「我的想法」私密树页
  if (tree.visibility === 'public' && !(tree.root && tree.root.verse_id)) {
    drawPost(tree);
    return;
  }
  if (tree.root && tree.root.verse_id) {
    rootVerse = await api(`/verses/${encodeURIComponent(tree.root.verse_id)}`, { token: '' }).catch(() => null);
  }
  if (epoch !== myEpoch) return;

  tree.__rootVerse = rootVerse;
  activeTree = tree;
  drawTree(tree, viewMode);
  focusNodeFromUrl();
}

function drawTree(tree, viewMode) {
  const root = tree.root || {};
  const stats = tree.stats || {};
  const owner = tree.owner || {};
  const rootVerse = tree.__rootVerse;
  const paragraphs = Array.isArray(root.paragraphs) ? root.paragraphs : [];
  const nodes = Array.isArray(tree.nodes) ? tree.nodes : [];
  const canReply = Boolean(tree.permissions && tree.permissions.can_reply);
  const isFreeTree = !root.verse_id;

  // 一诗一树：默认高亮最近一次接力所锚的诗句，而非建树时那一句
  const recentAnchor = nodes.length
    ? ((nodes[nodes.length - 1].anchor || {}).content || '')
    : '';
  const quote = isFreeTree ? '' : (recentAnchor
    || (rootVerse && rootVerse.content)
    || root.content
    || paragraphs[0]
    || root.title
    || '未题');

  // 标题区只留诗名（不加书名号）：有独立诗名显示诗名，否则以首句作标题；点击可看全诗。
  // 不再重复展示大字引用句——该句已作为全诗首句在下方标红。
  const poemTitle = isFreeTree ? '我的想法' : ((rootVerse && rootVerse.title) || root.title || '');
  const fullQuote = completeVerse(quote, paragraphs) || quote;
  const titleText = isFreeTree ? '我的想法' : (poemTitle && poemTitle !== quote
    ? disp(poemTitle)
    : disp(fullQuote));

  const stanzasForTree = (rootVerse && rootVerse.poem && rootVerse.poem.stanzas)
    || root.stanzas;
  const stanzaHtml = stanzaLines(stanzasForTree, quote);
  const groupedLines = groupIntoLines(paragraphs);
  const poemLines = stanzaHtml
    ? stanzaHtml
    : groupedLines.length
      ? renderRows(groupIntoRows(paragraphs), quote, clauseSpans)
      : `<div class="l">诗库中暂未找到原文。</div>`;

  // 词前小序：与弹层一致，放在署名与正文之间
  const prologue = ((rootVerse && rootVerse.prologue) || '').trim();
  const prologueHtml = prologue
    ? `<div class="poem-sheet-prologue">${disp(prologue)}</div>`
    : '';

  // 顶栏右侧放来源链接「↗ 挂自《…》」；视图切换入口已移除（树主视图仍可通过 ?view=owner 直达）。
  const source = tree.source
    ? `<a class="tree-source" href="#/tree/${esc(tree.source.tree_id)}">↗ 挂自 ${disp(tree.source.title ? `《${tree.source.title}》` : tree.source.content)}</a>`
    : '';

  const branches = buildBranches(nodes, tree);
  const rootCardHtml = isFreeTree
    ? `<section class="root-card root-free">
      <div class="poem-title">我的想法</div>
      <div class="meta">不挂诗 · 仅自己可见</div>
      <div class="root-meta">${fmtNumber(nodes.length)} 条想法</div>
      ${canReply
        ? '<button class="expand" data-act="reply-root">＋ 写一条想法</button>'
        : session.token ? '' : '<a class="expand" href="#/me">登录后即可参与</a>'}
    </section>`
    : `<section class="root-card">
      <div class="poem-title poem-look" title="查看全诗" data-verse-id="${esc(tree.root.verse_id || '')}" data-focus="${esc(quote)}">${titleText}</div>
      <div class="meta">${bylineChips(
        (rootVerse && rootVerse.dynasty) || root.dynasty,
        (rootVerse && rootVerse.author) || root.author
      )}</div>
      ${prologueHtml}
      <div class="root-poem">${poemLines}</div>
      <div class="root-meta">${fmtNumber(stats.public_nodes)} 条接力 · ${fmtNumber(stats.participants)} 人参与</div>
      ${canReply
        ? '<button class="expand" data-act="reply-root">＋ 在这个节点下接着写</button>'
        : session.token
          ? '<div class="root-meta">私密树不接受外部接力</div>'
          : '<a class="expand" href="#/me">登录后即可参与接力</a>'}
    </section>`;

  viewEl.innerHTML = `<section class="page tree-page">
    <div class="tree-head">
      <button class="back" data-back>← 返回</button>
      <div class="tree-actions">${source}</div>
    </div>

    ${rootCardHtml}

    <div id="ec-tree-slot"></div>

    ${nodes.length ? branches : '<div class="empty">这个枝头还空着，来写第一条。</div>'}
  </section>`;

  bindTreeActions(tree, viewMode);
  ecRenderTreePend(tree.id, $('#ec-tree-slot', viewEl));
}

function buildBranches(nodes, tree) {
  const ids = new Set(nodes.map((node) => node.id));
  const children = new Map();
  for (const node of nodes) {
    const parentId = node.parent_id && ids.has(node.parent_id) ? node.parent_id : 'root';
    if (!children.has(parentId)) children.set(parentId, []);
    children.get(parentId).push(node);
  }
  for (const list of children.values()) {
    list.sort((a, b) => String(a.created_at || '').localeCompare(String(b.created_at || '')));
  }

  const seen = new Set();
  const renderLevel = (parentId) => {
    const list = children.get(parentId) || [];
    if (!list.length) return '';
    const html = list.map((node) => {
      if (seen.has(node.id)) return '';
      seen.add(node.id);
      return `<div class="leaf-wrap">${leafCard(node, tree)}${renderLevel(node.id)}</div>`;
    }).join('');
    return html ? `<div class="branch">${html}</div>` : '';
  };

  return renderLevel('root');
}

// 去掉标点与空白，仅保留可比对的汉字（繁简归一后比较位置）。
function foldedChars(value) {
  const out = [];
  for (const ch of String(value == null ? '' : value)) {
    if (/[\s，。！？、；：,.!?;:"'“”‘’（）()《》（）]/.test(ch)) continue;
    out.push(toSimple(ch));
  }
  return out;
}

// 历史数据兜底：主诗句虽未存进 verse_links，但只要正文里出现了这句，就补一个可点链接。
// 例如「自有万语千言不可说」里的「万语千言」，anchor 是《行香子》「万语千言。」。
function anchorLinkInText(content, anchor) {
  if (!anchor || !anchor.verse_id || !anchor.content) return null;
  const text = String(content || '');
  const raw = String(text);
  const folded = foldedChars(raw);
  const needle = foldedChars(anchor.content).join('');
  if (!needle) return null;
  const at = folded.join('').indexOf(needle);
  if (at < 0) return null;
  // folded 去除了标点，需要一个从「归一字符下标」映射回「原文下标」的表。
  const map = [];
  let k = 0;
  for (let i = 0; i < raw.length; i++) {
    if (/[\s，。！？、；：,.!?;:"'“”‘’（）()《》（）]/.test(raw[i])) continue;
    map.push(i);
    k++;
  }
  const start = map[at];
  const end = map[at + needle.length - 1] + 1;
  if (start == null || !isFinite(end)) return null;
  return { start, end, verse_id: anchor.verse_id, content: anchor.content };
}

// 阅读态：按 verse_links 把正文里的诗句片段包成可点的朱砂色 span。
function renderLinkedText(content, links, anchor) {
  const text = String(content || '');
  let ordered = Array.isArray(links) ? [...links] : [];
  // 正文已提到的主诗句若不在 links 里（老数据被过滤过），补一条，保证能点开看全诗。
  if (anchor) {
    const extra = anchorLinkInText(text, anchor);
    if (extra) {
      const covered = ordered.some((l) => extra.start >= (l.start || 0) && extra.end <= (l.end || 0));
      if (!covered) ordered.push(extra);
    }
  }
  if (!ordered.length) return esc(text);
  let html = '';
  let cursor = 0;
  ordered.sort((a, b) => (a.start || 0) - (b.start || 0));
  for (const link of ordered) {
    const s = Math.max(cursor, link.start || 0);
    const e = Math.min(text.length, link.end || 0);
    if (e <= s) continue;
    html += esc(text.slice(cursor, s));
    html += `<span class="vlink poem-look" data-verse-id="${esc(link.verse_id || '')}" data-focus="${esc(link.content || '')}" data-open-comments="1" title="查看全诗与评论">${esc(text.slice(s, e))}</span>`;
    cursor = e;
  }
  html += esc(text.slice(cursor));
  return html;
}

// 人物志划线评论（长文 / 共建作品 / 年谱小说素材）的来源文案与深链：
// 从诗评、作者页点回来时直达原资料页，并自动打开对应划线评论弹层、定位到那条评论。
function profileNoteSourceLabel(item) {
  if (!item || item.source !== 'profile') return '';
  const author = String(item.profile_author || '').trim();
  if (item.source_kind === 'profile') {
    return `人物志 · ${disp(author || '长文')}长文`;
  }
  const title = String(item.source_title || '').trim();
  if (title) return `人物志 · 《${disp(title)}》`;
  return author ? `人物志 · ${disp(author)}资料` : '人物志';
}

function profileNoteHref(item) {
  if (!item || item.source !== 'profile') return '';
  const params = new URLSearchParams();
  if (item.anchor_key) params.set('anchor', item.anchor_key);
  if (item.note_id) params.set('note', item.note_id);
  const qs = params.toString() ? `?${params.toString()}` : '';
  if (item.source_kind === 'work' && item.work_id) {
    return `/work/${encodeURIComponent(item.work_id)}${qs}`;
  }
  if (item.source_kind === 'material') {
    const key = String(item.material_key || String(item.work_id || '').replace(/^mat:/, ''));
    const [kind, slug] = key.split(':');
    if (kind === 'chronicle' && slug) return `/chronicle/${encodeURIComponent(slug)}${qs}`;
    if (kind === 'novel' && slug) return `/novel/${encodeURIComponent(slug)}${qs}`;
  }
  const author = item.profile_author || item.profile_id || '';
  return `/profile/${encodeURIComponent(author)}${qs}`;
}

// 评论分享卡片数据登记：每条渲染出的评论卡带一个分享键，点分享按钮时按 key 取回数据。
// 用 FIFO 上限避免长时间浏览时无界增长。
const commentShareRegistry = new Map();
let commentShareSeq = 0;
function registerCommentShare(data) {
  const key = `cs${++commentShareSeq}`;
  commentShareRegistry.set(key, data);
  if (commentShareRegistry.size > 800) {
    commentShareRegistry.delete(commentShareRegistry.keys().next().value);
  }
  return key;
}

// 全站统一评论项：头像 + 昵称 + 时间 + 正文（诗句可点）+ 线索 chip + 「···」菜单。
// 树页评论、划线评论弹层、共读弹层、以及作者/诗作/首页的评论摘要卡全部走这里。
function commentCard(item, opts = {}) {
  const author = typeof item.author === 'string'
    ? { nickname: item.author }
    : (item.author || {});
  const nickname = author.nickname || '匿名';
  const menu = opts.menu || [];
  const hasMenu = menu.length > 0;
  const tag = opts.tag || 'article';
  const href = opts.href || '';
  const shareKey = opts.share === false ? '' : registerCommentShare({
    content: item.content || '',
    author: nickname,
    created_at: item.created_at || '',
    verse_links: item.verse_links || [],
    clues: item.clues || [],
    anchor: item.anchor || null,
    root: opts.poem || item.root || null,
    poems: item.poems || [],
    source: item.source || '',
    source_kind: item.source_kind || '',
    source_title: item.source_title || '',
    profile_author: item.profile_author || '',
    sourceLabel: opts.sourceLabel || '',
  });
  const attrs = [
    opts.attrs || '',
    href ? `data-card-href="${esc(href)}" role="link" tabindex="0"` : '',
    item.id ? `data-cmt-id="${esc(item.id)}"` : '',
    shareKey ? `data-share-key="${esc(shareKey)}"` : '',
  ]
    .filter(Boolean).join(' ');
  const cls = ['cmt', opts.cls || '', opts.folded ? 'folded' : ''].filter(Boolean).join(' ');
  const shareBtn = shareKey
    ? '<button class="cmt-share" type="button" data-act="share" aria-label="分享为图片" title="分享为图片"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v11"></path><path d="M8.5 6.5 12 3l3.5 3.5"></path><path d="M5 13v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5"></path></svg></button>'
    : '';
  return `<${tag} class="${cls}"${attrs ? ` ${attrs}` : ''}>
    <div class="cmt-avatar">${esc(initials(nickname))}</div>
    <div class="cmt-body">
      <div class="cmt-head">
        <b>${esc(nickname)}</b>
        <time>${opts.timeText || fmtTime(item.created_at)}</time>
        <span class="cmt-head-acts">${shareBtn}${hasMenu ? '<button class="cmt-more" type="button" data-act="more" aria-label="更多操作" title="更多">···</button>' : ''}</span>
      </div>
      ${item.content ? `<div class="cmt-text">${renderLinkedText(item.content, item.verse_links, item.anchor || null)}</div>` : ''}
      ${opts.extra || ''}
      ${clueChips(item.clues)}
      ${hasMenu ? `<div class="cmt-menu">${menu.join('')}</div>` : ''}
    </div>
  </${tag}>`;
}

function commentMenuBtn(act, label, id, danger = false) {
  return `<button type="button"${danger ? ' class="danger"' : ''} data-act="${act}" data-id="${esc(id)}">${label}</button>`;
}

// 统一的「···」菜单开合与动作分发。
// viewEl 跨路由复用，重复调用只替换 onAct，不再叠加上一份监听（否则点一次会弹出多张旧树的弹层）。
function bindCommentMenu(container, onAct) {
  container.__cmtOnAct = onAct;
  if (container.__cmtBound) return;
  container.__cmtBound = true;
  container.addEventListener('click', (event) => {
    const handler = container.__cmtOnAct;
    if (!handler) return;
    const btn = event.target.closest('[data-act]');
    if (!btn) {
      // 内联编辑框的「保存 / 取消」不走「···」菜单，同样交给统一动作分发
      if (event.target.closest('[data-pn-edit-save],[data-pn-edit-cancel]')) {
        handler('', '', null, event);
      }
      return;
    }
    const act = btn.dataset.act;
    if (act === 'more') {
      const card = btn.closest('.cmt');
      const willOpen = !card.classList.contains('menu-open');
      container.querySelectorAll('.cmt.menu-open').forEach((el) => el.classList.remove('menu-open'));
      const scroller = card.closest('.pn-body');
      if (scroller) { scroller.style.paddingBottom = ''; }
      if (willOpen) {
        card.classList.add('menu-open');
        // 弹层内评论少时撑高滚动区，避免菜单底部「删除」被容器裁切
        if (scroller) {
          const menu = $('.cmt-menu', card);
          const over = menu.getBoundingClientRect().bottom - scroller.getBoundingClientRect().bottom;
          if (over > 0) {
            scroller.style.paddingBottom = `${Math.ceil(over + 10)}px`;
            scroller.scrollTop += over + 10;
          }
        }
      }
      return;
    }
    const card = btn.closest('.cmt');
    if (card) card.classList.remove('menu-open');
    if (act === 'share') return;
    const scroller = card && card.closest('.pn-body');
    if (scroller) scroller.style.paddingBottom = '';
    handler(act, btn.dataset.id || '', card, event);
  });
}

// 全站统一写作识别区：线索预览 + 停笔识别诗句（标红预览、按诗合并 chip、
// 取消关联、长按改挂、手动关联）。站外写作弹层与划线评论弹层共用同一套。
function detectBoxHtml() {
  return `<div class="clue-preview" data-clue-preview hidden></div>
    <div class="verse-detect" data-detect hidden>
      <div class="detect-preview" data-detect-preview></div>
      <div class="detect-bar" data-detect-bar></div>
    </div>`;
}

function bindDetectBox({ el, noteEl, links = [], onLinksChange, onDetect, onEmpty }) {
  const detectEl = $('[data-detect]', el);
  const detectPreviewEl = $('[data-detect-preview]', el);
  const detectBarEl = $('[data-detect-bar]', el);
  const cluePreviewEl = $('[data-clue-preview]', el);
  const st = {
    links: Array.isArray(links) ? links.slice() : [],
    seq: 0,
    timer: 0,
    lastText: '',
    dirty: false,
  };
  const emit = () => { if (onLinksChange) onLinksChange(st.links); };

  function renderCluePreview(items) {
    if (!Array.isArray(items) || !items.length) {
      cluePreviewEl.hidden = true;
      cluePreviewEl.innerHTML = '';
      return;
    }
    cluePreviewEl.hidden = false;
    cluePreviewEl.innerHTML = `<span class="clue-preview-label">你写下的线索</span>`
      + items.map((c) => clueChip(c.kind, c.value, { preview: true })).join('');
  }

  function renderDetect() {
    const text = noteEl.value;
    if (!st.links.length) {
      detectEl.hidden = true;
      return;
    }
    detectEl.hidden = false;
    let html = '';
    let cursor = 0;
    for (const link of st.links) {
      const s = Math.max(cursor, link.start || 0);
      const e = Math.min(text.length, link.end || 0);
      if (e <= s) continue;
      html += esc(text.slice(cursor, s));
      html += `<span class="vlink poem-look" data-verse-id="${esc(link.verse_id)}" data-vlink="${esc(link.verse_id)}" data-focus="${esc(link.content || '')}" data-vstart="${s}" data-vend="${e}" data-vtext="${esc(text.slice(s, e))}" title="点击查看全诗 · 长按改挂">${esc(text.slice(s, e))}</span>`;
      cursor = e;
    }
    html += esc(text.slice(cursor));
    detectPreviewEl.innerHTML = html;
    // 按诗去重合并：同一首的多句叠成一个 chip
    const groups = new Map();
    for (const link of st.links) {
      const key = link.poem_id || link.verse_id;
      if (!groups.has(key)) {
        groups.set(key, { key, verse_id: link.verse_id, author: link.author, title: link.title, n: 0 });
      }
      groups.get(key).n += 1;
    }
    const chips = [...groups.values()];
    detectBarEl.innerHTML = `<span class="detect-count">已识别 ${st.links.length} 句 · ${chips.length} 首 · 点诗句看全诗，长按改挂</span>`
      + chips.map((g) => `<span class="detect-chip" data-verse-id="${esc(g.verse_id)}" data-focus="${esc(st.links.find((x) => (x.poem_id || x.verse_id) === g.key)?.content || '')}" data-vlink-remove="${esc(g.key)}">${esc([g.author, `《${g.title}》`].filter(Boolean).join(''))}${g.n > 1 ? `<i class="chip-n">×${g.n}</i>` : ''}<button type="button" aria-label="取消关联">×</button></span>`).join('')
      + `<button type="button" class="detect-add" data-detect-add>+ 手动关联</button>`;
  }

  function onPick(picked, range) {
    if (!picked) return;
    const link = {
      start: range ? range.start : noteEl.value.trim().length,
      end: range ? range.end : noteEl.value.trim().length,
      text: range ? range.text : '',
      verse_id: picked.verse_id,
      poem_id: picked.poem_id || '',
      dynasty: picked.dynasty || '',
      author: picked.author || '',
      title: picked.title || '',
      content: picked.content || '',
    };
    const idx = st.links.findIndex((x) => range && x.start === range.start && x.end === range.end);
    if (idx >= 0) st.links[idx] = link;
    else st.links.push(link);
    renderDetect();
    emit();
  }

  detectPreviewEl.addEventListener('pointerdown', (event) => {
    const span = event.target.closest('[data-vlink]');
    if (!span) return;
    const hold = setTimeout(() => {
      openManualLink({
        verseId: span.dataset.vlink,
        focus: span.dataset.vtext || span.dataset.focus,
        range: {
          start: Number(span.dataset.vstart),
          end: Number(span.dataset.vend),
          text: span.dataset.vtext || '',
        },
        onPick,
      });
      span.dataset.held = '1';
      setTimeout(() => { delete span.dataset.held; }, 600);
    }, 550);
    const clear = () => {
      clearTimeout(hold);
      span.removeEventListener('pointerup', clear);
      span.removeEventListener('pointerleave', clear);
    };
    span.addEventListener('pointerup', clear);
    span.addEventListener('pointerleave', clear);
  });
  detectPreviewEl.addEventListener('click', (event) => {
    const span = event.target.closest('[data-vlink]');
    if (span && span.dataset.held) {
      event.preventDefault();
      event.stopPropagation();
    }
  });
  detectBarEl.addEventListener('click', (event) => {
    const rm = event.target.closest('[data-vlink-remove]');
    if (rm) {
      event.stopPropagation();
      const key = rm.dataset.vlinkRemove;
      st.links = st.links.filter((x) => (x.poem_id || x.verse_id) !== key);
      st.dirty = true;
      renderDetect();
      emit();
      return;
    }
    if (event.target.closest('[data-detect-add]')) {
      event.stopPropagation();
      openManualLink({ onPick });
    }
  });

  const runNow = async () => {
    clearTimeout(st.timer);
    const text = noteEl.value.trim();
    if (!text) {
      st.seq++;
      st.lastText = '';
      st.links = [];
      st.dirty = false;
      renderDetect();
      renderCluePreview([]);
      emit();
      if (onEmpty) onEmpty();
      return;
    }
    const seq = ++st.seq;
    try {
      const [detectData, clueData] = await Promise.all([
        api('/verses/detect', { method: 'POST', body: { text } }),
        api('/clues/extract', { method: 'POST', body: { text } }),
      ]);
      if (seq !== st.seq || !el.isConnected) return;
      st.lastText = text;
      st.links = detectData.items || [];
      st.dirty = false;
      renderDetect();
      renderCluePreview(clueData.items || []);
      emit();
      if (onDetect) onDetect({ text, links: st.links, clues: clueData.items || [], seq });
    } catch {
      // 识别失败不影响写作，静默降级
    }
  };

  noteEl.addEventListener('input', () => {
    clearTimeout(st.timer);
    const text = noteEl.value.trim();
    if (!text) {
      st.seq++;
      st.lastText = '';
      st.links = [];
      st.dirty = false;
      renderDetect();
      renderCluePreview([]);
      emit();
      if (onEmpty) onEmpty();
      return;
    }
    st.timer = setTimeout(runNow, 500);
  });

  renderDetect();
  return {
    links: () => st.links.slice(),
    setLinks: (list) => { st.links = Array.isArray(list) ? list.slice() : []; renderDetect(); emit(); },
    clear: () => { st.links = []; renderDetect(); renderCluePreview([]); emit(); },
    renderCluePreview,
    runNow,
    state: () => ({ lastText: st.lastText, dirty: st.dirty }),
    destroy: () => clearTimeout(st.timer),
  };
}

function leafCard(node, tree) {
  const folded = Boolean(node.folded);
  const anchor = node.anchor || {};
  const perms = node.permissions || {};

  // 接力回复一律不显示挂诗引用框：回复本就在某棵树的诗语境里，
  // 正文里提到的诗句也已朱砂标红可点开看全诗，再挂一个框属重复。
  // 操作收进「···」浮层，主内容区不再常驻按钮；data-act 钩子不变。
  const menu = [];
  if (perms.can_edit) menu.push(commentMenuBtn('edit', '编辑', node.id));
  if (tree.permissions && tree.permissions.can_reply) menu.push(commentMenuBtn('reply', '回复', node.id));
  if (node.status === 'hidden_by_owner') {
    menu.push(commentMenuBtn('unhide', '展开', node.id));
  } else if (perms.can_hide) {
    menu.push(commentMenuBtn('hide', folded ? '取消折叠' : '折叠', node.id));
  }
  if (perms.can_delete) menu.push(commentMenuBtn('delete', '删除', node.id, true));

  const extra = (node.linked_tree ? `<a class="cmt-branch" href="#/tree/${esc(node.linked_tree.tree_id)}?view=owner">
      <span class="cb-label">↗ 已另起一树${node.linked_tree.title ? ` · ${disp(node.linked_tree.title)}` : ''}</span>
    </a>` : '')
    + (node.via_hidden ? '<div class="cmt-hidden">上浮自一条已折叠的回复</div>' : '');

  return commentCard({ ...node, anchor }, {
    poem: tree.root || null,
    attrs: `data-node="${esc(node.id)}"`,
    folded,
    extra,
    menu,
  });
}

// 点某条接力时，把全诗卡的高亮句切到这条接力所选的那一句
function highlightRootPoemLine(line) {
  if (!line) return;
  const rootPoem = viewEl.querySelector('.root-poem');
  if (!rootPoem) return;
  rootPoem.querySelectorAll('.s').forEach((el) => {
    el.classList.toggle('hi', sameLine(el.textContent, line));
  });
  const title = viewEl.querySelector('.root-card .poem-title');
  if (title) title.dataset.focus = line;
}

function bindTreeActions(tree, viewMode) {
  // 「···」菜单开合与其他评论入口共用同一套交互
  bindCommentMenu(viewEl, async (act, nodeId) => {
    const node = nodeId ? (tree.nodes || []).find((item) => item.id === nodeId) : null;

    if (act === 'reply-root') {
      openReplySheet({ tree, parent: null, onDone: refreshCurrent });
      return;
    }
    if (act === 'reply' && node) {
      openReplySheet({ tree, parent: node, onDone: refreshCurrent });
      return;
    }
    if (act === 'edit' && node) {
      openReplySheet({ tree, parent: node, editNode: node, onDone: refreshCurrent });
      return;
    }
    if (act === 'hide' && node) {
      try {
        await api(`/nodes/${encodeURIComponent(node.id)}/hide`, { method: 'POST' });
        toast('已折叠');
        refreshCurrent();
      } catch (error) {
        toast(error.message);
      }
      return;
    }
    if (act === 'unhide' && node) {
      try {
        await api(`/nodes/${encodeURIComponent(node.id)}/unhide`, { method: 'POST' });
        toast('已展开');
        refreshCurrent();
      } catch (error) {
        toast(error.message);
      }
      return;
    }
    if (act === 'delete' && node) {
      const ok = await confirmSheet('删除后不可恢复；子节点会在展示时上浮到上一级。', '删除');
      if (!ok) return;
      try {
        await api(`/nodes/${encodeURIComponent(node.id)}`, { method: 'DELETE' });
        toast('已删除');
        refreshCurrent();
      } catch (error) {
        toast(error.message);
      }
    }
  });

  viewEl.onclick = (event) => {
    if (event.target.closest('[data-act]')) return;
    const card = event.target.closest('.cmt[data-node]');
    if (card) {
      const node = (tree.nodes || []).find((item) => item.id === card.dataset.node);
      if (node && node.anchor && node.anchor.content) highlightRootPoemLine(node.anchor.content);
    }
  };
}

/* ---------- 诗词库 / 溯源 ---------- */

const IMAGERY_PRESETS = ['月', '思乡', '送别', '相思', '酒', '春', '秋', '边塞', '山水', '怀古'];
const SUBSCRIPTION_BOOKS = [
  ['tang300', '唐诗三百首'], ['song300', '宋词三百首'], ['yuan300', '元曲三百首'],
  ['primary', '小学必背'], ['middle', '中学必背'], ['high', '高中必背'],
];
const SUBSCRIPTION_AUTHORS = ['苏轼', '曹操', '李白', '杜甫', '白居易', '王维', '辛弃疾', '李清照', '陆游', '屈原', '李商隐', '杜牧'];
const SUBSCRIPTION_BOOK_NAMES = Object.fromEntries(SUBSCRIPTION_BOOKS);

// 诗库只做「订阅 · 打卡」：订阅标签、订阅精选诗句、打卡挑战诗单同屏呈现，无二级分段。
// 顶栏：加订阅在左、订阅标签居中、换一批在右；精选流不再带标题行。
function feedLayout() {
  viewEl.innerHTML = `<section class="page">
    <div id="lib-sub-bar" class="sub-bar">
      <button class="chip-btn add" data-open-subs>＋ 订阅</button>
      <div class="sub-chips" id="sub-chips"></div>
      <button type="button" class="chip-btn refresh" data-feed-refresh>↻ 换一批</button>
    </div>
    <div id="feed-body">${loading('为你挑几句好诗…')}</div>
    <div id="challenge-body" class="merge-block"></div>
  </section>`;
}

// 人物志独立列表页：无提示语，从上往下按人物一行排开，按钮直达资料。
function peopleLayout() {
  viewEl.innerHTML = `<section class="page">
    <div id="people-body">${loading('整理人物志…')}</div>
  </section>`;
}

// 「我遇到的诗」：从首页数字入口进入，展示我写下的感想牵涉过的诗词。
function mineLayout() {
  viewEl.innerHTML = `<section class="page">
    <div class="page-head">
      <h2>我遇到的诗</h2>
      <p class="page-sub">写下感想时，与你相遇的诗词</p>
    </div>
    <div id="mine-body">${loading('整理你遇到的诗…')}</div>
  </section>`;
}

function searchLayout() {
  viewEl.innerHTML = `<section class="page">
    <div class="sec-title"><span>检索结果</span><em id="lib-count">检索中…</em></div>
    <div id="lib-body"></div>
  </section>`;
}

// ── 朝代 / 作者索引页 ──

// 索引页里的一首诗：统一公共树卡版式，完整句 + 虚线 + 诗名·作者 + 后续句预览。
// withAuthor 保留参数兼容调用方；统一卡一律在署名行带上作者，不再区分索引维度。
function idxPoemCard(item, withAuthor = false) {
  return poemCard(item, {
    preview: nextLinesPreview(item, 2),
  });
}

function indexHead(title, sub) {
  return `<div class="tree-head">
    <button class="back" data-back>← 返回</button>
    <div class="idx-head-txt"><h2>${disp(title)}</h2><div class="idx-sub">${disp(sub)}</div></div>
    <span class="idx-head-pad"></span>
  </div>`;
}

// 作者诗词下的单条公开评论：直接显示评论文字，注明评论者与所属诗篇；
// 点卡片进对应树并定位到这条评论，点正文里标红的诗句仍可看全诗。
function authorCommentCard(item) {
  const root = item.root || {};
  const isProfile = item.source === 'profile';
  // 评论按内容归属作者：优先展示它在当前作者名下谈到的诗篇（可多首），
  // 没有则回落到挂靠树根诗，避免曹操页下的评论还标着《题西林壁》。
  const titles = Array.isArray(item.poems) && item.poems.length
    ? item.poems : (root.title ? [root.title] : []);
  const href = isProfile
    ? profileNoteHref(item)
    : `/tree/${encodeURIComponent(item.tree_id)}?focus=${encodeURIComponent(item.node_id)}`;
  const source = isProfile
    ? [profileNoteSourceLabel(item), ...titles.map((t) => `《${disp(t)}》`)].filter(Boolean).join(' · ')
    : (titles.length ? titles.map((t) => `《${disp(t)}》`).join('') : '');
  return commentCard(item, {
    cls: 'acmt',
    href,
    extra: source ? `<div class="cmt-src">${source}</div>` : '',
  });
}

async function renderAuthorIndex(author, myEpoch) {
  viewEl.innerHTML = `<section class="page">${loading('载入作者诗词…')}</section>`;
  let data;
  let briefs = [];
  let commentData = { total: 0, items: [] };
  let works = { total: 0, items: [] };
  try {
    const [authorData, profileData, cmtData, workData] = await Promise.all([
      api(`/authors/${encodeURIComponent(author)}?offset=0&limit=30`),
      api('/profiles').catch(() => ({ items: [] })),
      api(`/authors/${encodeURIComponent(author)}/comments?offset=0&limit=3`)
        .catch(() => ({ total: 0, items: [] })),
      api(`/works?profile_author=${encodeURIComponent(author)}&limit=20`)
        .catch(() => ({ total: 0, items: [] })),
    ]);
    data = authorData;
    briefs = Array.isArray(profileData.items) ? profileData.items : [];
    if (cmtData && typeof cmtData === 'object') commentData = cmtData;
    if (workData && typeof workData === 'object') works = workData;
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
    return;
  }
  if (epoch !== myEpoch) return;

  const items = Array.isArray(data.items) ? data.items : [];
  const total = data.total || 0;
  let offset = items.length;
  const dyn = (items.find((x) => x.dynasty) || {}).dynasty || '';
  const sub = `${dyn ? dyn + ' · ' : ''}共 ${total} 首 · 名篇优先`;
  const otherLinks = personMaterialLinks(author, briefs, '诗作');
  const cmts = Array.isArray(commentData.items) ? commentData.items : [];
  const cmtTotal = Number(commentData.total || cmts.length);
  let cmtOffset = cmts.length;

  viewEl.innerHTML = `<section class="page">
    ${indexHead(author, sub)}
    <div class="pf-entry author-profile-entry">
      <a class="pf-entry-kicker" href="#/people">人物志 · ${disp(author)} ›</a>
      <span class="author-links">${otherLinks.map((it) =>
        `<a href="${esc(it.href)}">${disp(it.label)} ›</a>`).join('')}</span>
    </div>
    ${personWorkLinks(author, works)}
    <div class="author-cmts">
      <div class="sec-title"><span>关于${disp(author)}诗词的评论</span><em id="author-cmt-count">${cmtTotal ? `${cmtTotal} 条` : ''}</em></div>
      <div id="author-cmt-list">${cmtTotal
        ? cmts.map((it) => authorCommentCard(it)).join('')
        : `<div class="acmt-empty">还没有人评过${disp(author)}的诗<button type="button" class="acmt-go" data-compose>写第一条 ›</button></div>`}</div>
      <div id="author-cmt-more"></div>
    </div>
    <div class="sec-title"><span>诗词</span><em>${total} 首</em></div>
    <div id="author-list">${items.length ? items.map((it) => idxPoemCard(it)).join('') : '<div class="empty">没有找到这位作者的诗词</div>'}</div>
    <div id="author-more">${items.length < total ? '<button class="btn ghost" data-author-more>加载更多</button>' : ''}</div>
  </section>`;
  const listEl = $('#author-list');
  const moreEl = $('#author-more');
  const moreBtn = $('[data-author-more]', viewEl);
  if (moreBtn) {
    moreBtn.onclick = async () => {
      moreBtn.disabled = true;
      moreBtn.textContent = '载入中…';
      try {
        const next = await api(`/authors/${encodeURIComponent(author)}?offset=${offset}&limit=30`);
        if (epoch !== myEpoch || !listEl.isConnected) return;
        const more = Array.isArray(next.items) ? next.items : [];
        listEl.insertAdjacentHTML('beforeend', more.map((it) => idxPoemCard(it)).join(''));
        offset += more.length;
        moreEl.innerHTML = offset < (next.total || total)
          ? '<button class="btn ghost" data-author-more>加载更多</button>' : '';
        const again = $('[data-author-more]', viewEl);
        if (again) again.onclick = moreBtn.onclick;
      } catch (error) {
        toast(error.message || '载入失败');
        moreBtn.disabled = false;
        moreBtn.textContent = '加载更多';
      }
    };
  }

  // 评论先展示前 3 条，更多评论可一次展开全部（直接显示文字，不逐条点开）。
  const cmtList = $('#author-cmt-list');
  const cmtMore = $('#author-cmt-more');
  function renderCmtMore() {
    if (!cmtMore) return;
    cmtMore.innerHTML = cmtOffset < cmtTotal
      ? `<button class="btn ghost" type="button" data-author-cmt-more>展开全部 ${cmtTotal} 条评论</button>` : '';
    const btn = $('[data-author-cmt-more]', viewEl);
    if (!btn) return;
    btn.onclick = async () => {
      btn.disabled = true;
      btn.textContent = '载入中…';
      try {
        while (cmtOffset < cmtTotal) {
          const page = await api(`/authors/${encodeURIComponent(author)}/comments?offset=${cmtOffset}&limit=50`);
          if (epoch !== myEpoch || !cmtList.isConnected) return;
          const more = Array.isArray(page.items) ? page.items : [];
          if (!more.length) break;
          cmtList.insertAdjacentHTML('beforeend', more.map((it) => authorCommentCard(it)).join(''));
          cmtOffset += more.length;
        }
      } catch (error) {
        toast(error.message || '评论载入失败');
      }
      if (epoch === myEpoch && cmtList.isConnected) renderCmtMore();
    };
  }
  renderCmtMore();
}

async function renderDynastyIndex(dynasty, myEpoch) {
  viewEl.innerHTML = `<section class="page">${loading('载入朝代诗词…')}</section>`;
  let data;
  try {
    data = await api(`/dynasties/${encodeURIComponent(dynasty)}`);
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
    return;
  }
  if (epoch !== myEpoch) return;

  const poets = Array.isArray(data.poets) ? data.poets : [];
  const featured = Array.isArray(data.featured) ? data.featured : [];
  const total = data.total || 0;
  const poetCount = data.poet_count || poets.length;
  const sub = `共 ${total} 首 · ${poetCount} 位诗人`;

  viewEl.innerHTML = `<section class="page">
    ${indexHead(dynasty, sub)}
    <div class="sec-title"><span>代表诗人</span><em>按作品数</em></div>
    <div class="idx-poets">${poets.length
      ? poets.map((p) => `<a class="idx-poet" data-idx-kind="author" data-idx-val="${esc(p.author)}"><span>${disp(p.author)}</span><em>${p.count} 首</em></a>`).join('')
      : '<div class="empty">暂无诗人数据</div>'}</div>
    <div class="sec-title"><span>名篇精选</span><em>名篇优先</em></div>
    <div id="dynasty-featured">${featured.length ? featured.map((it) => idxPoemCard(it)).join('') : '<div class="empty">暂无精选</div>'}</div>
  </section>`;
}

// 意象索引页：由接力正文里写下的线索进入。骨架复用朝代页，卡片复用 idxPoemCard，
// 整套版式语言统一，不新造界面——只是把索引维度从朝代换成意象。
async function renderImageryIndex(value, myEpoch) {
  viewEl.innerHTML = `<section class="page">${loading('顺着意象寻找…')}</section>`;
  let data;
  try {
    data = await api(`/clues/imagery/${encodeURIComponent(value)}?limit=30`);
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
    return;
  }
  if (epoch !== myEpoch) return;

  const items = Array.isArray(data.items) ? data.items : [];
  const total = data.total || items.length;
  const sub = `顺着你写下的意象 · 精选 ${total} 首`;
  viewEl.innerHTML = `<section class="page">
    ${indexHead(value, sub)}
    <div class="sec-title"><span>相关名篇</span><em>经典优先</em></div>
    <div id="imagery-list">${items.length ? items.map((it) => idxPoemCard(it, true)).join('') : '<div class="empty">暂时没有联想到合适的诗</div>'}</div>
  </section>`;
}

async function renderLibrary(q, myEpoch, scope) {
  // scope=mine：从首页数字「诗词」进入，直接展示「我遇到的诗」。
  // 否则诗库首屏 = 「订阅 · 打卡」栏目（订阅精选 + 打卡挑战同屏），顶栏一搜即切回检索。
  // 初态先记为 feed/mine，由 doSearch(q) 统一切到 search 并铺 searchLayout；
  // 若这里直接置 'search'，doSearch 会跳过布局，导致从首页/直链带 q 进入时整页不刷新。
  let mode = !String(q || '').trim() && scope === 'mine' ? 'mine' : 'feed';
  let cardItems = [];
  let feedOffset = 0;
  let searchCtx = null;

  function setCards(items) {
    cardItems = items || [];
    libraryResults = cardItems;
  }

  async function loadSubs() {
    feedOffset = 0;
    const box = $('#sub-chips');
    if (!box) return;
    if (!session.token) {
      box.innerHTML = `<span class="sub-empty">登录后可订阅诗人与诗单</span>`;
      return;
    }
    try {
      const data = await api('/subscriptions');
      if (epoch !== myEpoch || !box.isConnected) return;
      const items = data.items || [];
      // poet:<名> 与 collection:author:<名> 在后端等价，只显示 poet 的那枚 chip，避免重复
      const poets = new Set(items.filter((s) => s.kind === 'poet').map((s) => s.value));
      const shown = items.filter((s) =>
        !(s.kind === 'collection' && s.value.startsWith('author:') && poets.has(s.value.slice(7))));
      box.innerHTML = shown.length
        ? shown.map((s) => {
            const label = s.kind === 'collection' && s.value.startsWith('author:')
              ? s.value.slice(7) + '诗词'
              : s.kind === 'collection'
                ? (SUBSCRIPTION_BOOK_NAMES[s.value] || s.value)
                : s.value;
            return `<span class="sub-chip" data-sub-chip="${esc(s.kind)}|${esc(s.value)}">${esc(label)}<button data-sub-remove="${esc(s.kind)}|${esc(s.value)}" aria-label="取消订阅">×</button></span>`;
          }).join('')
        : `<span class="sub-empty">还没有订阅，点左侧「＋ 订阅」挑喜欢的诗词</span>`;
    } catch {
      if (box.isConnected) box.innerHTML = `<span class="sub-empty">订阅读取失败</span>`;
    }
  }

  async function loadFeed(refresh = false) {
    const body = $('#feed-body');
    if (!body) return;
    if (refresh) feedOffset += 8;
    try {
      let data = await api(`/discover?limit=8&offset=${feedOffset}`);
      if (epoch !== myEpoch || !body.isConnected) return;
      // 换到末尾时回到第一批，订阅的诗人始终有诗可读
      if (refresh && !(data.items || []).length && feedOffset > 0) {
        feedOffset = 0;
        data = await api('/discover?limit=8&offset=0');
        if (epoch !== myEpoch || !body.isConnected) return;
        toast('已换回第一批');
      }
      const items = (data.items || []).slice(0, 8);
      setCards(items);
      body.innerHTML = items.length
        ? items.map((item, i) => verseCard(item, i)).join('')
        : emptyState({ title: '还没有精选诗句', text: '点上方「＋ 订阅」挑喜欢的诗词' });
    } catch (error) {
      if (epoch !== myEpoch) return;
      if (body.isConnected) body.innerHTML = errorView(error.message);
    }
  }

  // 打卡挑战：已订阅的诗单显示进度，未订阅的作为可选挑战；点卡片看诗单详情。
  async function loadChallenges() {
    const body = $('#challenge-body');
    if (!body) return;
    const head = `<div class="sec-title"><span>打卡挑战</span><em>写评论即自动点亮</em></div>`;
    if (!session.token) {
      body.innerHTML = head + loginCard('登录后开启打卡挑战', '订阅想读的诗单，写评论时牵涉到哪首，就自动点亮哪首。');
      bindLoginForm(() => route());
      return;
    }
    body.innerHTML = head + loading('整理你的打卡进度…');
    try {
      const data = await api('/collections');
      if (epoch !== myEpoch || !body.isConnected) return;
      const subscribed = data.subscribed || [];
      const catalog = data.catalog || [];
      const card = (c) => `<article class="chal" data-open-collection="${esc(c.id)}">
        <div class="chal-head"><b>${disp(c.name)}</b>${c.subscribed ? '<span class="chal-tag">已订阅</span>' : '<span class="chal-add">＋ 订阅</span>'}</div>
        <div class="chal-desc">${disp(c.desc)}</div>
        <div class="chal-bar"><i style="width:${c.total ? Math.round(c.done / c.total * 100) : 0}%"></i></div>
        <div class="chal-foot"><span>已遇 ${c.done} / ${c.total} 首</span>${c.subscribed ? `<span>${c.remaining ? `还差 ${c.remaining} 首` : '已全部点亮 ✓'}</span>` : ''}</div>
      </article>`;
      const big = (arr) => arr.map(card).join('');
      body.innerHTML = `
        ${subscribed.length ? `<div class="sec-title"><span>我的挑战</span><em>${subscribed.length} 个</em></div>${big(subscribed)}` : ''}
        <div class="sec-title"><span>选一个开始</span></div>
        ${catalog.length ? big(catalog) : '<div class="empty">诗单载入中，稍后再看</div>'}`;
    } catch (error) {
      if (epoch !== myEpoch) return;
      if (body.isConnected) body.innerHTML = head + errorView(error.message);
    }
  }

  async function loadMine() {
    const body = $('#mine-body');
    if (!body) return;
    if (!session.token) {
      body.innerHTML = emptyState({ title: '登录后查看', text: '写下感想，遇见的诗会留在这里。' });
      return;
    }
    try {
      const data = await api('/me/overview?poems_limit=500');
      if (epoch !== myEpoch || !body.isConnected) return;
      const items = data.poems || [];
      const total = Number((data.stats && data.stats.poems) || items.length);
      setCards(items);
      body.innerHTML = items.length
        ? `<div class="sec-title"><span>共 ${total} 首</span><em>点卡片，看全诗 · 写评论</em></div>`
          + items.map((item, i) => poemEncounterCard(item, i)).join('')
        : emptyState({ title: '还没有遇到诗', text: '写一句感想，诗句会自己浮现。' });
    } catch (error) {
      if (epoch !== myEpoch) return;
      if (body.isConnected) body.innerHTML = errorView(error.message);
    }
  }

  async function doSearch(keyword, append = false) {
    const query = String(keyword || '').trim();
    if (!query) {
      searchCtx = null;
      // 从「我遇到的诗」清空搜索框应回到 mine，不跳到订阅精选。
      if (mode === 'mine') {
        mineLayout();
        await loadMine();
        return;
      }
      mode = 'feed';
      feedLayout();
      const refreshBtn = $('#lib-sub-bar [data-feed-refresh]');
      if (refreshBtn) refreshBtn.addEventListener('click', () => loadFeed(true));
      await Promise.all([loadSubs(), loadFeed(), loadChallenges()]);
      return;
    }
    if (mode !== 'search') {
      mode = 'search';
      searchLayout();
    }
    const body = $('#lib-body');
    const count = $('#lib-count');
    if (!body || !count) return;
    // 长句/带标点的输入更像「一段想法」而非「一句诗」：
    // 关掉昂贵的异文模糊扫描（fuzzy=false）并降低命中上限，避免长句检索卡住。
    const isThought = query.length > 12 || /[，。！？、；]/.test(query);
    const pageSize = isThought ? 6 : 20;
    const isNew = !append || !searchCtx || searchCtx.query !== query;
    if (isNew) {
      searchCtx = {
        query, isThought, seen: new Set(), uniq: [], offset: 0, done: isThought,
        worksHtml: '', worksTotal: 0,
      };
      count.textContent = '检索中…';
      body.innerHTML = loading('检索诗词库…');
    }
    const ctx = searchCtx;
    if (!isNew && ctx.done) return;
    const moreBtn = body.querySelector('[data-search-more]');
    if (moreBtn) moreBtn.disabled = true;
    try {
      const data = await api('/verses/search', {
        method: 'POST',
        body: {
          q: query,
          limit: pageSize,
          offset: isNew ? 0 : ctx.offset,
          include: 'poem',
          fuzzy: !ctx.isThought,
        },
      });
      if (epoch !== myEpoch || !body.isConnected || searchCtx !== ctx) return;
      // 直接搜作者名（如「苏轼」）：呈现与人物志「诗作」入口完全一致的作者页
      // （全部诗作、名篇优先、关于其诗词的评论），两个入口看到的是同一套内容。
      if (isNew && data.author) {
        mode = 'author';
        searchCtx = null;
        await renderAuthorIndex(data.author, myEpoch);
        return;
      }
      if (isNew) {
        const worksData = data.works || { total: 0, items: [] };
        const workItems = Array.isArray(worksData.items) ? worksData.items : [];
        ctx.worksTotal = Number(worksData.total || workItems.length);
        ctx.worksHtml = workSearchSection(worksData);
      }
      const raw = data.items || [];
      const added = [];
      for (const item of raw) {
        const key = item.poem_id || item.verse_id || item.content;
        if (ctx.seen.has(key)) continue;
        ctx.seen.add(key);
        added.push(item);
      }
      ctx.offset += raw.length;
      ctx.uniq.push(...added);
      if (isNew && !ctx.uniq.length && !ctx.worksHtml) {
        count.textContent = '命中 0 首';
        setCards([]);
        body.innerHTML = emptyState({ title: '没找到这首诗', text: '换个关键词再试试。' });
        return;
      }
      // 当前页未填满 / 长句 / 到上限 200 条，视为没有更多
      ctx.done = ctx.isThought || raw.length < pageSize || ctx.offset >= 200;
      const workSuffix = ctx.worksTotal ? ` · ${ctx.worksTotal} 篇共建作品` : '';
      count.textContent = ctx.done && ctx.offset < 200
        ? `命中 ${ctx.uniq.length} 首${workSuffix}`
        : `已显示 ${ctx.uniq.length} 首${workSuffix}`;
      setCards(ctx.uniq);
      const poemHtml = ctx.uniq.length
        ? ctx.uniq.map((item, i) => libraryCard(item, i)).join('')
          + (ctx.done
            ? `<div class="lib-more-end">已显示${ctx.offset >= 200 ? '' : '全部'} ${ctx.uniq.length} 首</div>`
            : `<button type="button" class="lib-more" data-search-more>加载更多</button>`)
        : `<div class="lib-more-end">没有找到相关诗句，看看下面的共建作品</div>`;
      // 诗句结果在前、相关共建作品在后：共建作品是补充引用，不应压过查诗主结果。
      body.innerHTML = poemHtml + ctx.worksHtml;
    } catch (error) {
      if (epoch !== myEpoch || searchCtx !== ctx) return;
      if (isNew) {
        count.textContent = '检索失败';
        if (body.isConnected) body.innerHTML = errorView(error.message);
      } else {
        toast(error.message);
      }
    }
  }

  librarySearch = doSearch;
  viewEl.onclick = (event) => {
    if (event.target.closest('[data-search-more]')) {
      if (searchCtx) doSearch(searchCtx.query, true);
      return;
    }
    if (event.target.closest('[data-open-subs]')) {
      openSubscriptionSheet(() => {
        loadSubs();
        if (mode === 'feed') {
          loadFeed();
          loadChallenges();
        }
      });
      return;
    }
    const rm = event.target.closest('[data-sub-remove]');
    if (rm) {
      event.stopPropagation();
      const [kind, value] = rm.dataset.subRemove.split('|');
      api('/subscriptions', { method: 'DELETE', body: { kind, value } })
        .then(() => {
          loadSubs();
          if (mode === 'feed') {
            loadFeed();
            loadChallenges();
          }
        })
        .catch((e) => toast(e.message));
      return;
    }
    // 挑战卡 → 打开诗单详情（全部诗词 + 点亮状态）
    const colCard = event.target.closest('[data-open-collection]');
    if (colCard) {
      openCollectionSheet(colCard.dataset.openCollection, () => {
        loadSubs();
        loadFeed();
        loadChallenges();
      });
      return;
    }
  };

  if (mode === 'mine') {
    mineLayout();
    await loadMine();
  } else {
    await doSearch(q);
  }
}

// ── 诗词共建：用户上传的文章 / 小说 / 评论 ──
const WORK_KINDS = { article: '文章', novel: '小说', comment: '评论', essay: '随笔', other: '其他' };

function workKindLabel(kind) {
  return WORK_KINDS[kind] || '作品';
}

// 人物长文 / 年谱 / 诗作 / 作者页共用的「共建作品」入口：按人物列出已上传文章标题，
// 样式与系统自带的资料互跳一致；作品阅读页再链回该人物的长文、年谱与诗作，互相引用。
function personWorkLinks(author, works) {
  const items = (works && Array.isArray(works.items)) ? works.items : [];
  if (!items.length) return '';
  const total = Number((works && works.total) || items.length);
  return `<div class="person-works" aria-label="关于${esc(author)}的共建作品">
    <span class="person-works-k">诗词共建 · 关于${disp(author)}的${total}篇作品</span>
    <div class="person-works-list">${items.map((w) =>
      `<a class="person-work-link" href="#/work/${encodeURIComponent(w.id)}"><span class="co-tag">共建</span><em>${esc(workKindLabel(w.kind))}</em><span class="co-title">${disp(w.title || '')}</span><span class="co-meta">${disp((w.creator && w.creator.nickname) || '匿名')} · ${Number(w.note_count || 0)} 条评论</span></a>`).join('')}</div>
  </div>`;
}

// 搜索结果中的共建作品区：按标题 / 人物 / 正文命中，和诗句结果同屏互相引用。
function workSearchSection(works) {
  const items = (works && Array.isArray(works.items)) ? works.items : [];
  if (!items.length) return '';
  const total = Number((works && works.total) || items.length);
  return `<section class="search-works" aria-label="相关共建作品">
    <div class="sec-title"><span>诗词共建</span><em>${total} 篇相关作品</em></div>
    <div class="gm-grid">${items.map((it) => workCard(it)).join('')}</div>
  </section>`;
}

// 共建作品卡：体裁 + 人物 + 标题 + 摘要 + 作者/字数/评论数，整卡可点进阅读页。
function workCard(item) {
  if (!item || !item.id) return '';
  const privacy = item.visibility === 'private'
    ? '<span class="wcard-priv">仅自己可见</span>' : '';
  return `<a class="wcard" href="#/work/${encodeURIComponent(item.id)}">
    <div class="wcard-top">
      <span class="wcard-kind">${esc(workKindLabel(item.kind))}</span>
      ${privacy}
      <span class="wcard-for">${disp(item.profile_author || '')}</span>
    </div>
    <div class="wcard-title">${disp(item.title || '')}</div>
    <div class="wcard-excerpt">${disp(item.excerpt || item.summary || '')}</div>
    <div class="wcard-meta">
      <span>${disp((item.creator && item.creator.nickname) || '匿名')}</span>
      <span>${item.char_count || 0} 字 · ${item.note_count || 0} 条评论</span>
    </div>
  </a>`;
}

function arrayBufferToBase64(buf) {
  const bytes = new Uint8Array(buf);
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

// 上传 / 编辑作品弹层：写哪个人物（可直接输入或从建议里选）、体裁、标题、简介、展示范围与正文。
// 支持识别 Word(.docx) / Markdown / TXT 文件、网页链接与公众号文章，自动整理格式后填入正文，可继续修改再发布。
function openWorkEditorSheet({ profileAuthor = '', work = null, lockAuthor = false, onDone } = {}) {
  if (!session.token) {
    toast('登录后才能上传作品');
    navigate('/me');
    return;
  }
  if (work && work.profile_id && !profileAuthor) profileAuthor = work.profile_author;
  const authors = [];
  const addAuthor = (name) => {
    const n = String(name || '').trim();
    if (n && !authors.includes(n)) authors.push(n);
  };
  addAuthor(profileAuthor);
  PEOPLE_ROSTER.forEach((p) => addAuthor(p.author));
  if (work) addAuthor(work.profile_author);
  const currentAuthor = work ? work.profile_author : (profileAuthor || '');
  const kindOpts = Object.entries(WORK_KINDS).map(([value, label]) =>
    `<option value="${value}"${(work && work.kind) === value ? ' selected' : ''}>${label}</option>`).join('');
  const authorOptions = authors.map((name) => `<option value="${esc(name)}"></option>`).join('');
  const normalizeBlockStyle = (style) => (WORK_STYLE_NAMES.has(style) ? style : 'p');
  let importedBlocks = work && Array.isArray(work.paragraphs) && work.paragraphs.length
    ? work.paragraphs.map((p) => ({ text: String(p.text || ''), style: normalizeBlockStyle(p.style) }))
    : [];
  const contentText = work
    ? (Array.isArray(work.paragraphs) && work.paragraphs.length
      ? work.paragraphs.map((p) => p.text || '').join('\n')
      : (work.content || ''))
    : '';
  // 文案修改时：行数没变按位置沿用原样式（改错字不失排版）；增删行时按原文匹配，新增行用普通段落。
  const deriveStyles = (lines) => {
    const src = importedBlocks;
    if (!Array.isArray(src) || !src.length) return lines.map(() => 'p');
    const used = new Set();
    return lines.map((line, i) => {
      const exact = src.findIndex((b, idx) => !used.has(idx) && b.text === line);
      if (exact >= 0) {
        used.add(exact);
        return normalizeBlockStyle(src[exact].style);
      }
      if (lines.length === src.length && src[i]) return normalizeBlockStyle(src[i].style);
      return 'p';
    });
  };
  const { el, close } = openSheet(`<div class="sheet-head"><b>${work ? '编辑作品' : '上传我的作品'}</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="work-editor">
      <div class="we-grid">
        <label class="we-field"><span>写哪个人物</span>
          <input data-we-author list="we-author-list" maxlength="40" value="${esc(currentAuthor)}" placeholder="如：苏轼" autocomplete="off">
          <datalist id="we-author-list">${authorOptions}</datalist>
        </label>
        <label class="we-field"><span>题材</span>
          <select data-we-kind>${kindOpts}</select>
        </label>
      </div>
      <label class="we-field"><span>标题</span>
        <input data-we-title maxlength="100" value="${esc(work ? work.title : '')}" placeholder="比如：在黄州，苏轼如何把日子过成诗">
      </label>
      <label class="we-field"><span>一句话简介（选填）</span>
        <input data-we-summary maxlength="300" value="${esc(work ? work.summary : '')}" placeholder="留给作品列表的引子，不填自动摘正文开头">
      </label>
      <label class="we-field"><span>正文<em>每段换行</em></span>
        <textarea data-we-content maxlength="50000" placeholder="写下你关于这个人物的文章、小说或评论…">${esc(contentText)}</textarea>
      </label>
      ${detectBoxHtml()}
      <div class="we-import">
        <div class="we-import-h"><b>读入已有内容</b><span>自动整理段落，读入后仍可修改</span></div>
        <div class="we-url-row">
          <label class="we-field"><span>网页链接</span>
            <input data-we-url maxlength="2000" placeholder="粘贴文章或公众号链接 https://…" autocomplete="off">
          </label>
          <button type="button" class="btn ghost we-url-btn" data-we-url-go>读取</button>
        </div>
        <div class="we-or"><span>或选择本地文件</span></div>
        <label class="we-file">
          <input type="file" data-we-file accept=".docx,.doc,.txt,.md,.markdown,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document">
          <span class="we-file-txt" data-we-file-name>Word / Markdown / TXT 文件</span>
        </label>
      </div>
      <label class="we-field"><span>展示范围</span>
        <select data-we-vis>
          <option value="public"${!work || work.visibility === 'public' ? ' selected' : ''}>公开 · 所有读者可见</option>
          <option value="private"${work && work.visibility === 'private' ? ' selected' : ''}>仅自己可见</option>
        </select>
      </label>
      <div class="we-status" data-we-status hidden></div>
      <div class="we-hint">支持 Word(.docx)、Markdown、TXT、网页链接与公众号文章，最多 50,000 字；发布后仍可编辑，公开作品所有人可划线评论、互相回复。</div>
    </div>
    <div class="we-actions"><button class="btn" data-we-save>${work ? '保存修改' : '发布到人物志'}</button></div>`, { className: 'work-sheet' });
  const titleEl = $('[data-we-title]', el);
  const summaryEl = $('[data-we-summary]', el);
  const contentEl = $('[data-we-content]', el);
  bindDetectBox({ el, noteEl: contentEl });
  const kindEl = $('[data-we-kind]', el);
  const visEl = $('[data-we-vis]', el);
  const authorEl = $('[data-we-author]', el);
  const fileEl = $('[data-we-file]', el);
  const urlEl = $('[data-we-url]', el);
  const urlBtn = $('[data-we-url-go]', el);
  const statusEl = $('[data-we-status]', el);
  const fileNameEl = $('[data-we-file-name]', el);
  const saveBtn = $('[data-we-save]', el);
  const resetFileName = () => {
    if (!fileNameEl) return;
    fileNameEl.textContent = 'Word / Markdown / TXT 文件';
    if (fileNameEl.parentElement) fileNameEl.parentElement.classList.remove('on');
  };
  const setStatus = (text) => {
    if (!statusEl) return;
    statusEl.textContent = text || '';
    statusEl.hidden = !text;
  };
  const applyImport = (result, fallbackName = '') => {
    if (!result) return;
    contentEl.value = result.text || '';
    contentEl.dispatchEvent(new Event('input', { bubbles: true }));
    if (Array.isArray(result.blocks) && result.blocks.length) {
      importedBlocks = result.blocks.map((b) => ({ text: String(b.text || ''), style: normalizeBlockStyle(b.style) }));
    } else if (Array.isArray(result.paragraphs) && result.paragraphs.length) {
      importedBlocks = result.paragraphs.map((t) => ({ text: String(t || ''), style: 'p' }));
    } else {
      importedBlocks = [];
    }
    if (!titleEl.value.trim()) {
      const base = String(fallbackName || '').replace(/\.[^.]+$/, '');
      titleEl.value = String(result.title || base || '').slice(0, 100);
    }
    if (result.truncated) {
      toast(result.warning || '内容超过 50,000 字，已保留前 50,000 字');
    } else {
      toast(`已识别为${result.format_label || '文本'}，可继续修改后${work ? '保存' : '发布'}`);
    }
    contentEl.focus();
  };
  if (fileEl) {
    fileEl.onchange = async () => {
      const file = fileEl.files && fileEl.files[0];
      if (!file) return;
      if (/\.doc$/i.test(file.name)) {
        toast('旧版 .doc 请先在 Word 里另存为 .docx 再上传');
        fileEl.value = '';
        return;
      }
      if (file.size > 8 * 1024 * 1024) {
        toast('文件过大，请控制在 8MB 以内');
        fileEl.value = '';
        return;
      }
      setStatus('正在读取文件并整理格式…');
      try {
        const b64 = arrayBufferToBase64(await file.arrayBuffer());
        const result = await api('/works/import', {
          method: 'POST',
          body: { source: 'file', filename: file.name, data: b64 },
        });
        applyImport(result, file.name);
        if (fileNameEl) {
          fileNameEl.textContent = `已读入：${file.name}`;
          if (fileNameEl.parentElement) fileNameEl.parentElement.classList.add('on');
        }
      } catch (error) {
        toast(error.message || '文件读取失败');
        resetFileName();
      } finally {
        fileEl.value = '';
        setStatus('');
      }
    };
  }
  if (urlBtn) {
    urlBtn.onclick = async () => {
      const url = urlEl.value.trim();
      if (!url) { toast('先粘贴网页链接'); urlEl.focus(); return; }
      urlBtn.disabled = true;
      setStatus('正在打开链接并提取正文…');
      try {
        const result = await api('/works/import', {
          method: 'POST',
          body: { source: 'url', url },
        });
        applyImport(result, '');
      } catch (error) {
        toast(error.message || '链接读取失败');
      } finally {
        urlBtn.disabled = false;
        setStatus('');
      }
    };
  }
  saveBtn.onclick = async () => {
    const author = (authorEl.value || '').trim();
    const title = titleEl.value.trim();
    const content = contentEl.value.trim();
    if (!author) { toast('请填写写哪个人物'); authorEl.focus(); return; }
    if (!title) { toast('先写一个标题'); titleEl.focus(); return; }
    if (!content) { toast('正文还没写'); contentEl.focus(); return; }
    saveBtn.disabled = true;
    saveBtn.textContent = work ? '保存中…' : '发布中…';
    try {
      const lines = content.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
      const body = {
        kind: kindEl.value, title, summary: summaryEl.value.trim(),
        content, visibility: visEl.value,
        styles: deriveStyles(lines),
      };
      if (work) body.profile_author = author;
      const saved = work
        ? await api(`/works/${encodeURIComponent(work.id)}`, { method: 'PATCH', body })
        : await api(`/profiles/${encodeURIComponent(author)}/works`, { method: 'POST', body });
      close();
      toast(work ? '已保存修改' : '作品已发布');
      if (work) {
        if (onDone) onDone(saved);
        else refreshCurrent();
      } else if (saved && saved.id) {
        navigate(`/work/${encodeURIComponent(saved.id)}`);
      } else if (onDone) onDone(saved);
    } catch (error) {
      toast(error.message || '发布失败');
      saveBtn.disabled = false;
      saveBtn.textContent = work ? '保存修改' : '发布到人物志';
    }
  };
}

// 人物志群像页：同一处境不同回答 → 按活法看人物 → 深读人物 → 读者笔下的人物。
// 编辑数据（处境 / 活法 / 一句话 / 代表句）与实时存诗数、评论数、资料标都由 /people/guide 给出；
// 共建作品仍走 /works，上传入口收到页头「＋ 写一篇」与文末轻引导，不再占首屏。
// 人物卡：整卡进「搜索这个人」→ 作者详情；点诗句打开全诗弹层并高亮该句。
function guidePersonCard(p) {
  const author = String(p.author || '').trim();
  const life = Array.isArray(p.life) ? p.life : [];
  const mats = Array.isArray(p.materials) ? p.materials : [];
  const bits = [`存诗 ${Number(p.poem_count || 0)}`];
  if (Number(p.comment_count || 0) > 0) bits.push(`${Number(p.comment_count)} 评论`);
  const quote = p.quote || '';
  return `<a class="pg-person-card" href="#/library?q=${encodeURIComponent(author)}" title="看${esc(author)}的详情">
    <span class="pg-pc-top"><b>${disp(author)}</b><em>${disp(p.dynasty || '')}</em>${life[0]
      ? `<i class="pg-pc-life">${disp(life[0])}</i>` : ''}</span>
    <span class="pg-pc-quote poem-look" data-verse-q="${esc(quote)}" data-focus="${esc(quote)}" title="点开看这句诗">${disp(quote)}</span>
    <span class="pg-pc-oneline">${disp(p.oneline || '')}</span>
    <span class="pg-pc-foot">
      <span>${disp(bits.join(' · '))}</span>
      ${mats.length ? `<span class="pg-pc-mats">${mats.map((m) => `<i>${disp(m)}</i>`).join('')}</span>` : ''}
    </span>
  </a>`;
}

// 人物志群像页：同一处境不同回答 → 按活法看人物 → 深读人物 → 读者笔下的人物。
// 编辑数据（处境 / 活法 / 一句话 / 代表句）与实时存诗数、评论数、资料标都由 /people/guide 给出；
// 点人进搜索该人的作者详情，点诗句看全诗，活法标签在页内原地筛选；
// 共建作品仍走 /works，上传入口收到页头「＋ 写一篇」与文末轻引导，不再占首屏。
async function renderPeople(myEpoch) {
  peopleLayout();
  let guide = { scenes: [], chips: [], people: [], deep: null, author_total: 0 };
  let works = { total: 0, items: [] };
  try {
    const [gdata, wdata] = await Promise.all([
      api('/people/guide', { token: '' }),
      api('/works?limit=6').catch(() => ({ total: 0, items: [] })),
    ]);
    if (epoch !== myEpoch) return;
    guide = gdata || guide;
    works = wdata || works;
  } catch (error) {
    if (epoch !== myEpoch) return;
    const body = $('#people-body');
    if (body) body.innerHTML = errorView(error.message);
    return;
  }
  const body = $('#people-body');
  if (!body || !body.isConnected) return;

  const scenes = Array.isArray(guide.scenes) ? guide.scenes : [];
  const chips = Array.isArray(guide.chips) && guide.chips.length ? guide.chips : ['全部'];
  const people = Array.isArray(guide.people) ? guide.people : [];
  const deep = guide.deep || {};
  const deepProfile = deep.profile || null;
  const deepMats = Array.isArray(deep.materials) ? deep.materials : [];
  const workItems = Array.isArray(works.items) ? works.items : [];
  const workTotal = Number(works.total ?? workItems.length);
  const authorTotal = Number(guide.author_total || 0);
  const authorText = authorTotal >= 10000
    ? `近 ${Math.round(authorTotal / 10000)} 万位`
    : (authorTotal ? `${authorTotal} 位` : '万千位');

  const sceneHtml = scenes.map((scene, si) => `
    <article class="pg-scene-card">
      <span class="pg-scene-num">${String(si + 1).padStart(2, '0')}</span>
      <div class="pg-scene-head">
        <h3>${disp(scene.title || '')}</h3>
        <p>${disp(scene.subtitle || '')}</p>
      </div>
      <ul class="pg-scene-list">
        ${(scene.items || []).map((it) => `<li><a href="#/library?q=${encodeURIComponent(it.author)}" title="看${esc(it.author)}的详情">
          <span class="pg-sc-who"><b>${disp(it.author)}</b><em>${disp(it.dynasty || '')}</em></span>
          <span class="pg-sc-quote poem-look" data-verse-q="${esc(it.quote || '')}" data-focus="${esc(it.quote || '')}" title="点开看这句诗">${disp(it.quote || '')}</span>
          <span class="pg-sc-mood">${disp(it.mood || '')}</span>
        </a></li>`).join('')}
      </ul>
    </article>`).join('');

  const deepHref = (m) => {
    if (m.kind === 'chronicle') return `#/chronicle/${esc(m.slug)}`;
    if (m.kind === 'novel') return `#/novel/${esc(m.slug)}`;
    return `#/people/${encodeURIComponent(m.author || '')}`;
  };
  const deepHtml = [
    deepProfile ? `<a class="pg-deep-card" href="#/profile/${encodeURIComponent(deepProfile.author)}">
      <span class="pg-deep-kind">长文</span>
      <h4>${disp(deepProfile.title || '')}</h4>
      <p class="pg-deep-sub">${disp(deepProfile.subtitle || '')}</p>
      <p class="pg-deep-quote">${disp(deepProfile.excerpt || '')}</p>
      <span class="pg-deep-go">读长文 →</span>
    </a>` : '',
    deepMats.length ? `<div class="pg-deep-row">${deepMats.map((m) => `<a class="pg-deep-mini${m.kind === 'novel' ? ' novel' : ''}" href="${deepHref(m)}">
      <span class="pg-deep-kind">${disp(m.label || '')}</span>
      <b>${disp(m.title || '')}</b>
      <em>${disp(m.sub || '')}</em>
      <span class="pg-deep-go">${m.kind === 'chronicle' ? '展卷 →' : '开始读 →'}</span>
    </a>`).join('')}</div>` : '',
  ].join('');

  const workHtml = workItems.slice(0, 6).map((w) => `<a class="pg-work-card" href="#/work/${encodeURIComponent(w.id)}">
    <div class="pg-work-top"><span class="co-tag">共建</span><em class="pg-work-kind">${esc(workKindLabel(w.kind))}</em></div>
    <b class="pg-work-title">${disp(w.title || '')}</b>
    <span class="pg-work-meta">${disp((w.creator && w.creator.nickname) || '匿名')} · ${Number(w.note_count || 0)} 条评论</span>
    <span class="pg-work-go">›</span>
  </a>`).join('');

  body.innerHTML = `
    <header class="pg-hero">
      <p class="pg-slogan">看见一千种活法</p>
      <button type="button" class="pg-write" data-work-upload>＋ 写一篇</button>
    </header>

    <div class="pg-block-head">
      <h3 class="pg-title">同一处境，不同回答</h3>
      <span class="pg-side">左右滑 ›</span>
    </div>
    <div class="pg-scene-rail" id="pg-scene-rail">${sceneHtml}</div>
    <div class="pg-rail-dots" id="pg-rail-dots">${scenes.map((_, i) => `<i${i === 0 ? ' class="on"' : ''} data-pg-dot="${i}"></i>`).join('')}</div>

    <div class="pg-block-head">
      <h3 class="pg-title">按活法看人物</h3>
      <button type="button" class="pg-more-btn" data-pg-shuffle>换一组
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.6-6.4"></path><path d="M21 3v6h-6"></path></svg>
      </button>
    </div>
    <div class="pg-life-chips">
      ${chips.map((c, i) => `<button type="button" class="pg-chip${i === 0 ? ' on' : ''}" data-pg-life="${esc(c)}">${disp(c)}</button>`).join('')}
    </div>
    <div class="pg-people-grid" id="pg-people-grid"></div>
    <button type="button" class="pg-wander" data-pg-wander>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7h4l10 10h4"></path><path d="M17 4l3 3-3 3"></path><path d="M3 17h4"></path><path d="M14.5 7H21"></path></svg>
      遇见一位陌生诗人
    </button>

    <div class="pg-block-head">
      <h3 class="pg-title">深读人物</h3>
      <span class="pg-side">长文 · 年谱 · 小说</span>
    </div>
    ${deepHtml}

    <div class="pg-block-head">
      <h3 class="pg-title">读者笔下的人物</h3>
      <span class="pg-side">${workTotal ? `共 ${workTotal} 篇` : '等你来写'}</span>
    </div>
    ${workHtml}
    <button type="button" class="pg-work-cta" data-work-upload>
      <b>写下你读懂的那个人</b>
      <span>文章、小说、评论都可以，支持划线共评 <i>→</i></span>
    </button>

    <a class="pg-sea-link" href="#/library">
      想看更多人？按朝代或搜索，走进${authorText}诗人 <b>→</b>
    </a>`;

  // 处境横滑：底部圆点跟随滚动，点圆点也能切到对应处境。
  const rail = $('#pg-scene-rail');
  const dots = $$('#pg-rail-dots i');
  if (rail && dots.length) {
    const step = () => {
      const card = rail.querySelector('.pg-scene-card');
      return (card ? card.offsetWidth : rail.clientWidth) + 10;
    };
    const syncDots = () => {
      const idx = Math.max(0, Math.min(dots.length - 1, Math.round(rail.scrollLeft / step())));
      dots.forEach((d, i) => d.classList.toggle('on', i === idx));
    };
    rail.addEventListener('scroll', syncDots, { passive: true });
    dots.forEach((d, i) => {
      d.onclick = () => rail.scrollTo({ left: i * step(), behavior: 'smooth' });
    });
  }

  // 人物卡：默认前 8 位，按活法筛选；换一组优先给没看过的，看完一轮才重开。
  let activeLife = chips[0];
  let shownAuthors = new Set();
  let seenAuthors = new Set();
  const orderMap = new Map(people.map((p, i) => [p.author, i]));
  const filtered = () => people.filter((p) =>
    activeLife === chips[0] || (Array.isArray(p.life) && p.life.includes(activeLife)));
  const drawGrid = (list) => {
    const grid = $('#pg-people-grid');
    if (!grid) return;
    shownAuthors = new Set(list.map((p) => p.author));
    list.forEach((p) => seenAuthors.add(p.author));
    grid.innerHTML = list.length ? list.map(guidePersonCard).join('') : '<p class="pg-people-empty">这一类暂时没有人</p>';
  };
  const resetGrid = () => {
    seenAuthors = new Set();
    drawGrid(filtered().slice(0, 8));
  };
  const shuffleGrid = () => {
    const list = filtered();
    if (list.length <= 8) { toast(list.length ? '这一类的人物都在这里了' : '这一类暂时没有人'); return; }
    const fresh = shuffledCopy(list.filter((p) => !seenAuthors.has(p.author)));
    const others = shuffledCopy(list.filter((p) => shownAuthors.has(p.author)));
    const picked = [...fresh, ...others].slice(0, 8)
      .sort((a, b) => (orderMap.get(a.author) ?? 0) - (orderMap.get(b.author) ?? 0));
    if (!fresh.length) seenAuthors = new Set();
    drawGrid(picked);
  };
  resetGrid();

  viewEl.onclick = async (event) => {
    const chip = event.target.closest('[data-pg-life]');
    if (chip) {
      activeLife = chip.dataset.pgLife || chips[0];
      body.querySelectorAll('.pg-chip').forEach((b) => b.classList.toggle('on', b.dataset.pgLife === activeLife));
      chip.scrollIntoView({ inline: 'center', block: 'nearest', behavior: 'smooth' });
      resetGrid();
      return;
    }
    if (event.target.closest('[data-pg-shuffle]')) { shuffleGrid(); return; }
    if (event.target.closest('[data-pg-wander]')) {
      try {
        const data = await api('/people/random', { token: '' });
        if (epoch !== myEpoch) return;
        if (!data || !data.author) { toast('暂时没有遇到合适的诗人'); return; }
        navigate(`/library?q=${encodeURIComponent(data.author)}`);
      } catch (error) {
        if (epoch === myEpoch) toast(error.message || '暂时没有遇到合适的诗人');
      }
      return;
    }
    if (event.target.closest('[data-work-upload]')) {
      openWorkEditorSheet({ profileAuthor: '', onDone: () => renderPeople(myEpoch) });
    }
  };
}

// 人物主页：按人聚合已有资料（长文 / 年谱 / 全部诗作 / 自定义专题）+ 诗词共建作品。
// 不同人物提供的素材不一样：有长文才有长文卡，有年谱才有年谱卡，全部诗作始终有；
// 后续新增陶渊明、李白、杜甫、辛弃疾等，只需补 /profiles、CHRONICLE_SLUGS 或 PEOPLE_EXTRA_MATERIALS。
async function renderPerson(author, myEpoch) {
  const key = String(author || '').trim();
  peopleLayout();
  let prof = null, total = 0, followed = false, works = { total: 0, items: [] };
  try {
    const [pdata, adata, sdata, wdata] = await Promise.all([
      api('/profiles', { token: '' }).catch(() => ({ items: [] })),
      api(`/authors/${encodeURIComponent(key)}?offset=0&limit=1`).catch(() => ({ total: 0 })),
      session.token ? api('/subscriptions') : Promise.resolve({ items: [] }),
      api(`/works?profile_author=${encodeURIComponent(key)}&limit=50`)
        .catch(() => ({ total: 0, items: [] })),
    ]);
    if (epoch !== myEpoch) return;
    const profs = Array.isArray(pdata.items) ? pdata.items : [];
    prof = profs.find((p) => p.author === key || p.id === key) || null;
    total = adata.total || 0;
    const subs = sdata.items || [];
    followed = subs.some((s) =>
      (s.kind === 'poet' && s.value === key) ||
      (s.kind === 'collection' && s.value === `author:${key}`));
    works = wdata || works;
  } catch (error) {
    if (epoch !== myEpoch) return;
    const body = $('#people-body');
    if (body) body.innerHTML = errorView(error.message);
    return;
  }
  const body = $('#people-body');
  if (!body || !body.isConnected) return;

  const slug = CHRONICLE_SLUGS[key];
  const materials = [];
  if (prof) materials.push({
    kind: '长文', title: prof.title, sub: prof.subtitle,
    cta: '读长文 →', href: `#/profile/${encodeURIComponent(prof.author)}`,
  });
  if (slug) materials.push({
    kind: '年谱', title: '苏轼一生年谱长卷',
    sub: '1036—1101 · 七卷逐年细目 · 原载「若夫水与月」',
    cta: '展卷 →', href: `#/chronicle/${esc(slug)}`,
  });
  const novelSlug = NOVEL_SLUGS[key];
  if (novelSlug && NOVEL_META[novelSlug]) materials.push({
    kind: '小说', title: NOVEL_META[novelSlug].title, sub: NOVEL_META[novelSlug].sub,
    cta: '开始读 →', href: `#/novel/${esc(novelSlug)}`,
  });
  materials.push({
    kind: '全部诗作', title: `${key}的全部诗作`,
    sub: total ? `共 ${total} 首 · 名篇优先` : '按名篇优先排列',
    cta: '看诗作 →', href: `#/author/${encodeURIComponent(key)}`,
  });
  for (const extra of (PEOPLE_EXTRA_MATERIALS[key] || [])) materials.push(extra);

  const workItems = Array.isArray(works.items) ? works.items : [];
  const workTotal = Number(works.total || workItems.length);
  const dynasty = (prof && prof.dynasty) || '';
  body.innerHTML = `
    <div class="pf-back-row"><button class="pf-back" data-back data-back-to="#/people">‹ 返回人物志</button></div>
    <header class="pm-head">
      <div class="pf-kicker">人物志 · ${disp(dynasty || '读人读诗')}${followed ? '<span class="pf-entry-tag">已订阅</span>' : ''}</div>
      <h2 class="pm-title">${disp(key)}</h2>
      <div class="pf-sub">${disp((prof && prof.subtitle) || '长文、年谱与全部诗作')}</div>
    </header>
    <div class="sec-title"><span>资料</span><em>${materials.length} 项</em></div>
    <div class="pm-list">
      ${materials.map((m) => `<a class="pm-card" href="${esc(m.href)}">
        <div class="pm-kicker">${disp(m.kind)}</div>
        <div class="pm-card-title">${disp(m.title)}</div>
        <div class="pm-sub">${disp(m.sub)}</div>
        <div class="pm-go">${disp(m.cta)}</div>
      </a>`).join('')}
      <button class="pm-card pm-col" data-person-collection="${esc('author:' + key)}">
        <div class="pm-kicker">诗单打卡</div>
        <div class="pm-card-title">读${disp(key)}诗单</div>
        <div class="pm-sub">写评论牵涉到哪首，就自动点亮哪首</div>
        <div class="pm-go">进入打卡 →</div>
      </button>
    </div>
    <div class="sec-title"><span>诗词共建</span><em>${workTotal} 篇作品</em></div>
    <section class="gm-person">
      <div class="gm-person-head">
        <div>
          <div class="gm-kicker">关于${disp(key)}</div>
          <p class="gm-desc">上传你写的文章、小说或评论，放进${disp(key)}的人物志；所有读者都能划线评论、彼此回复。</p>
        </div>
        <button type="button" class="btn gm-upload" data-work-upload>＋ 上传作品</button>
      </div>
      ${workItems.length
        ? `<div class="gm-grid">${workItems.map((it) => workCard(it)).join('')}</div>`
        : `<div class="gm-empty">这里还没有作品。<button type="button" class="gm-empty-btn" data-work-upload>上传第一篇 ›</button></div>`}
    </section>`;
  viewEl.onclick = (event) => {
    const col = event.target.closest('[data-person-collection]');
    if (col) { openCollectionSheet(col.dataset.personCollection); return; }
    if (event.target.closest('[data-work-upload]')) {
      openWorkEditorSheet({
        profileAuthor: key,
        lockAuthor: true,
        onDone: () => renderPerson(key, myEpoch),
      });
    }
  };
}

// 纯文本划线渲染：只按锚点偏移切片并转义，保留用户上传的原始字形与偏移一致。
const WORK_STYLE_NAMES = new Set([
  'p', 'hero', 'subtitle', 'tagline', 'label', 'toc', 'chapter-label',
  'chapter-title', 'chapter-meta', 'callout', 'poem-index', 'poem-title',
  'poem-meta', 'verse', 'note', 'section-title', 'end',
]);
const WORK_STYLE_LABELS = {
  p: '正文', hero: '大标题', subtitle: '副标题', tagline: '题记',
  label: '引题', toc: '卷目', 'chapter-label': '卷号', 'chapter-title': '章节标题',
  'chapter-meta': '年代行', callout: '导读框', 'poem-index': '诗序',
  'poem-title': '诗题', 'poem-meta': '诗年代', verse: '诗句', note: '注解',
  'section-title': '小节标题', end: '结语',
};
const WORK_STYLE_COMMON = ['p', 'hero', 'chapter-title', 'verse', 'note', 'callout', 'subtitle', 'end'];

function workStyleOptions(selected) {
  const opt = (s) => `<option value="${s}"${s === selected ? ' selected' : ''}>${WORK_STYLE_LABELS[s] || s}</option>`;
  return `<optgroup label="常用">${WORK_STYLE_COMMON.map(opt).join('')}</optgroup>`
    + `<optgroup label="更多排版">${Array.from(WORK_STYLE_NAMES).filter((s) => !WORK_STYLE_COMMON.includes(s)).map(opt).join('')}</optgroup>`;
}

function workParagraphClass(style) {
  const name = WORK_STYLE_NAMES.has(style) ? style : 'p';
  return name === 'p' ? 'work-p' : `work-p ws-${name}`;
}

// 作品正文：划线批注 + 可点诗句（点诗句弹出全诗，可在诗下写评论）。
// 把跨段锚点按正文块顺序拆成每段一个片段：首段 [start, len]、中间段整段、末段 [0, end]，
// 各片段共享同一个 anchor_key，上标只在起始段出现（sup=false 的片段不缀数字）。
// 同段锚点原样返回；顺序或长度对不上时降级为只按起始段处理，绝不锚错段落。
function expandAnchorSegments(anchors, order, lengthOf) {
  const pos = new Map((order || []).map((k, i) => [k, i]));
  const out = [];
  for (const a of anchors || []) {
    const ek = a.end_block_key || '';
    if (!ek || ek === a.block_key) { out.push(a); continue; }
    const i0 = pos.get(a.block_key);
    const i1 = pos.get(ek);
    if (i0 === undefined || i1 === undefined || i1 <= i0) { out.push(a); continue; }
    const segs = [];
    let ok = true;
    for (let i = i0; i <= i1; i++) {
      const key = order[i];
      const len = lengthOf ? lengthOf(key) : 0;
      const s = i === i0 ? (a.start || 0) : 0;
      const e = i === i1 ? (a.end || 0) : len;
      if (!len || s < 0 || e > len || e <= s) { ok = false; break; }
      segs.push({ ...a, block_key: key, end_block_key: '', start: s, end: e, sup: i === i0 });
    }
    if (ok && segs.length) out.push(...segs);
    else out.push(a);
  }
  return out;
}

// 长文正文的展示纯文本（剥掉 [[v:id|label]] / [[name]] 标记并按当前字形显示），
// 长度口径与后端 display_text 及 renderAnnotatedProse 的字符偏移一致。
function prosePlain(text) {
  const src = String(text || '');
  const re = /\[\[v:([^|\]]+)\|([^\]]+)\]\]|\[\[([^\]]+)\]\]/g;
  let out = '', last = 0, m;
  while ((m = re.exec(src))) {
    out += dispText(src.slice(last, m.index));
    out += dispText(m[1] ? m[2] : m[3]);
    last = re.lastIndex;
  }
  out += dispText(src.slice(last));
  return out;
}

function plainAnnotatedHtml(text, anchors, links = []) {
  const full = String(text || '');
  const valid = (anchors || []).filter((a) => a.start >= 0 && a.end <= full.length && a.end > a.start);
  const validLinks = (links || []).filter((l) =>
    l && l.verse_id && l.start >= 0 && l.end <= full.length && l.end > l.start);
  if (!valid.length && !validLinks.length) return esc(full);
  const bounds = new Set([0, full.length]);
  valid.forEach((a) => { bounds.add(a.start); bounds.add(a.end); });
  validLinks.forEach((l) => { bounds.add(l.start); bounds.add(l.end); });
  const pts = Array.from(bounds).sort((a, b) => a - b);
  const ownerOf = (s, e) => valid.find((a) => a.start <= s && a.end >= e) || null;
  const linkOf = (s, e) => validLinks.find((l) => l.start <= s && l.end >= e) || null;
  let html = '';
  for (let i = 0; i < pts.length - 1; i++) {
    const s = pts[i], e = pts[i + 1];
    const seg = esc(full.slice(s, e));
    const owner = ownerOf(s, e);
    const link = owner ? null : linkOf(s, e);
    if (owner) {
      html += `<span class="pf-annot" data-ann-key="${esc(owner.anchor_key)}" title="点开看评论">${seg}</span>`;
    } else if (link) {
      html += `<span class="vlink work-vlink" data-verse-id="${esc(link.verse_id || '')}" data-focus="${esc(link.content || link.text || '')}" title="点开看全诗 · 可写评论">${seg}</span>`;
    } else {
      html += seg;
    }
    for (const a of valid) {
      if (a.end === e && a.sup !== false) {
        html += `<sup class="pf-annot-n" data-ann-key="${esc(a.anchor_key)}" title="${a.count} 条评论">${a.count}</sup>`;
      }
    }
  }
  return html;
}

// 共建作品正文页就地编辑：所见即所得按段改字，附最基础的段落排版（样式、插段、上下移、删段）。
function enterWorkEdit(work, myEpoch) {
  if (!session.token) { toast('登录后才能编辑作品'); navigate('/me'); return; }
  const workId = work.id;
  const paragraphs = Array.isArray(work.paragraphs) ? work.paragraphs : [];
  const authors = [];
  const addAuthor = (name) => {
    const n = String(name || '').trim();
    if (n && !authors.includes(n)) authors.push(n);
  };
  addAuthor(work.profile_author);
  PEOPLE_ROSTER.forEach((p) => addAuthor(p.author));
  const kindOpts = Object.entries(WORK_KINDS).map(([value, label]) =>
    `<option value="${value}"${work.kind === value ? ' selected' : ''}>${label}</option>`).join('');
  const authorOptions = authors.map((name) => `<option value="${esc(name)}"></option>`).join('');

  const blockHtml = (p) => {
    const style = WORK_STYLE_NAMES.has(p.style) ? p.style : 'p';
    return `<p class="${workParagraphClass(style)} we-block" contenteditable="true" spellcheck="false" data-style="${style}" data-placeholder="点这里写这一段…">${esc(p.text || '')}</p>`;
  };
  viewEl.innerHTML = `<section class="page work-page work-edit-page">
    <div class="we-editbar">
      <div class="we-editbar-t"><b>编辑正文</b><span data-we-count></span></div>
      <div class="we-editbar-btns">
        <button type="button" class="btn ghost we-eb" data-we-info-btn>作品信息</button>
        <button type="button" class="btn ghost we-eb" data-we-cancel>取消</button>
        <button type="button" class="btn we-eb" data-we-save>保存</button>
      </div>
    </div>
    <div class="we-info" data-we-info hidden>
      <div class="we-grid">
        <label class="we-field"><span>写哪个人物</span>
          <input data-we-author list="we-author-list" maxlength="40" value="${esc(work.profile_author || '')}" autocomplete="off">
          <datalist id="we-author-list">${authorOptions}</datalist>
        </label>
        <label class="we-field"><span>题材</span><select data-we-kind>${kindOpts}</select></label>
      </div>
      <label class="we-field"><span>标题</span>
        <input data-we-title maxlength="100" value="${esc(work.title || '')}">
      </label>
      <label class="we-field"><span>一句话简介（选填）</span>
        <input data-we-summary maxlength="300" value="${esc(work.summary || '')}">
      </label>
      <label class="we-field"><span>展示范围</span><select data-we-vis>
        <option value="public"${work.visibility !== 'private' ? ' selected' : ''}>公开 · 所有读者可见</option>
        <option value="private"${work.visibility === 'private' ? ' selected' : ''}>仅自己可见</option>
      </select></label>
    </div>
    <p class="work-edit-tip">直接点段落改字；点一下段落可选排版样式、插入 / 上下移动 / 删除段落。按 Enter 拆段，粘贴自动按纯文本排版。</p>
    <article class="work-sheet work-body-editing" data-we-body>
      ${paragraphs.map(blockHtml).join('')}
      <div class="we-block-tools" data-we-tools hidden>
        <label class="we-bt-style"><span>排版</span>
          <select data-we-style>${workStyleOptions('p')}</select>
        </label>
        <div class="we-bt-acts">
          <button type="button" data-we-act="before">＋上方插入</button>
          <button type="button" data-we-act="after">＋下方插入</button>
          <button type="button" data-we-act="up">↑</button>
          <button type="button" data-we-act="down">↓</button>
          <button type="button" data-we-act="del">删除</button>
        </div>
      </div>
    </article>
    <div class="we-detect-box">
      <textarea class="we-detect-proxy" data-we-detect-proxy aria-hidden="true" tabindex="-1"></textarea>
      ${detectBoxHtml()}
    </div>
  </section>`;
  document.body.classList.add('work-editing');
  const bodyEl = $('[data-we-body]', viewEl);
  const detectProxy = $('[data-we-detect-proxy]', viewEl);
  bindDetectBox({ el: $('.we-detect-box', viewEl), noteEl: detectProxy });
  const syncDetect = () => {
    if (!detectProxy) return;
    const cur = activeBlock || bodyEl.querySelector('.we-block');
    const text = cur ? (cur.innerText || cur.textContent || '')
      .replace(/\u00a0/g, ' ').replace(/\r/g, '').replace(/\n+/g, ' ').trim() : '';
    if (detectProxy.value === text) return;
    detectProxy.value = text;
    detectProxy.dispatchEvent(new Event('input', { bubbles: true }));
  };
  bodyEl.addEventListener('input', syncDetect);
  const toolsEl = $('[data-we-tools]', viewEl);
  const styleEl = $('[data-we-style]', viewEl);
  const countEl = $('[data-we-count]', viewEl);
  const infoEl = $('[data-we-info]', viewEl);
  const saveBtn = $('[data-we-save]', viewEl);
  const titleEl = $('[data-we-title]', viewEl);
  const summaryEl = $('[data-we-summary]', viewEl);
  const authorEl = $('[data-we-author]', viewEl);
  const kindEl = $('[data-we-kind]', viewEl);
  const visEl = $('[data-we-vis]', viewEl);
  let activeBlock = null;

  const blocks = () => Array.from(bodyEl.querySelectorAll('.we-block'));
  const blockText = (el) => (el.innerText || el.textContent || '')
    .replace(/\u00a0/g, ' ').replace(/\r/g, '').replace(/\n+/g, ' ').trim();
  const updateCount = () => {
    const bs = blocks();
    const chars = bs.reduce((sum, b) => sum + blockText(b).length, 0);
    countEl.textContent = `共 ${bs.length} 段 · ${chars} 字`;
    syncDetect();
  };
  const makeBlock = (text = '', style = 'p') => {
    const el = document.createElement('p');
    el.className = `${workParagraphClass(style)} we-block`;
    el.contentEditable = 'true';
    el.spellcheck = false;
    el.dataset.style = style;
    el.dataset.placeholder = '点这里写这一段…';
    el.textContent = text;
    return el;
  };
  const selectBlock = (el) => {
    if (!el || !el.classList || !el.classList.contains('we-block')) return;
    activeBlock = el;
    styleEl.value = el.dataset.style || 'p';
    el.insertAdjacentElement('afterend', toolsEl);
    toolsEl.hidden = false;
    blocks().forEach((b) => b.classList.toggle('active', b === el));
    updateCount();
  };
  const caretOffset = (el) => {
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return (el.textContent || '').length;
    const range = sel.getRangeAt(0);
    if (!el.contains(range.startContainer)) return (el.textContent || '').length;
    const pre = range.cloneRange();
    pre.selectNodeContents(el);
    pre.setEnd(range.startContainer, range.startOffset);
    return pre.toString().length;
  };
  const placeCaretAt = (el, offset) => {
    el.focus();
    const sel = window.getSelection();
    if (!sel) return;
    const range = document.createRange();
    const node = el.firstChild;
    if (node && node.nodeType === Node.TEXT_NODE) {
      range.setStart(node, Math.min(Math.max(0, offset), node.textContent.length));
    } else {
      range.selectNodeContents(el);
      range.collapse(true);
    }
    range.collapse(true);
    sel.removeAllRanges();
    sel.addRange(range);
  };
  const cancelEdit = () => {
    document.body.classList.remove('work-editing');
    renderWork(workId, myEpoch);
  };

  bodyEl.addEventListener('focusin', (event) => {
    const b = event.target.closest('.we-block');
    if (b) selectBlock(b);
  });
  bodyEl.addEventListener('input', updateCount);
  bodyEl.addEventListener('keydown', (event) => {
    const b = event.target.closest('.we-block');
    if (!b) return;
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      const text = blockText(b);
      const at = Math.min(caretOffset(b), text.length);
      const style = b.dataset.style || 'p';
      const rest = text.slice(at);
      b.textContent = text.slice(0, at);
      const nb = makeBlock(rest, style);
      b.insertAdjacentElement('afterend', nb);
      selectBlock(nb);
      placeCaretAt(nb, 0);
    } else if (event.key === 'Backspace' && caretOffset(b) === 0) {
      const prev = b.previousElementSibling;
      if (prev && prev.classList.contains('we-block')) {
        event.preventDefault();
        const prevText = blockText(prev);
        prev.textContent = prevText + blockText(b);
        b.remove();
        selectBlock(prev);
        placeCaretAt(prev, prevText.length);
      }
    }
  });
  bodyEl.addEventListener('paste', (event) => {
    const b = event.target.closest('.we-block');
    if (!b) return;
    event.preventDefault();
    const raw = (event.clipboardData || window.clipboardData).getData('text/plain') || '';
    const lines = raw.replace(/\r\n?/g, '\n').split('\n').map((s) => s.replace(/\u00a0/g, ' ').trim());
    if (!lines.length) return;
    const cur = blockText(b);
    const at = Math.min(caretOffset(b), cur.length);
    const style = b.dataset.style || 'p';
    b.textContent = cur.slice(0, at) + lines[0];
    let last = b;
    lines.slice(1).forEach((line) => {
      const nb = makeBlock(line, 'p');
      last.insertAdjacentElement('afterend', nb);
      last = nb;
    });
    const tail = cur.slice(at);
    if (tail) {
      const tb = makeBlock(tail, style);
      last.insertAdjacentElement('afterend', tb);
      last = tb;
    }
    selectBlock(last);
    placeCaretAt(last, blockText(last).length);
  });
  toolsEl.addEventListener('mousedown', (event) => {
    if (event.target.closest('button')) event.preventDefault();
  });
  styleEl.addEventListener('change', () => {
    if (!activeBlock) return;
    const style = styleEl.value;
    activeBlock.className = `${workParagraphClass(style)} we-block active`;
    activeBlock.dataset.style = style;
    updateCount();
    activeBlock.focus();
  });
  toolsEl.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-we-act]');
    if (!btn || !activeBlock) return;
    const act = btn.dataset.weAct;
    const cur = activeBlock;
    const all = blocks();
    const idx = all.indexOf(cur);
    if (act === 'before' || act === 'after') {
      const nb = makeBlock('', 'p');
      if (act === 'before') cur.insertAdjacentElement('beforebegin', nb);
      else cur.insertAdjacentElement('afterend', nb);
      selectBlock(nb);
      placeCaretAt(nb, 0);
    } else if (act === 'up' && idx > 0) {
      all[idx - 1].insertAdjacentElement('afterend', cur);
      selectBlock(cur);
    } else if (act === 'down' && idx >= 0 && idx < all.length - 1) {
      all[idx + 1].insertAdjacentElement('beforebegin', cur);
      selectBlock(cur);
    } else if (act === 'del') {
      if (all.length <= 1) { toast('至少保留一段正文'); return; }
      const fallback = all[idx > 0 ? idx - 1 : 1] || null;
      cur.remove();
      if (fallback) selectBlock(fallback);
      else updateCount();
    }
  });
  viewEl.addEventListener('keydown', (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      saveBtn.click();
    }
  });
  $('[data-we-info-btn]', viewEl).onclick = () => { infoEl.hidden = !infoEl.hidden; };
  $('[data-we-cancel]', viewEl).onclick = cancelEdit;
  saveBtn.onclick = async () => {
    const items = blocks().map((b) => ({ text: blockText(b), style: b.dataset.style || 'p' }))
      .filter((b) => b.text);
    if (!items.length) { toast('正文不能为空'); return; }
    if (items.length > 2000) { toast('正文段落不能超过 2000 段'); return; }
    if (items.reduce((sum, b) => sum + b.text.length, 0) > 50000) { toast('正文不能超过 50,000 字'); return; }
    const title = titleEl.value.trim();
    const author = authorEl.value.trim();
    if (!title) { toast('标题不能为空'); infoEl.hidden = false; titleEl.focus(); return; }
    if (!author) { toast('请填写写哪个人物'); infoEl.hidden = false; authorEl.focus(); return; }
    saveBtn.disabled = true;
    saveBtn.textContent = '保存中…';
    try {
      await api(`/works/${encodeURIComponent(workId)}`, {
        method: 'PATCH',
        body: {
          kind: kindEl.value, title, summary: summaryEl.value.trim(),
          profile_author: author, visibility: visEl.value,
          content: items.map((b) => b.text).join('\n'),
          styles: items.map((b) => b.style),
        },
      });
      document.body.classList.remove('work-editing');
      toast('已保存修改');
      await renderWork(workId, myEpoch);
    } catch (error) {
      toast(error.message || '保存失败');
      saveBtn.disabled = false;
      saveBtn.textContent = '保存';
    }
  };
  updateCount();
  const first = blocks()[0];
  if (first) selectBlock(first);
  if (first) placeCaretAt(first, 0);
}

// 共建作品阅读页：全文 + 逐段划线评论；作者可编辑 / 删除自己的作品。
async function renderWork(workId, myEpoch) {
  document.body.classList.remove('work-editing');
  viewEl.innerHTML = `<section class="page">${loading('载入共建作品…')}</section>`;
  let work;
  let profs = [];
  try {
    const [wdata, pdata] = await Promise.all([
      api(`/works/${encodeURIComponent(workId)}`),
      api('/profiles', { token: '' }).catch(() => ({ items: [] })),
    ]);
    work = wdata;
    profs = Array.isArray(pdata.items) ? pdata.items : [];
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
    return;
  }
  if (epoch !== myEpoch) return;
  const workAuthor = String(work.profile_author || '').trim();
  const workHasProfile = profs.some((p) => p.author === workAuthor || p.id === workAuthor);
  const workChronicle = CHRONICLE_SLUGS[workAuthor];
  const paragraphs = Array.isArray(work.paragraphs) ? work.paragraphs : [];
  const blockLen = new Map(paragraphs.map((p) => [p.block_key, String(p.text || '').length]));
  const anchorsByBlock = new Map();
  for (const a of expandAnchorSegments(
    work.note_anchors || [], paragraphs.map((p) => p.block_key), (k) => blockLen.get(k) || 0)) {
    if (!anchorsByBlock.has(a.block_key)) anchorsByBlock.set(a.block_key, []);
    anchorsByBlock.get(a.block_key).push(a);
  }
  const isPrivate = work.visibility === 'private';
  const metaBits = [
    `<span class="work-kind">${esc(workKindLabel(work.kind))}</span>`,
    `<span>${disp((work.creator && work.creator.nickname) || '匿名')}</span>`,
    `<span>${disp((work.created_at || '').slice(0, 10))}</span>`,
    `<span>${work.char_count || 0} 字</span>`,
    `<button type="button" class="work-meta-cmt" data-note-all>${work.note_count || 0} 条评论 ›</button>`,
    ...(work.edited ? ['<span>已编辑</span>'] : []),
    ...(isPrivate ? ['<span class="work-priv">仅自己可见</span>'] : []),
  ];
  viewEl.innerHTML = `<section class="page work-page">
    <div class="pf-back-row"><button class="pf-back" data-back data-back-to="#/people">‹ 返回人物志</button></div>
    <header class="work-head">
      ${work.can_edit ? `<div class="work-own">
        <button type="button" class="work-more" data-work-more aria-label="作品操作" title="更多操作">···</button>
        <div class="work-more-menu" data-work-more-menu hidden>
          <button type="button" data-work-edit>编辑正文</button>
          <button type="button" class="danger" data-work-del>删除</button>
        </div>
      </div>` : ''}
      <div class="pf-kicker">人物志 · 诗词共建 · ${disp(work.profile_author)}</div>
      <h2 class="work-title">${disp(work.title || '')}</h2>
      <div class="work-meta">${metaBits.join('<i></i>')}</div>
      ${work.summary ? `<p class="work-summary">${disp(work.summary)}</p>` : ''}
    </header>
    <article class="work-sheet" aria-label="${esc(work.title || '共建作品')}">
      ${paragraphs.length
        ? paragraphs.map((p) => `<p class="${workParagraphClass(p.style)}" data-pf-block="${esc(p.block_key)}">${plainAnnotatedHtml(p.text, anchorsByBlock.get(p.block_key) || [], p.verse_links || [])}</p>`).join('')
        : '<div class="empty">这篇作品还没有正文</div>'}
    </article>
    <div class="work-foot">
      <span class="work-tip">${session.token ? '划选任意一句，就能写下划线评论；点句末数字看大家的评论与回复。' : '登录后可以划选任意一句写下评论，也能回复其他读者。'}</span>
      <div class="work-links">
        ${workHasProfile ? `<a class="btn ghost" href="#/profile/${encodeURIComponent(work.profile_author)}">读${disp(work.profile_author)}长文</a>` : ''}
        ${workChronicle ? `<a class="btn ghost" href="#/chronicle/${esc(workChronicle)}">看${disp(work.profile_author)}年谱</a>` : ''}
        <a class="btn ghost" href="#/author/${encodeURIComponent(work.profile_author)}">看${disp(work.profile_author)}诗作</a>
      </div>
    </div>
  </section>`;
  viewEl.onclick = (event) => {
    const moreMenu = $('[data-work-more-menu]', viewEl);
    if (event.target.closest('[data-work-more]')) {
      if (moreMenu) moreMenu.hidden = !moreMenu.hidden;
      return;
    }
    if (moreMenu && !event.target.closest('[data-work-more-menu]')) moreMenu.hidden = true;
    if (event.target.closest('[data-note-all]')) {
      openAnnotationSheet({
        scope: 'work', targetId: workId, all: true,
        onDone: () => renderWork(workId, myEpoch),
      });
      return;
    }
    const ann = event.target.closest('[data-ann-key]');
    if (ann) {
      openWorkNoteSheet({
        workId,
        anchorKey: ann.dataset.annKey,
        onDone: () => renderWork(workId, myEpoch),
      });
      return;
    }
    if (event.target.closest('[data-work-edit]')) {
      if (moreMenu) moreMenu.hidden = true;
      enterWorkEdit(work, myEpoch);
      return;
    }
    if (event.target.closest('[data-work-del]')) {
      if (moreMenu) moreMenu.hidden = true;
      (async () => {
        const ok = await confirmSheet('作品会移入回收站，划线评论一并保留，可随时恢复；彻底删除后才不可恢复。', '移入回收站');
        if (!ok) return;
        try {
          await api(`/works/${encodeURIComponent(workId)}`, { method: 'DELETE' });
          toast('已移入回收站，可随时恢复');
          navigate('/recycle');
        } catch (error) {
          toast(error.message || '删除失败');
        }
      })();
    }
  };
  bindWorkSelection(workId, myEpoch);
  bindDocReadProgress({
    kind: 'work',
    id: workId,
    title: workAuthor ? `${workAuthor}《${work.title || '共建作品'}》` : (work.title || '共建作品'),
    detailOf: readDetailSnippet,
    resume: resumeRequested(),
  });
  const deep = consumeNoteDeepLink();
  if (deep) {
    focusNoteAnchor(deep.anchorKey, '', { instant: true, hold: 3600 });
  } else {
    focusBlockDeepLink(myEpoch);
  }
}

// 作品回收站：删除的共建作品先留在这里，可恢复（含划线评论），也可彻底删除。
async function renderRecycle(myEpoch) {
  if (!session.token) {
    toast('登录后才能查看回收站');
    navigate('/me');
    return;
  }
  viewEl.innerHTML = `<section class="page recycle-page">${loading('读取回收站…')}</section>`;
  let data;
  try {
    data = await api('/works/recycle');
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
    return;
  }
  if (epoch !== myEpoch) return;
  const items = Array.isArray(data.items) ? data.items : [];
  viewEl.innerHTML = `<section class="page recycle-page">
    <div class="pf-back-row"><button class="pf-back" data-back data-back-to="#/me">‹ 我的</button></div>
    <header class="recycle-head">
      <div class="pf-kicker">诗词共建 · 作品回收站</div>
      <h2 class="recycle-title">回收站</h2>
      <p class="recycle-sub">误删的作品会留在这里，可恢复原样，划线评论一并保留；彻底删除后不可恢复。</p>
    </header>
    ${items.length
      ? `<div class="recycle-list">${items.map((it) => `<article class="recycle-item" data-recycle-id="${esc(it.id)}">
          <div class="recycle-main">
            <div class="recycle-name">${disp(it.title || '')}</div>
            <div class="recycle-meta">
              <span>${esc(workKindLabel(it.kind))}</span><i></i>
              <span>${disp(it.profile_author || '')}人物志</span><i></i>
              <span>${it.note_count || 0} 条评论</span><i></i>
              <span>删除于 ${disp((it.deleted_at || '').slice(0, 16).replace('T', ' '))}</span>
            </div>
          </div>
          <div class="recycle-btns">
            <button type="button" class="btn recycle-restore" data-recycle-restore="${esc(it.id)}">恢复</button>
            <button type="button" class="btn ghost danger" data-recycle-purge="${esc(it.id)}">彻底删除</button>
          </div>
        </article>`).join('')}</div>`
      : '<div class="recycle-empty">回收站是空的</div>'}
  </section>`;
  const byId = new Map(items.map((it) => [it.id, it]));
  viewEl.onclick = (event) => {
    const restoreBtn = event.target.closest('[data-recycle-restore]');
    const purgeBtn = event.target.closest('[data-recycle-purge]');
    if (!restoreBtn && !purgeBtn) return;
    const id = restoreBtn ? restoreBtn.dataset.recycleRestore : purgeBtn.dataset.recyclePurge;
    const item = byId.get(id);
    if (!item) return;
    (async () => {
      if (restoreBtn) {
        try {
          await api(`/works/${encodeURIComponent(id)}/restore`, { method: 'POST' });
          toast(`已恢复到${item.profile_author || ''}人物志`);
          await renderRecycle(myEpoch);
        } catch (error) {
          toast(error.message || '恢复失败');
        }
        return;
      }
      const ok = await confirmSheet(`彻底删除后不可恢复，作品与 ${item.note_count || 0} 条划线评论都会永久消失。`, '彻底删除');
      if (!ok) return;
      try {
        await api(`/works/${encodeURIComponent(id)}/permanent`, { method: 'DELETE' });
        toast('已彻底删除');
        await renderRecycle(myEpoch);
      } catch (error) {
        toast(error.message || '删除失败');
      }
    })();
  };
}

// 人物串诗长文阅读页：以生平为骨、名句为肉，文中每句引诗可点开全诗。
async function renderProfile(author, myEpoch) {
  const key = String(author || '').trim();
  let data;
  let works = { total: 0, items: [] };
  try {
    const [pdata, wdata] = await Promise.all([
      api(`/profiles/${encodeURIComponent(key)}`, { token: '' }),
      api(`/works?profile_author=${encodeURIComponent(key)}&limit=20`)
        .catch(() => ({ total: 0, items: [] })),
    ]);
    data = pdata;
    if (wdata && typeof wdata === 'object') works = wdata;
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = `<section class="page">${errorView(error.message)}</section>`;
    return;
  }
  if (epoch !== myEpoch) return;

  const linkable = new Set(data.linkable_people || []);
  const counts = data.reading_counts || {};
  const noteTotal = (data.note_anchors || []).reduce((sum, a) => sum + (a.count || 0), 0);
  // 正文块顺序与展示纯文本长度：与后端 block_map 同口径，供跨段锚点按段展开。
  const profileOrder = [];
  const profileLens = new Map();
  (data.intro || []).forEach((t, i) => { const k = `intro:${i}`; profileOrder.push(k); profileLens.set(k, prosePlain(t).length); });
  (data.sections || []).forEach((sec) => (sec.blocks || []).forEach((b) => {
    if (b.t !== 'p') return;
    const k = b.block_key || '';
    if (!k) return;
    profileOrder.push(k);
    profileLens.set(k, prosePlain(b.v).length);
  }));
  (data.outro || []).forEach((t, i) => { const k = `outro:${i}`; profileOrder.push(k); profileLens.set(k, prosePlain(t).length); });
  // 共建批注锚点按段落 key 索引（跨段锚点拆成每段片段），供正文就地渲染极淡虚线与极小上标。
  const anchorsByBlock = new Map();
  for (const a of expandAnchorSegments(
    data.note_anchors || [], profileOrder, (k) => profileLens.get(k) || 0)) {
    if (!anchorsByBlock.has(a.block_key)) anchorsByBlock.set(a.block_key, []);
    anchorsByBlock.get(a.block_key).push(a);
  }
  // 每张引诗卡的共读上下文（按 poem_id 索引），供点击共读按钮时取用。
  const cardMap = new Map();
  // 正文里 [[人名]] 点进作者页；[[v:verse_id|显示文本]] 点开该诗全文并高亮。
  // 凡是说到人名、诗名、诗句都带链接（validate_profiles 会校验不漏）。
  const renderProse = (text) => String(text || '')
    .replace(/\[\[v:([^|\]]+)\|([^\]]+)\]\]/g, (_, id, label) =>
      `<span class="pf-vlink poem-look" data-verse-id="${esc(id)}" data-verse-q="${esc(label.replace(/[《》「」]/g, ''))}" data-focus="${esc(label.startsWith('《') ? '' : label.replace(/[「」]/g, ''))}" title="点开看全诗">${disp(label)}</span>`)
    .replace(/\[\[([^\]]+)\]\]/g, (_, name) =>
      linkable.has(name)
        ? `<span class="pf-person" data-profile-person="${esc(name)}" title="看${disp(name)}的诗词">${disp(name)}</span>`
        : disp(name));

  // 把一段正文按批注锚点切成「普通 / 被批注」片段：
  // 选中的是中间哪句，极淡虚线就落在哪句，句末缀一个极小上标数字，不占行、不打断阅读。
  const renderAnnotatedProse = (text, blockKey, anchors) => {
    const src = String(text || '');
    if (!anchors || !anchors.length) return renderProse(src);
    const tokens = [];
    const re = /\[\[v:([^|\]]+)\|([^\]]+)\]\]|\[\[([^\]]+)\]\]/g;
    const pushPlain = (s) => {
      if (s) tokens.push({ plain: dispText(s), html: (c) => esc(c) });
    };
    let last = 0, m;
    while ((m = re.exec(src))) {
      pushPlain(src.slice(last, m.index));
      if (m[1]) {
        const vid = m[1], label = m[2], plain = dispText(label);
        tokens.push({
          plain,
          html: (c) => `<span class="pf-vlink poem-look" data-verse-id="${esc(vid)}" data-verse-q="${esc(label.replace(/[《》「」]/g, ''))}" data-focus="${esc(label.startsWith('《') ? '' : label.replace(/[「」]/g, ''))}" title="点开看全诗">${esc(c)}</span>`,
        });
      } else {
        const name = m[3], plain = dispText(name);
        tokens.push({
          plain,
          html: (c) => linkable.has(name)
            ? `<span class="pf-person" data-profile-person="${esc(name)}" title="看${disp(name)}的诗词">${esc(c)}</span>`
            : esc(c),
        });
      }
      last = re.lastIndex;
    }
    pushPlain(src.slice(last));
    const full = tokens.map((t) => t.plain).join('');
    const valid = anchors.filter((a) => a.start >= 0 && a.end <= full.length && a.end > a.start);
    if (!valid.length) return renderProse(src);
    const bounds = new Set([0, full.length]);
    valid.forEach((a) => { bounds.add(a.start); bounds.add(a.end); });
    const pts = Array.from(bounds).sort((a, b) => a - b);
    const ownerOf = (s, e) => valid.find((a) => a.start <= s && a.end >= e) || null;
    const sliceHtml = (s, e) => {
      let out = '', pos = 0;
      for (const t of tokens) {
        const ts = pos, te = pos + t.plain.length;
        pos = te;
        if (te <= s || ts >= e) continue;
        const a = Math.max(ts, s), b = Math.min(te, e);
        out += t.html(t.plain.slice(a - ts, b - ts));
      }
      return out;
    };
    let html = '';
    for (let i = 0; i < pts.length - 1; i++) {
      const s = pts[i], e = pts[i + 1];
      const seg = sliceHtml(s, e);
      const owner = ownerOf(s, e);
      html += owner
        ? `<span class="pf-annot" data-ann-key="${esc(owner.anchor_key)}" title="点开看评论">${seg}</span>`
        : seg;
      for (const a of valid) {
        if (a.end === e && a.sup !== false) {
          html += `<sup class="pf-annot-n" data-ann-key="${esc(a.anchor_key)}" title="${a.count} 条评论">${a.count}</sup>`;
        }
      }
    }
    return html;
  };

  const renderBlock = (b) => {
    if (b.t === 'p') return `<p class="pf-p" data-pf-block="${esc(b.block_key || '')}">${renderAnnotatedProse(b.v, b.block_key, anchorsByBlock.get(b.block_key))}</p>`;
    const pid = b.poem_id || '';
    const first = (b.lines || [])[0] || {};
    const rc = counts[pid] || { total: 0, participants: 0 };
    if (pid) {
      cardMap.set(pid, {
        source: b.source || '',
        author: data.author || '',
        verse: {
          verse_id: first.verse_id || '',
          content: first.focus || first.text || '',
          author: data.author || '',
          title: String(b.source || '').replace(/^《|》$/g, ''),
          dynasty: data.dynasty || '',
        },
      });
    }
    const readLabel = rc.total
      ? `共读 · ${rc.participants} 人 ${rc.total} 条`
      : '共读 · 写下第一句';
    return `<blockquote class="pf-quote">
        <div class="pf-lines">${(b.lines || []).map((ln) => `
          <div class="pf-line poem-look" data-verse-id="${esc(ln.verse_id)}" data-verse-q="${esc(ln.text)}" data-focus="${esc(ln.focus)}" title="点开看全诗">${disp(ln.text)}</div>`).join('')}</div>
        <div class="pf-meta">
          <span class="pf-src poem-look" data-verse-id="${esc(first.verse_id || '')}" title="点开看全诗">${disp(b.source || '')}</span>
          ${pid ? `<button class="pf-readings-btn" data-pf-readings="${esc(pid)}" title="看大家在这首上写的，也接一句">${esc(readLabel)}</button>` : ''}
        </div>
      </blockquote>`;
  };

  viewEl.innerHTML = `<section class="page pf-page">
    <div class="pf-back-row"><button class="pf-back" data-back data-back-to="#/people">‹ 返回人物志</button></div>
    <header class="pf-head">
      <div class="pf-kicker">人物志 · 长文 · ${disp(data.dynasty)} · ${disp(data.author)}</div>
      <h2 class="pf-title">${disp(data.title)}</h2>
      <div class="pf-sub">${disp(data.subtitle)}</div>
      <button type="button" class="note-all-btn" data-note-all>${noteTotal} 条评论 ›</button>
    </header>
    <div class="pf-intro">${(data.intro || []).map((p, i) => `<p class="pf-p" data-pf-block="intro:${i}">${renderAnnotatedProse(p, `intro:${i}`, anchorsByBlock.get(`intro:${i}`))}</p>`).join('')}</div>
    ${(data.sections || []).map((s) => `<section class="pf-sec">
      <h3 class="pf-h">${disp(s.heading)}</h3>
      ${(s.blocks || []).map(renderBlock).join('')}
    </section>`).join('')}
    <div class="pf-outro">${(data.outro || []).map((p, i) => `<p class="pf-p" data-pf-block="outro:${i}">${renderAnnotatedProse(p, `outro:${i}`, anchorsByBlock.get(`outro:${i}`))}</p>`).join('')}</div>
    <div class="pf-read">
      ${CHRONICLE_SLUGS[data.author] ? `<a class="btn chronicle-entry" href="#/chronicle/${esc(CHRONICLE_SLUGS[data.author])}">
        <span class="chronicle-entry-k">年谱长卷 · 1036—1101</span>
        <span class="chronicle-entry-t">苏轼一生年谱 · 逐年细目与征引 →</span>
      </a>` : ''}
      <button class="btn ghost pf-col-btn" data-profile-author="${esc(data.author)}">看${disp(data.author)}全部诗作</button>
      <button class="btn pf-col-btn" data-profile-collection="${esc('author:' + data.author)}">进入${disp(data.author)}诗单 · 接着打卡</button>
    </div>
    ${personWorkLinks(data.author, works)}
  </section>`;

  const colBtn = $('[data-profile-collection]', viewEl);
  if (colBtn) colBtn.onclick = () => openCollectionSheet(colBtn.dataset.profileCollection);
  const authorBtn = $('[data-profile-author]', viewEl);
  if (authorBtn) authorBtn.onclick = () => navigate(`/author/${encodeURIComponent(authorBtn.dataset.profileAuthor)}`);
  viewEl.onclick = (event) => {
    if (event.target.closest('[data-note-all]')) {
      openAnnotationSheet({
        scope: 'profile', targetId: author, all: true,
        onDone: () => renderProfile(author, myEpoch),
      });
      return;
    }
    const person = event.target.closest('[data-profile-person]');
    if (person) { navigate(`/author/${encodeURIComponent(person.dataset.profilePerson)}`); return; }
    const readBtn = event.target.closest('[data-pf-readings]');
    if (readBtn) {
      const pid = readBtn.dataset.pfReadings;
      const ctx = cardMap.get(pid);
      if (ctx) openReadingsSheet({ poemId: pid, ...ctx, onDone: () => renderProfile(author, myEpoch) });
    }
    const ann = event.target.closest('[data-ann-key]');
    if (ann) {
      openProfileNoteSheet({
        author,
        anchorKey: ann.dataset.annKey,
        onDone: () => renderProfile(author, myEpoch),
      });
      return;
    }
  };

  // 划选任意一句浮出「写想法」按钮；锚点取「段落 key + 段内显示偏移 + 选中原文」。
  bindProfileSelection(author, myEpoch);
  const profileSub = String(data.subtitle || '').split(' · ')[0] || data.title || '';
  bindDocReadProgress({
    kind: 'profile',
    id: author,
    title: `${data.author}《${profileSub}》`,
    detailOf: readDetailSnippet,
    resume: resumeRequested(),
  });
  const deep = consumeNoteDeepLink();
  if (deep) {
    focusNoteAnchor(deep.anchorKey, '', { instant: true, hold: 3600 });
  } else {
    focusBlockDeepLink(myEpoch);
  }
}

// 苏轼一生年谱长卷：原样嵌入静态片段（保留原排版与六处底色转弯年份），
// 与长文、共建作品统一接入划线评论：划选任意一句写评论、编辑/删除、相互回复。
const MATERIAL_KEY = { chronicle: 'chronicle:sushi', novel: 'novel:xinqiji' };

function materialBlockMap(catalog) {
  const out = {};
  (catalog && Array.isArray(catalog.blocks) ? catalog.blocks : []).forEach((b) => {
    out[b.block_key] = b.text;
  });
  return out;
}

async function renderChronicle(slug, myEpoch) {
  if (pfSelState) pfSelState.hide();
  const author = Object.keys(CHRONICLE_SLUGS).find((k) => CHRONICLE_SLUGS[k] === slug);
  if (!author) {
    viewEl.innerHTML = `<section class="page">${emptyState({
      title: '页面不存在', text: '这份年谱暂时没有收录。',
      cta: '回到人物志', href: '#/people',
    })}</section>`;
    return;
  }
  viewEl.innerHTML = `<section class="page chronicle-page">
    <div class="pf-back-row"><button class="pf-back" data-back data-back-to="#/people">‹ 返回人物志</button></div>
    <header class="chronicle-head"><h2>苏轼一生年谱长卷</h2></header>
    <div id="chronicle-body">${loading('展开年谱长卷…')}</div>
    <div class="pf-read" id="chronicle-read"></div>
  </section>`;
  try {
    const [res, pdata, wdata, catalog] = await Promise.all([
      fetch(`./chronicle_sushi.html?v=0.107.2`),
      api('/profiles', { token: '' }).catch(() => ({ items: [] })),
      api(`/works?profile_author=${encodeURIComponent(author)}&limit=20`)
        .catch(() => ({ total: 0, items: [] })),
      api(`/materials/${encodeURIComponent(MATERIAL_KEY.chronicle)}`),
    ]);
    if (!res.ok) throw new Error('年谱载入失败');
    const html = await res.text();
    if (epoch !== myEpoch) return;
    const body = $('#chronicle-body');
    if (!body || !body.isConnected) return;
    body.innerHTML = `<div class="chronicle-doc">${html}</div>
      <div class="chronicle-source">原载：若夫水与月《苏轼一生年谱长卷增补版（1036—1101）》</div>`;
    const head = $('.chronicle-head', viewEl);
    if (head) head.insertAdjacentHTML('beforeend', `<button type="button" class="note-all-btn" data-note-all>${catalog.total || 0} 条评论 ›</button>`);
    const blocks = materialBlockMap(catalog);
    annotateMaterialBlocks($('.chronicle-doc', body), blocks, catalog.anchors);
    viewEl.onclick = (event) => {
      if (event.target.closest('[data-note-all]')) {
        openAnnotationSheet({
          scope: 'material', targetId: MATERIAL_KEY.chronicle, all: true,
          onDone: () => renderChronicle(slug, myEpoch),
        });
        return;
      }
      const ann = event.target.closest('[data-ann-key]');
      if (!ann) return;
      openMaterialNoteSheet({
        materialKey: MATERIAL_KEY.chronicle,
        anchorKey: ann.dataset.annKey,
        onDone: () => renderChronicle(slug, myEpoch),
      });
    };
    bindTextSelection(myEpoch, (draft) => openMaterialNoteSheet({
      materialKey: MATERIAL_KEY.chronicle,
      draft,
      onDone: () => renderChronicle(slug, myEpoch),
    }));
    bindDocReadProgress({
      kind: 'chronicle',
      id: slug,
      title: `${author}《一生年谱》`,
      detailOf: readDetailSnippet,
      resume: resumeRequested(),
    });
    const deep = consumeNoteDeepLink();
    if (deep) {
      focusNoteAnchor(deep.anchorKey, '', { instant: true, hold: 3600 });
    } else {
      focusBlockDeepLink(myEpoch);
    }
    const others = personMaterialLinks(author, (pdata.items || []), '年谱');
    const cta = { 长文: '读', 年谱: '看', 小说: '读', 诗作: '看' };
    const suffix = { 长文: '长文', 年谱: '年谱长卷', 小说: '小说', 诗作: '全部诗作' };
    const read = $('#chronicle-read');
    if (read) read.innerHTML = `<a class="btn ghost pf-col-btn" href="#/people">回到人物志</a>`
      + others.map((it) => `<a class="btn ghost pf-col-btn" href="${esc(it.href)}">${cta[it.kind]}${disp(author)}${suffix[it.kind]}</a>`).join('')
      + personWorkLinks(author, wdata);
  } catch (error) {
    if (epoch !== myEpoch) return;
    const body = $('#chronicle-body');
    if (body) body.innerHTML = errorView(error.message);
  }
}

// 辛弃疾长篇小说《刀与词 · 稼轩自叙》：原样排版静态片段，按章分批加载。
// 首屏只取 index.html（封面 + 目录 + 前两章），滚动到底追加下一章，目录点选自动补齐到对应章。
// 与长文、年谱、共建作品统一接入划线评论，新追加章节沿用同一套块键与批注渲染。
async function renderNovel(slug, myEpoch) {
  if (pfSelState) pfSelState.hide();
  if (novelObserver) { novelObserver.disconnect(); novelObserver = null; }
  novelFillAll = null;
  novelFillTo = null;
  novelEnsureAnchor = null;
  novelRefreshNotes = null;
  const author = Object.keys(NOVEL_SLUGS).find((k) => NOVEL_SLUGS[k] === slug);
  const meta = NOVEL_META[slug];
  if (!author || !meta) {
    viewEl.innerHTML = `<section class="page">${emptyState({
      title: '页面不存在', text: '这部小说暂时没有收录。',
      cta: '回到人物志', href: '#/people',
    })}</section>`;
    return;
  }
  viewEl.innerHTML = `<section class="page novel-page">
    <div class="pf-back-row"><button class="pf-back" data-back data-back-to="#/people">‹ 返回人物志</button></div>
    <div class="note-all-entry" id="novel-note-entry"></div>
    <div id="novel-resume" class="novel-resume" hidden></div>
    <div id="novel-body">${loading('展开书卷…')}</div>
    <button type="button" class="novel-toc-fab" data-novel-toc>☰ 目录</button>
    <div class="pf-read" id="novel-read"></div>
  </section>`;
  try {
    const [res, pdata, wdata, catalog] = await Promise.all([
      fetch(`./novel_xinqiji/index.html?v=0.107.2`),
      api('/profiles', { token: '' }).catch(() => ({ items: [] })),
      api(`/works?profile_author=${encodeURIComponent(author)}&limit=20`)
        .catch(() => ({ total: 0, items: [] })),
      api(`/materials/${encodeURIComponent(MATERIAL_KEY.novel)}`),
    ]);
    if (!res.ok) throw new Error('小说载入失败');
    const html = await res.text();
    if (epoch !== myEpoch) return;
    const body = $('#novel-body');
    if (!body || !body.isConnected) return;
    body.innerHTML = html;
    const noteEntry = $('#novel-note-entry');
    if (noteEntry) noteEntry.innerHTML = `<button type="button" class="note-all-btn" data-note-all>${catalog.total || 0} 条评论 ›</button>`;
    const blocks = materialBlockMap(catalog);
    const cursor = annotateMaterialBlocks(body, blocks, catalog.anchors);
    const material = { blocks, anchors: catalog.anchors || [], cursor };
    // 提交 / 编辑 / 删除评论后只就地刷新批注与计数，不重绘整页，保住已展开章节与阅读位置。
    const refreshNotes = async () => {
      if (epoch !== myEpoch) return;
      try {
        const fresh = await api(`/materials/${encodeURIComponent(MATERIAL_KEY.novel)}`);
        if (epoch !== myEpoch) return;
        // 必须从 #novel-body 整棵重扫：块键按素材全部 <p> 顺序编号（含卷首题记），只扫正文会整体错位。
        const root = $('#novel-body');
        if (!root || !root.isConnected) return;
        if (pfSelState) pfSelState.hide();
        unannotateMaterialBlocks(root);
        material.blocks = materialBlockMap(fresh);
        material.anchors = fresh.anchors || [];
        material.cursor = annotateMaterialBlocks(root, material.blocks, material.anchors, 0);
        const entry = $('#novel-note-entry');
        if (entry) {
          entry.innerHTML = `<button type="button" class="note-all-btn" data-note-all>${fresh.total || 0} 条评论 ›</button>`;
        }
      } catch (_) {}
    };
    novelRefreshNotes = refreshNotes;
    viewEl.onclick = (event) => {
      if (event.target.closest('[data-note-all]')) {
        openAnnotationSheet({
          scope: 'material', targetId: MATERIAL_KEY.novel, all: true,
          onDone: refreshNotes,
        });
        return;
      }
      const ann = event.target.closest('[data-ann-key]');
      if (!ann) return;
      openMaterialNoteSheet({
        materialKey: MATERIAL_KEY.novel,
        anchorKey: ann.dataset.annKey,
        onDone: refreshNotes,
      });
    };
    bindTextSelection(myEpoch, (draft) => openMaterialNoteSheet({
      materialKey: MATERIAL_KEY.novel,
      draft,
      onDone: refreshNotes,
    }));
    const deep = consumeNoteDeepLink();
    const others = personMaterialLinks(author, (pdata.items || []), '小说');
    const cta = { 长文: '读', 年谱: '看', 小说: '读', 诗作: '看' };
    const suffix = { 长文: '长文', 年谱: '年谱长卷', 小说: '小说', 诗作: '全部诗作' };
    const read = $('#novel-read');
    if (read) read.innerHTML = `<a class="btn ghost pf-col-btn" href="#/people">回到人物志</a>`
      + others.map((it) => `<a class="btn ghost pf-col-btn" href="${esc(it.href)}">${cta[it.kind]}${disp(author)}${suffix[it.kind]}</a>`).join('')
      + personWorkLinks(author, wdata);
    initNovelPaging(myEpoch, slug, material);
    if (deep) {
      await focusNoteAnchor(deep.anchorKey, '', { instant: true, hold: 3600 });
    } else {
      await focusBlockDeepLink(myEpoch);
    }
  } catch (error) {
    if (epoch !== myEpoch) return;
    const body = $('#novel-body');
    if (body) body.innerHTML = errorView(error.message);
  }
}

function initNovelPaging(myEpoch, slug, material = null) {
  const TOTAL = 40;
  let loaded = 2; // index.html 已内嵌第 1—2 章
  let busy = false;
  let jumping = false;
  const article = $('#novel-article');
  const more = $('#novel-more');
  if (!article || !more) return;
  // 追加章节时沿用同一套块键与批注高亮，块序号与服务端目录顺序严格一致。
  const appendChapter = (html) => {
    article.insertAdjacentHTML('beforeend', html);
    if (material) {
      material.cursor = annotateMaterialBlocks(
        article, material.blocks, material.anchors, material.cursor
      );
    }
  };

  // 阅读进度存本机：章号 + 阅读线所在的段落与偏移，回来/刷新都能落回上次停下的位置。
  const KEY = `shici.novel.${slug || 'xinqiji'}`;
  const READ_LINE = 140;
  const novelAuthor = Object.keys(NOVEL_SLUGS).find((k) => NOVEL_SLUGS[k] === slug) || '';
  const novelBook = String((NOVEL_META[slug] && NOVEL_META[slug].title) || '').split(' · ')[0] || '';
  const novelTitle = novelAuthor && novelBook ? `${novelAuthor}《${novelBook}》` : (novelBook || slug || '');
  const chapterName = (n) => {
    const h = document.getElementById(`ch${n}`);
    if (!h) return `第 ${n} 章`;
    const no = h.querySelector('.ch-no');
    const rest = h.textContent.replace(no ? no.textContent : '', '').trim();
    return no ? `${no.textContent.trim()}${rest ? ` ${rest}` : ''}` : h.textContent.trim();
  };
  const resumeReq = resumeRequested();
  const readSaved = () => {
    try {
      const raw = JSON.parse(localStorage.getItem(KEY) || 'null');
      if (!raw) return null;
      const ch = Number(typeof raw === 'number' ? raw : raw.ch);
      if (!Number.isFinite(ch) || ch < 1 || ch > TOTAL) return null;
      return {
        ch: Math.floor(ch),
        block: typeof raw.block === 'string' ? raw.block : '',
        off: Number(raw.off) || 0,
        chOff: Number(raw.chOff) || 0,
        at: Number(raw.at) || 0,
      };
    } catch (_) { return null; }
  };
  const saveProgress = (pos) => {
    try { localStorage.setItem(KEY, JSON.stringify({ ...pos, at: Date.now() })); }
    catch (_) {}
    writeDocProgress('novel', slug || 'xinqiji', pos);
    writeLastRead({
      kind: 'novel', id: slug || 'xinqiji', title: novelTitle, detail: chapterName(pos.ch),
    });
  };
  const clearProgress = () => {
    try { localStorage.removeItem(KEY); } catch (_) {}
    try { localStorage.removeItem(`${READ_DOC_PREFIX}novel.${slug || 'xinqiji'}`); } catch (_) {}
    clearLastReadIf('novel', slug || 'xinqiji');
  };
  const markToc = (ch) => {
    $$('.novel-doc .toc a[data-goto], .ntoc-item[data-goto]').forEach((x) => {
      x.classList.toggle('on', Number(String(x.dataset.goto).replace(/^ch/, '')) === ch);
    });
  };
  const heads = () => $$('#novel-article h2[id^="ch"]');
  const currentChapter = () => {
    let cur = 1;
    for (const h of heads()) {
      if (h.getBoundingClientRect().top > READ_LINE) break;
      cur = Number(h.id.replace(/^ch/, '')) || cur;
    }
    return Math.min(Math.max(cur, 1), TOTAL);
  };
  const readPosition = () => {
    const ch = currentChapter();
    const h = document.getElementById(`ch${ch}`);
    const chOff = h ? Math.round(-h.getBoundingClientRect().top) : 0;
    // 二分找阅读线下方最近的段落；章节全展开后段落很多，避免逐段取矩形。
    const blocks = $$('#novel-article [data-pf-block]');
    let lo = 0, hi = blocks.length - 1, pick = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (blocks[mid].getBoundingClientRect().bottom > READ_LINE) { pick = mid; hi = mid - 1; }
      else lo = mid + 1;
    }
    let block = '', off = 0;
    if (pick >= 0) {
      const r = blocks[pick].getBoundingClientRect();
      block = blocks[pick].dataset.pfBlock || '';
      off = Math.round(READ_LINE - r.top);
    }
    return { ch, block, off, chOff };
  };

  const saved = readSaved();
  const resumeBar = $('#novel-resume');
  if (resumeBar && saved && (saved.ch > 1 || saved.block || Math.abs(saved.chOff) > 80)) {
    resumeBar.innerHTML = `<span>上次读到第 ${saved.ch} 章</span><button type="button" data-novel-resume="${saved.ch}">继续读 ›</button>`;
    resumeBar.hidden = false;
  }

  const updateMore = (hint = '') => {
    const tail = hint ? ` · ${hint}` : '';
    more.innerHTML = loaded >= TOTAL
      ? `<div>全 ${TOTAL} 章已读完${tail}</div>`
      : `<div>已展开 ${loaded} / ${TOTAL} 章${tail}</div>
         <button type="button" data-novel-next>继续读第 ${loaded + 1} 章 ›</button>`;
  };

  async function loadNext(silent = false) {
    if (busy || jumping || loaded >= TOTAL || epoch !== myEpoch || !article.isConnected) return false;
    busy = true;
    updateMore(silent ? '' : '正在展开…');
    let ok = false;
    try {
      const res = await fetch(`./novel_xinqiji/ch${loaded + 1}.html`);
      if (!res.ok) throw new Error('章节载入失败');
      const html = await res.text();
      if (epoch !== myEpoch || !article.isConnected) return false;
      appendChapter(html);
      loaded += 1;
      ok = true;
      updateMore();
    } catch (error) {
      if (epoch === myEpoch) updateMore(error.message || '载入失败，点此重试');
    } finally {
      busy = false;
    }
    return ok;
  }

  // 跳章时并行分批补齐缺失章节（线上网关每请求有固定往返，逐章串行要等很久）
  async function fillTo(n) {
    if (jumping) return false;
    jumping = true;
    try {
      while (loaded < n && epoch === myEpoch && article.isConnected) {
        const want = Math.min(6, n - loaded);
        const nums = [];
        for (let i = 1; i <= want; i++) nums.push(loaded + i);
        const parts = await Promise.all(nums.map(async (k) => {
          const res = await fetch(`./novel_xinqiji/ch${k}.html`);
          if (!res.ok) throw new Error('章节载入失败');
          return res.text();
        }));
        if (epoch !== myEpoch || !article.isConnected) return false;
        for (const part of parts) appendChapter(part);
        loaded += want;
        updateMore();
      }
      return epoch === myEpoch && article.isConnected;
    } catch (error) {
      if (epoch === myEpoch) updateMore(error.message || '载入失败，点此重试');
      return false;
    } finally {
      jumping = false;
    }
  }
  novelFillAll = () => fillTo(TOTAL);
  novelFillTo = (n) => fillTo(Math.max(1, Math.min(TOTAL, n)));
  // 按需补齐到锚点所在章节：从评论卡深链进小说时不必一次展开全部 40 章。
  novelEnsureAnchor = async (anchorKey) => {
    const sel = `[data-ann-key="${CSS.escape(anchorKey)}"]`;
    const lookup = () => viewEl.querySelector(sel);
    let hit = lookup();
    while (!hit && loaded < TOTAL && epoch === myEpoch && article.isConnected) {
      const target = Math.min(TOTAL, loaded + 4);
      if (!await fillTo(target)) break;
      hit = lookup();
    }
    return hit;
  };

  // 进度防抖写入；首屏路由归零 / 浏览器自动滚动恢复不覆盖旧进度，只记录真实阅读中的滚动。
  const prevRestoration = ('scrollRestoration' in history) ? history.scrollRestoration : '';
  try {
    if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
    // 路由的 scrollTo(0,0) 受全站平滑滚动影响；进小说页立即落顶，避免动画中的滚动事件误写进度。
    window.scrollTo({ top: 0, behavior: 'instant' });
  } catch (_) {}
  let armed = false;
  let restoring = false;
  let dirty = false;
  let saveTimer = 0;
  let armTimer = 0;
  const arm = () => {
    if (armed) return;
    armed = true;
    if (armTimer) { clearTimeout(armTimer); armTimer = 0; }
  };
  const onIntent = () => arm();
  armTimer = setTimeout(arm, 350);
  window.addEventListener('wheel', onIntent, { passive: true });
  window.addEventListener('touchstart', onIntent, { passive: true });
  window.addEventListener('pointerdown', onIntent, { passive: true });
  window.addEventListener('keydown', onIntent);
  const persistNow = (force = false) => {
    if (restoring || (!force && !dirty)) return;
    if (window.scrollY <= 4) {
      // 回到封面顶部视为没在读，清掉旧进度，下次不再弹「继续读」。
      clearProgress();
      dirty = false;
      return;
    }
    const pos = readPosition();
    saveProgress(pos);
    dirty = false;
    markToc(pos.ch);
  };
  const flushSave = () => {
    if (saveTimer) { clearTimeout(saveTimer); saveTimer = 0; }
    if (dirty) persistNow(true);
  };
  const onVisibility = () => { if (document.visibilityState === 'hidden') flushSave(); };
  window.addEventListener('pagehide', flushSave);
  document.addEventListener('visibilitychange', onVisibility);
  const afterScrollSettled = () => new Promise((resolve) => {
    requestAnimationFrame(() => requestAnimationFrame(resolve));
  });
  const scrollToPosition = (pos) => {
    const el = pos.block
      ? article.querySelector(`[data-pf-block="${CSS.escape(pos.block)}"]`)
      : null;
    if (el) {
      const y = el.getBoundingClientRect().top + window.scrollY - READ_LINE + pos.off;
      window.scrollTo({ top: Math.max(0, y), behavior: 'instant' });
      return;
    }
    const h = document.getElementById(`ch${pos.ch}`);
    if (!h) return;
    if (Math.abs(pos.chOff) > 2) {
      const y = h.getBoundingClientRect().top + window.scrollY + pos.chOff;
      window.scrollTo({ top: Math.max(0, y), behavior: 'instant' });
    } else {
      h.scrollIntoView({ behavior: 'instant', block: 'start' });
    }
  };
  async function jumpToChapter(n) {
    if (!n || n < 1 || n > TOTAL || epoch !== myEpoch) return;
    restoring = true;
    if (saveTimer) { clearTimeout(saveTimer); saveTimer = 0; }
    markToc(n);
    try {
      if (!await fillTo(n) || epoch !== myEpoch) return;
      const el = document.getElementById(`ch${n}`);
      if (el) el.scrollIntoView({ behavior: 'instant', block: 'start' });
      await afterScrollSettled();
    } finally {
      restoring = false;
    }
    persistNow(true);
  }
  async function jumpToProgress(pos) {
    if (!pos || pos.ch < 1 || pos.ch > TOTAL || epoch !== myEpoch) return;
    restoring = true;
    if (saveTimer) { clearTimeout(saveTimer); saveTimer = 0; }
    markToc(pos.ch);
    try {
      if (!await fillTo(pos.ch) || epoch !== myEpoch) return;
      scrollToPosition(pos);
      await afterScrollSettled();
    } finally {
      restoring = false;
    }
    persistNow(true);
  }

  more.onclick = (event) => {
    if (event.target.closest('[data-novel-next]')) loadNext();
  };
  if (resumeBar) resumeBar.onclick = (event) => {
    const btn = event.target.closest('[data-novel-resume]');
    if (btn) jumpToProgress(saved);
  };

  // 顶部目录点选：补齐到目标章再滚动定位，不用 #chN 锚点以免与 SPA 路由冲突
  const toc = $('.novel-doc .toc');
  if (toc) toc.onclick = (event) => {
    const a = event.target.closest('[data-goto]');
    if (!a) return;
    event.preventDefault();
    const n = Number(String(a.dataset.goto).replace(/^ch/, ''));
    if (n >= 1 && n <= TOTAL) jumpToChapter(n);
  };

  if (resumeReq) {
    if (saved) {
      jumpToProgress(saved).then(clearResumeParam, clearResumeParam);
    } else {
      clearResumeParam();
    }
  }

  // 阅读中常驻目录按钮：任意位置一键开目录跳章，不必滚回卷首
  const fab = $('[data-novel-toc]');
  if (fab) fab.onclick = () => {
    const cur = currentChapter();
    markToc(cur);
    flushSave();
    const sheet = openNovelTocSheet(cur, jumpToChapter);
    if (!sheet) return;
    const list = $('#novel-toc-sheet', sheet.el);
    const on = list && $('.ntoc-item.on', list);
    if (on && list) {
      const top = on.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop;
      list.scrollTop = Math.max(0, top - list.clientHeight / 2 + on.clientHeight / 2);
    }
  };

  const onScroll = () => {
    if (!armed || restoring) return;
    dirty = true;
    if (saveTimer) return;
    saveTimer = setTimeout(() => {
      saveTimer = 0;
      persistNow();
    }, 160);
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  novelCleanup = () => {
    window.removeEventListener('scroll', onScroll);
    window.removeEventListener('wheel', onIntent);
    window.removeEventListener('touchstart', onIntent);
    window.removeEventListener('pointerdown', onIntent);
    window.removeEventListener('keydown', onIntent);
    window.removeEventListener('pagehide', flushSave);
    document.removeEventListener('visibilitychange', onVisibility);
    if (armTimer) clearTimeout(armTimer);
    flushSave();
    try { if ('scrollRestoration' in history) history.scrollRestoration = prevRestoration || 'auto'; } catch (_) {}
  };

  // 滚动接近底部自动续读下一章
  if ('IntersectionObserver' in window) {
    novelObserver = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) loadNext(true);
    }, { rootMargin: '320px 0px' });
    novelObserver.observe(more);
  }
}

function openNovelTocSheet(current, onPick) {
  const toc = $('.novel-doc .toc');
  if (!toc) return null;
  const vols = $$('.vol', toc).map((vol) => {
    const name = $('.vol-name', vol)?.textContent || '';
    const desc = $('.vol-desc', vol)?.textContent || '';
    const links = $$('a[data-goto]', vol).map((a) => {
      const n = Number(String(a.dataset.goto).replace(/^ch/, ''));
      return `<a class="ntoc-item${n === current ? ' on' : ''}" data-goto="${esc(a.dataset.goto)}">${esc(a.textContent)}</a>`;
    }).join('');
    return `<div class="ntoc-vol"><div class="ntoc-vol-name">${esc(name)}</div>`
      + `<div class="ntoc-vol-desc">${esc(desc)}</div><div class="ntoc-list">${links}</div></div>`;
  }).join('');
  const { el, close } = openSheet(`<div class="sheet-head"><b>目录 · 刀与词</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="ntoc-sheet" id="novel-toc-sheet">${vols}</div>`);
  const list = $('#novel-toc-sheet', el);
  if (list) list.onclick = (event) => {
    const a = event.target.closest('[data-goto]');
    if (!a) return;
    close();
    const n = Number(String(a.dataset.goto).replace(/^ch/, ''));
    if (n) onPick(n);
  };
  return { el, close };
}

// 划选批注：桌面端鼠标划选连续片段（2–500 字，可跨段）浮出「写评论」按钮；
// 手机端长按先按语义句锚定，按住不放即可继续滑动逐字扩选（可跨段），
// 松手后选区两端各一根竖条拖柄可再微调，绕开浏览器原生选词菜单。
// 长文 / 年谱 / 小说 / 共建作品统一用 [data-pf-block] 锚定段落。
// 全局单例：进出错页面不会重复绑 document 监听或残留浮钮。
const MAX_SEL_CHARS = 500;
let pfSelState = null;
function bindTextSelection(myEpoch, onPick) {
  if (!pfSelState) {
    const bar = document.createElement('div');
    bar.className = 'pf-sel-popbar';
    bar.hidden = true;
    const pop = document.createElement('button');
    pop.className = 'pf-sel-pop';
    pop.type = 'button';
    pop.textContent = '✎ 写评论';
    bar.append(pop);
    document.body.appendChild(bar);
    // 手机端高亮用定位浮层逐块按行铺矩形，不往正文里插节点，反复增减也不会碰坏批注 / 诗句链接的渲染。
    const hlBox = document.createElement('div');
    hlBox.className = 'pf-sel-hls';
    hlBox.hidden = true;
    document.body.appendChild(hlBox);
    // 选区起止两端各一根可拖动竖条，左右拖动时逐字调整起止边界，可跨段。
    const handleBox = document.createElement('div');
    handleBox.className = 'pf-sel-handles';
    handleBox.hidden = true;
    const mkHandle = (side) => {
      const h = document.createElement('div');
      h.className = 'pf-sel-handle';
      h.dataset.side = side;
      h.setAttribute('role', 'slider');
      h.setAttribute('aria-label', side === 'left' ? '拖动调整选区起点' : '拖动调整选区终点');
      handleBox.appendChild(h);
      return h;
    };
    const handleL = mkHandle('left');
    const handleR = mkHandle('right');
    document.body.appendChild(handleBox);
    const state = {
      bar, pop, hlBox, handleBox, handleL, handleR, epoch: -1, draft: null, range: null, onPick: null,
      hold: null, holding: null, sel: null, drag: null, blocks: null, blockRects: null,
      charCache: new Map(), suppressClick: false, touchAt: 0,
    };
    const cancelHold = () => {
      if (state.hold) { clearTimeout(state.hold.timer); state.hold = null; }
    };
    const endDrag = () => {
      state.drag = null;
      document.body.classList.remove('pf-sel-dragging');
    };
    const resetGeo = () => {
      state.blockRects = null;
      state.charCache = new Map();
    };
    const clearHighlight = () => {
      state.sel = null;
      hlBox.hidden = true;
      hlBox.textContent = '';
      handleBox.hidden = true;
      state.holding = null;
      endDrag();
    };
    const hide = () => {
      cancelHold();
      state.holding = null;
      bar.hidden = true;
      state.draft = null;
      state.range = null;
      state.blocks = null;
      resetGeo();
      clearHighlight();
    };
    state.hide = hide;
    // 段落内可见文本节点（剔除渲染注入的上标数字），附带段内起始偏移。
    const textNodes = (p) => {
      const nodes = [];
      let offset = 0;
      const walk = (n) => {
        if (n.nodeType === 3) {
          nodes.push({ node: n, start: offset });
          offset += n.nodeValue.length;
          return;
        }
        if (n.nodeType === 1 && n.classList.contains('pf-annot-n')) return;
        for (const c of n.childNodes) walk(c);
      };
      walk(p);
      return nodes;
    };
    // 当前页全部可批注块（按 DOM 顺序，与后端 blocks 顺序同口径），选择开始时重建一次。
    const buildBlocks = () => {
      const list = [];
      for (const p of viewEl.querySelectorAll('[data-pf-block]')) {
        if (!viewEl.contains(p)) continue;
        const nodes = textNodes(p);
        const text = nodes.map((n) => n.node.nodeValue).join('');
        list.push({ el: p, key: p.dataset.pfBlock, nodes, text });
      }
      state.blocks = list;
      resetGeo();
      return list;
    };
    // 段内偏移 -> DOM 文本节点与节点内偏移。
    const pointOf = (block, off) => {
      if (!block.nodes.length) return null;
      let acc = 0;
      for (const { node } of block.nodes) {
        const len = node.nodeValue.length;
        if (off <= acc + len) return { node, offset: Math.max(0, off - acc) };
        acc += len;
      }
      const last = block.nodes[block.nodes.length - 1];
      return { node: last.node, offset: last.node.nodeValue.length };
    };
    const rangeInBlock = (block, s, e) => {
      const a = pointOf(block, s);
      const b = pointOf(block, e);
      if (!a || !b) return null;
      const r = document.createRange();
      try { r.setStart(a.node, a.offset); r.setEnd(b.node, b.offset); } catch (_) { return null; }
      return r;
    };
    const rangeAcross = (blocks, si, so, ei, eo) => {
      if (si === ei) return rangeInBlock(blocks[si], so, eo);
      const a = pointOf(blocks[si], so);
      const b = pointOf(blocks[ei], eo);
      if (!a || !b) return null;
      const r = document.createRange();
      try { r.setStart(a.node, a.offset); r.setEnd(b.node, b.offset); } catch (_) { return null; }
      return r;
    };
    // 跨段选中原文：起段后缀 + 中间段整段 + 末段前缀，段间以换行连接（空片段不占行），与后端同口径。
    const selQuote = (blocks, si, so, ei, eo) => {
      if (si === ei) return blocks[si].text.slice(so, eo);
      const parts = [blocks[si].text.slice(so)];
      for (let i = si + 1; i < ei; i++) parts.push(blocks[i].text);
      parts.push(blocks[ei].text.slice(0, eo));
      return parts.filter((t) => t).join('\n');
    };
    const placeHandle = (el, x, r) => {
      el.style.left = `${x}px`;
      el.style.top = `${r.top - 12}px`;
      el.style.height = `${Math.max(44, r.bottom - r.top + 24)}px`;
    };
    // 高亮用定位浮层逐块按行合并矩形，避免跨段时把段间标题/诗卡也涂上，也避免半透明叠加出条纹。
    const paintHighlight = () => {
      const sel = state.sel;
      if (!sel || !state.range) { hlBox.hidden = true; handleBox.hidden = true; return; }
      const blocks = sel.blocks;
      const rects = [];
      for (let i = sel.si; i <= sel.ei; i++) {
        const s = i === sel.si ? sel.so : 0;
        const e = i === sel.ei ? sel.eo : blocks[i].text.length;
        if (e <= s) continue;
        const r = rangeInBlock(blocks[i], s, e);
        if (!r) continue;
        const raw = Array.from(r.getClientRects())
          .filter((rc) => rc.width > 0.5 && rc.height > 0.5)
          .sort((a, b) => a.top - b.top || a.left - b.left);
        for (const rc of raw) {
          const last = rects[rects.length - 1];
          if (last && Math.abs(last.top - rc.top) < 3 && rc.left <= last.right + 1.5) {
            last.right = Math.max(last.right, rc.right);
            last.bottom = Math.max(last.bottom, rc.bottom);
          } else {
            rects.push({ left: rc.left, top: rc.top, right: rc.right, bottom: rc.bottom });
          }
        }
      }
      if (!rects.length) { hlBox.hidden = true; handleBox.hidden = true; return; }
      while (hlBox.children.length > rects.length) hlBox.lastChild.remove();
      rects.forEach((r, i) => {
        let d = hlBox.children[i];
        if (!d) {
          d = document.createElement('div');
          d.className = 'pf-hold-hl';
          hlBox.appendChild(d);
        }
        d.style.left = `${r.left}px`;
        d.style.top = `${r.top - 1}px`;
        d.style.width = `${r.right - r.left}px`;
        d.style.height = `${r.bottom - r.top + 2}px`;
      });
      hlBox.hidden = false;
      placeHandle(handleL, rects[0].left, rects[0]);
      placeHandle(handleR, rects[rects.length - 1].right, rects[rects.length - 1]);
      handleBox.hidden = false;
    };
    const place = () => {
      if (!state.range) return;
      paintHighlight();
      let rect = state.range.getBoundingClientRect();
      const firstHl = state.sel ? hlBox.children[0] : null;
      if (firstHl) {
        const fr = firstHl.getBoundingClientRect();
        if (fr.width || fr.height) rect = fr;
      }
      const bw = bar.offsetWidth || 160;
      const bh = bar.offsetHeight || 34;
      let top = rect.top - bh - 10;
      if (top < 4) top = Math.min(window.innerHeight - bh - 4, rect.bottom + 14);
      const left = rect.left + rect.width / 2 - bw / 2;
      bar.style.top = `${Math.max(4, top)}px`;
      bar.style.left = `${Math.max(8, Math.min(window.innerWidth - bw - 8, left))}px`;
    };
    // 触点落在段落的哪个字符位置；caretRangeFromPoint 不可用时按文本节点矩形就近回退。
    const offsetAt = (x, y, nodes) => {
      let node = null, off = 0;
      if (document.caretRangeFromPoint) {
        const cr = document.caretRangeFromPoint(x, y);
        if (cr) { node = cr.startContainer; off = cr.startOffset; }
      } else if (document.caretPositionFromPoint) {
        const cp = document.caretPositionFromPoint(x, y);
        if (cp) { node = cp.offsetNode; off = cp.offset; }
      }
      const hit = nodes.find((n) => n.node === node);
      if (hit) return hit.start + Math.min(off, node.nodeValue.length);
      let best = nodes[0] || null, bestDist = Infinity;
      for (const n of nodes) {
        const r = document.createRange();
        r.selectNodeContents(n.node);
        const rect = r.getBoundingClientRect();
        if (!rect.width && !rect.height) continue;
        const dx = Math.max(rect.left - x, 0, x - rect.right);
        const dy = Math.max(rect.top - y, 0, y - rect.bottom);
        if (dx + dy < bestDist) { bestDist = dx + dy; best = n; }
      }
      return best ? best.start : 0;
    };
    // 按句末标点（。！？；）切出完整语义句，返回段内 [start, end] 列表。
    const sentenceSpans = (text) => {
      const ends = /[。！？；!?;]/;
      const closer = /[」』”’"'）)]/;
      const spans = [];
      let s = 0;
      for (let i = 0; i < text.length; i++) {
        if (!ends.test(text[i])) continue;
        let e = i + 1;
        while (e < text.length && closer.test(text[e])) e++;
        spans.push([s, e]);
        s = e;
        i = e - 1;
      }
      if (s < text.length) spans.push([s, text.length]);
      return spans;
    };
    // 超长句（无标点长段）退回逗号分句并控在 MAX_SEL_CHARS 内，避免一次选中整屏。
    const trimToClause = (text, s, e, idx) => {
      if (e - s <= MAX_SEL_CHARS) return [s, e];
      let cs = s;
      for (let i = s + 1; i < e; i++) {
        if (!/[，,、]/.test(text[i])) continue;
        const ce = i + 1;
        if (idx < ce) return [cs, ce];
        cs = ce;
      }
      const c = Math.max(cs, Math.min(e - 1, idx - 40));
      return [c, Math.min(e, c + MAX_SEL_CHARS)];
    };
    const sentenceOf = (text, idx) => {
      const spans = sentenceSpans(text);
      for (const [s, e] of spans) {
        if (idx < e) return trimToClause(text, s, e, idx);
      }
      const last = spans[spans.length - 1] || [0, text.length];
      return trimToClause(text, last[0], last[1], idx);
    };
    const applySel = () => {
      const sel = state.sel;
      if (!sel) return false;
      const blocks = sel.blocks;
      const quote = selQuote(blocks, sel.si, sel.so, sel.ei, sel.eo);
      if (!quote.trim()) return false;
      const range = rangeAcross(blocks, sel.si, sel.so, sel.ei, sel.eo);
      if (!range) return false;
      state.range = range;
      state.draft = {
        block_key: blocks[sel.si].key,
        start: sel.so,
        end: sel.eo,
        end_block_key: sel.ei > sel.si ? blocks[sel.ei].key : '',
        quote,
      };
      bar.hidden = false;
      place();
      return true;
    };
    // 定位手势：按块矩形缓存 + 命中块字符矩形缓存找最近字符，支持跨段并兼容滚动/缩放后重建。
    const blockRects = () => {
      if (!state.blockRects) {
        state.blockRects = (state.sel ? state.sel.blocks : []).map((b) => {
          const rc = b.el.getBoundingClientRect();
          return { left: rc.left, top: rc.top, right: rc.right, bottom: rc.bottom };
        });
      }
      return state.blockRects;
    };
    const charCacheFor = (bi) => {
      if (state.charCache.has(bi)) return state.charCache.get(bi);
      const block = state.sel && state.sel.blocks[bi];
      const chars = [];
      if (block) {
        for (const { node, start: base } of block.nodes) {
          const text = node.nodeValue;
          for (let i = 0; i < text.length; i++) {
            const r = document.createRange();
            r.setStart(node, i);
            r.setEnd(node, i + 1);
            const rc = r.getBoundingClientRect();
            if (rc.width < 0.5 || rc.height < 0.5) continue;
            chars.push({ left: rc.left, right: rc.right, top: rc.top, bottom: rc.bottom, ci: base + i });
          }
        }
      }
      state.charCache.set(bi, chars);
      return chars;
    };
    const locateChar = (x, y) => {
      const sel = state.sel;
      if (!sel) return null;
      const rects = blockRects();
      let bestBi = -1, bestDy = Infinity, bestDx = Infinity;
      for (let i = 0; i < rects.length; i++) {
        const r = rects[i];
        if (r.right - r.left <= 0 && r.bottom - r.top <= 0) continue;
        const dy = y < r.top ? r.top - y : (y > r.bottom ? y - r.bottom : 0);
        const dx = x < r.left ? r.left - x : (x > r.right ? x - r.right : 0);
        if (dy < bestDy - 0.5 || (Math.abs(dy - bestDy) <= 0.5 && dx < bestDx)) {
          bestDy = dy;
          bestDx = dx;
          bestBi = i;
        }
      }
      if (bestBi < 0) return null;
      const chars = charCacheFor(bestBi);
      if (!chars.length) return { bi: bestBi, ci: -1 };
      let best = chars[0], bestD = Infinity;
      for (const c of chars) {
        const dx = x < c.left ? c.left - x : (x > c.right ? x - c.right : 0);
        const dy = y < c.top ? c.top - y : (y > c.bottom ? y - c.bottom : 0);
        const d = dx + dy * 2.5;
        if (d < bestD) { bestD = d; best = c; }
      }
      return { bi: bestBi, ci: best.ci };
    };
    const posLt = (ai, ao, bi, bo) => (ai !== bi ? ai < bi : ao < bo);
    const pickDragSide = (event, fallback) => {
      // 选区很短时两根竖条靠得近，按按下点离哪根竖条的中心更近来决定拖哪一端。
      const cl = handleL.getBoundingClientRect();
      const cr = handleR.getBoundingClientRect();
      const dl = Math.abs(event.clientX - (cl.left + cl.width / 2));
      const dr = Math.abs(event.clientX - (cr.left + cr.width / 2));
      if (Math.abs(dl - dr) < 0.5) return fallback;
      return dl < dr ? 'left' : 'right';
    };
    const beginDrag = (side, event) => {
      if (!state.sel) return;
      resetGeo();
      state.drag = { side, warned: false };
      document.body.classList.add('pf-sel-dragging');
      try { (side === 'left' ? handleL : handleR).setPointerCapture(event.pointerId); } catch (_) {}
      if (navigator.vibrate) navigator.vibrate(6);
    };
    const startDrag = (side) => (event) => {
      if (!state.sel) return;
      event.preventDefault();
      event.stopPropagation();
      beginDrag(pickDragSide(event, side), event);
    };
    const onDragMove = (event) => {
      const drag = state.drag;
      const sel = state.sel;
      if (!drag || !sel) return;
      if (event.cancelable) event.preventDefault();
      const hit = locateChar(event.clientX, event.clientY);
      if (!hit || hit.ci < 0) return;
      const blocks = sel.blocks;
      let si = sel.si, so = sel.so, ei = sel.ei, eo = sel.eo;
      if (drag.side === 'left') {
        let ni = hit.bi, no = hit.ci;
        if (!posLt(ni, no, ei, eo)) { ni = ei; no = Math.max(0, eo - 1); }
        si = ni; so = no;
      } else {
        let ni = hit.bi, no = Math.min(hit.ci + 1, blocks[hit.bi].text.length);
        if (!posLt(si, so, ni, no)) { ni = si; no = Math.min(blocks[si].text.length, so + 1); }
        ei = ni; eo = no;
      }
      if (si === sel.si && so === sel.so && ei === sel.ei && eo === sel.eo) return;
      const quote = selQuote(blocks, si, so, ei, eo);
      if (quote.length > MAX_SEL_CHARS) {
        if (!drag.warned) { toast(`一次最多选 ${MAX_SEL_CHARS} 字`); drag.warned = true; }
        return;
      }
      sel.si = si; sel.so = so; sel.ei = ei; sel.eo = eo;
      applySel();
    };
    const onDragEnd = () => {
      if (state.drag) endDrag();
    };
    const nearHandle = (x, y) => {
      if (handleBox.hidden || !state.sel) return false;
      for (const h of [handleL, handleR]) {
        const r = h.getBoundingClientRect();
        if (r.width <= 0 && r.height <= 0) continue;
        if (x >= r.left - 8 && x <= r.right + 8 && y >= r.top - 10 && y <= r.bottom + 10) return true;
      }
      return false;
    };
    // 长按触发：按语义句初选，按住不放继续滑可立即进入逐字扩选（见 state.holding）。
    const fireHold = (p, x, y) => {
      if (epoch !== state.epoch) return;
      const blocks = buildBlocks();
      const bi = blocks.findIndex((b) => b.el === p);
      if (bi < 0) return;
      const block = blocks[bi];
      const text = block.text;
      if (text.length < 2) return;
      const off = Math.min(Math.max(offsetAt(x, y, block.nodes), 0), text.length - 1);
      const spans = sentenceSpans(text);
      let anchorSpan = spans.findIndex(([s, e]) => off < e);
      if (anchorSpan < 0) anchorSpan = Math.max(0, spans.length - 1);
      const [s, e] = sentenceOf(text, off);
      if (!text.slice(s, e).trim()) return;
      clearHighlight();
      state.sel = {
        blocks, si: bi, so: s, ei: bi, eo: e,
        anchorBi: bi, anchorCi: off, anchorSpan: [s, e],
      };
      applySel();
      state.suppressClick = true;
      if (navigator.vibrate) navigator.vibrate(10);
    };
    // 长按后不抬手直接滑动：固定句首/句末为另一端，手指滑到哪一句/哪个字就选到哪（可跨段）。
    const updateHoldDrag = (x, y) => {
      const hold = state.holding;
      const sel = state.sel;
      if (!hold || !sel) return;
      const hit = locateChar(x, y);
      if (!hit || hit.ci < 0) return;
      const blocks = sel.blocks;
      const cmp = hit.bi !== hold.anchorBi ? hit.bi - hold.anchorBi : hit.ci - hold.anchorCi;
      if (!hold.dir) {
        if (!cmp) return;
        hold.dir = cmp > 0 ? 1 : -1;
      }
      let si, so, ei, eo;
      if (hold.dir > 0) {
        si = hold.anchorBi; so = hold.span[0];
        ei = hit.bi; eo = hit.ci + 1;
        if (ei < si || (ei === si && eo <= so)) {
          ei = si; eo = Math.min(blocks[si].text.length, so + 1);
        }
      } else {
        si = hit.bi; so = hit.ci;
        ei = hold.anchorBi; eo = hold.span[1];
        if (si > ei || (si === ei && so >= eo)) {
          si = ei; so = Math.max(0, eo - 1);
        }
      }
      if (si === sel.si && so === sel.so && ei === sel.ei && eo === sel.eo) return;
      const quote = selQuote(blocks, si, so, ei, eo);
      if (quote.length > MAX_SEL_CHARS) {
        if (!hold.warned) { toast(`一次最多选 ${MAX_SEL_CHARS} 字`); hold.warned = true; }
        return;
      }
      sel.si = si; sel.so = so; sel.ei = ei; sel.eo = eo;
      applySel();
    };
    for (const [h, side] of [[handleL, 'left'], [handleR, 'right']]) {
      h.addEventListener('pointerdown', startDrag(side));
      h.addEventListener('pointermove', onDragMove);
      h.addEventListener('pointerup', onDragEnd);
      h.addEventListener('pointercancel', onDragEnd);
      h.addEventListener('touchmove', (e) => { if (state.drag && e.cancelable) e.preventDefault(); }, { passive: false });
    }
    // 指针捕获丢失时的兜底：document 级仍能继续拖动与收尾。
    document.addEventListener('pointermove', (e) => {
      if (!state.drag) return;
      if (handleBox.contains(e.target)) return;
      onDragMove(e);
    });
    document.addEventListener('pointerup', () => { if (state.drag) endDrag(); });
    document.addEventListener('pointercancel', () => { if (state.drag) endDrag(); });
    // 滚动 / 缩放后屏幕坐标失效，清掉几何缓存再重绘。
    document.addEventListener('scroll', () => {
      resetGeo();
      if (state.range) place();
    }, true);
    // 只有明确点在选区与拖柄之外才收起；拖柄附近有容差，避免擦边就清掉整段选区。
    document.addEventListener('pointerdown', (e) => {
      if (state.drag || state.holding) return;
      if (bar.contains(e.target) || handleBox.contains(e.target)) return;
      if (state.sel && nearHandle(e.clientX, e.clientY)) {
        e.preventDefault();
        beginDrag(pickDragSide(e, 'left'), e);
        return;
      }
      hide();
    }, true);
    document.addEventListener('click', (e) => {
      if (state.suppressClick && !bar.contains(e.target)) {
        e.preventDefault();
        e.stopPropagation();
        state.suppressClick = false;
      }
    }, true);
    // 手机端长按只要落在正文里，就由自建手势接管，禁止系统原生选择菜单。
    document.addEventListener('contextmenu', (e) => {
      if (epoch === state.epoch && e.target.closest('[data-pf-block]')) e.preventDefault();
    });
    document.addEventListener('touchstart', (e) => {
      if (epoch !== state.epoch) return;
      state.touchAt = Date.now();
      if (bar.contains(e.target) || handleBox.contains(e.target)) return;
      if (state.drag || state.holding) return;
      if (e.touches.length === 1 && state.sel && nearHandle(e.touches[0].clientX, e.touches[0].clientY)) return;
      state.suppressClick = false;
      hide();
      if (e.touches.length !== 1) return;
      const t = e.touches[0];
      const p = e.target.closest('[data-pf-block]');
      if (!p || !viewEl.contains(p)) return;
      const hold = { x: t.clientX, y: t.clientY, p, timer: null };
      state.hold = hold;
      hold.timer = setTimeout(() => {
        if (state.hold !== hold) return;
        state.hold = null;
        fireHold(hold.p, hold.x, hold.y);
        if (state.sel) {
          state.holding = {
            anchorBi: state.sel.anchorBi,
            anchorCi: state.sel.anchorCi,
            span: state.sel.anchorSpan,
            dir: 0,
            warned: false,
          };
        }
      }, 480);
    }, { passive: true });
    document.addEventListener('touchmove', (e) => {
      if (state.holding) {
        if (!e.touches.length || !state.sel) { state.holding = null; return; }
        if (e.cancelable) e.preventDefault();
        updateHoldDrag(e.touches[0].clientX, e.touches[0].clientY);
        return;
      }
      if (!state.hold || !e.touches.length) return;
      const t = e.touches[0];
      if (Math.hypot(t.clientX - state.hold.x, t.clientY - state.hold.y) > 10) cancelHold();
    }, { passive: false });
    const onTouchEnd = () => {
      state.touchAt = Date.now();
      cancelHold();
      state.holding = null;
    };
    document.addEventListener('touchend', onTouchEnd, { passive: true });
    document.addEventListener('touchcancel', onTouchEnd, { passive: true });
    const onSelect = () => {
      if (epoch !== state.epoch) { hide(); return; }
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || sel.rangeCount !== 1) { hide(); return; }
      const range = sel.getRangeAt(0);
      const startEl = range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement;
      const endEl = range.endContainer.nodeType === 1 ? range.endContainer : range.endContainer.parentElement;
      const pStart = startEl && startEl.closest('[data-pf-block]');
      const pEnd = endEl && endEl.closest('[data-pf-block]');
      if (!pStart || !pEnd || !viewEl.contains(pStart) || !viewEl.contains(pEnd)) { hide(); return; }
      const host = range.commonAncestorContainer.parentElement;
      if (host && host.closest('[data-verse-id], [data-profile-person]')) { hide(); return; }
      const blocks = buildBlocks();
      const si = blocks.findIndex((b) => b.el === pStart);
      const ei = blocks.findIndex((b) => b.el === pEnd);
      if (si < 0 || ei < 0 || si > ei) { hide(); return; }
      // 上标数字（.pf-annot-n）是渲染注入的，不属于正文显示文本：划选跨过它时要剔除。
      const visibleText = (frag) => {
        frag.querySelectorAll('.pf-annot-n').forEach((n) => n.remove());
        return frag.textContent;
      };
      const offsetIn = (blockEl, container, offset) => {
        const pre = document.createRange();
        pre.selectNodeContents(blockEl);
        pre.setEnd(container, offset);
        return visibleText(pre.cloneContents()).length;
      };
      const so = offsetIn(pStart, range.startContainer, range.startOffset);
      const eo = offsetIn(pEnd, range.endContainer, range.endOffset);
      if (si === ei && so >= eo) { hide(); return; }
      const quote = selQuote(blocks, si, so, ei, eo);
      if (!quote.trim() || quote.length < 2 || quote.length > MAX_SEL_CHARS) { hide(); return; }
      clearHighlight();
      state.blocks = blocks;
      state.draft = {
        block_key: blocks[si].key,
        start: so,
        end: eo,
        end_block_key: si === ei ? '' : blocks[ei].key,
        quote,
      };
      state.range = range.cloneRange();
      bar.hidden = false;
      place();
    };
    // 触摸抬起后浏览器会补发模拟 mouseup / click，不能把刚长按出来的选区当成桌面划选给清掉。
    document.addEventListener('mouseup', (e) => {
      if (bar.contains(e.target) || handleBox.contains(e.target)) return;
      if (Date.now() - state.touchAt < 800) return;
      onSelect();
    });
    pop.onclick = () => {
      const d = state.draft;
      state.suppressClick = false;
      hide();
      window.getSelection().removeAllRanges();
      if (d && state.onPick) state.onPick(d);
    };
    pfSelState = state;
  }
  pfSelState.epoch = myEpoch;
  pfSelState.onPick = onPick;
  pfSelState.hide();
}

// 长文 / 共建作品共用同一套划选监听，只换提交后的打开回调。
function bindProfileSelection(author, myEpoch) {
  bindTextSelection(myEpoch, (draft) => openProfileNoteSheet({
    author, draft, onDone: () => renderProfile(author, myEpoch),
  }));
}

function bindWorkSelection(workId, myEpoch) {
  bindTextSelection(myEpoch, (draft) => openWorkNoteSheet({
    workId, draft, onDone: () => renderWork(workId, myEpoch),
  }));
}

// 静态素材（年谱 / 小说）的可见文本节点，跳过渲染注入的上标数字，附带段内起始偏移。
function materialTextNodes(p) {
  const nodes = [];
  let offset = 0;
  const walk = (n) => {
    if (n.nodeType === 3) {
      nodes.push({ node: n, start: offset });
      offset += n.nodeValue.length;
      return;
    }
    if (n.nodeType === 1 && n.classList.contains('pf-annot-n')) return;
    for (const c of n.childNodes) walk(c);
  };
  walk(p);
  return nodes;
}

function materialRangeFor(nodes, s, e) {
  const r = document.createRange();
  let started = false;
  for (const { node, start } of nodes) {
    const end = start + node.nodeValue.length;
    if (end <= s || start >= e) continue;
    const a = Math.max(0, s - start), b = Math.min(node.nodeValue.length, e - start);
    if (!started) { r.setStart(node, a); started = true; }
    r.setEnd(node, b);
  }
  return started ? r : null;
}

// 给静态素材 HTML 的 <p> 赋稳定块键（与服务端 blocks 顺序严格对应），并就地渲染
// 与长文/共建作品一致的批注虚线与上标数字；文本不一致就跳过，绝不锚错段落。
// 返回下一个可用的块序号，供小说分批追加章节时继续编号。
function annotateMaterialBlocks(root, blocks, anchors, startIndex = 0) {
  const byBlock = new Map();
  expandAnchorSegments(anchors || [], Object.keys(blocks), (k) => (blocks[k] || '').length)
    .forEach((a) => {
      if (!byBlock.has(a.block_key)) byBlock.set(a.block_key, []);
      byBlock.get(a.block_key).push(a);
    });
  let cursor = startIndex;
  for (const p of root.querySelectorAll('p')) {
    if (p.dataset.pfBlock) continue;
    const key = `b${cursor}`;
    cursor += 1;
    if (blocks[key] === undefined || p.textContent !== blocks[key]) continue;
    p.dataset.pfBlock = key;
    const list = byBlock.get(key) || [];
    if (!list.length) continue;
    const full = materialTextNodes(p).map((n) => n.node.nodeValue).join('');
    const valid = list.filter((a) => a.start >= 0 && a.end <= full.length && a.end > a.start);
    // 倒序包裹：先处理靠后的锚点，确保靠前锚点的字符偏移不受影响。
    for (const a of valid.sort((x, y) => y.start - x.start)) {
      const range = materialRangeFor(materialTextNodes(p), a.start, a.end);
      if (!range) continue;
      const span = document.createElement('span');
      span.className = 'pf-annot';
      span.dataset.annKey = a.anchor_key;
      span.title = '点开看评论';
      try {
        range.surroundContents(span);
      } catch (_) {
        const frag = range.extractContents();
        span.appendChild(frag);
        range.insertNode(span);
      }
      if (a.sup === false) continue;
      const sup = document.createElement('sup');
      sup.className = 'pf-annot-n';
      sup.dataset.annKey = a.anchor_key;
      sup.title = `${a.count} 条评论`;
      sup.textContent = String(a.count);
      span.insertAdjacentElement('afterend', sup);
    }
  }
  return cursor;
}

// 刷新批注前先拆掉旧的包裹与上标，恢复成纯 <p>，避免重复包裹与块键漂移。
function unannotateMaterialBlocks(root) {
  for (const span of Array.from(root.querySelectorAll('.pf-annot'))) {
    const parent = span.parentNode;
    if (!parent) continue;
    while (span.firstChild) parent.insertBefore(span.firstChild, span);
    span.remove();
  }
  root.querySelectorAll('.pf-annot-n').forEach((n) => n.remove());
  root.querySelectorAll('[data-pf-block]').forEach((p) => { delete p.dataset.pfBlock; });
}

// 共建评论弹层：长文、年谱、小说与上传作品通用；看评论、划线写新评论、编辑自己的、相互回复、回复可再回复。
// scope: 'profile'（策展长文）| 'work'（用户上传的共建作品）| 'material'（年谱/小说等静态素材）。
async function openAnnotationSheet({
  scope = 'profile', targetId, anchorKey = '', draft = null, onDone, focusNoteId = '', all = false,
} = {}) {
  // 新写评论必须登录；记住来源，登录成功后自动回到原页打开批注弹层。
  if (!session.token && !anchorKey && !all) {
    stashPendingWrite({ type: 'annotation', scope, targetId });
    toast('登录后才能写评论');
    navigate('/me?from=write');
    return;
  }
  const allUrl = scope === 'profile'
    ? `/profiles/${encodeURIComponent(targetId)}/notes/all`
    : scope === 'material'
      ? `/materials/${encodeURIComponent(targetId)}/notes/all`
      : `/works/${encodeURIComponent(targetId)}/notes/all`;
  const composeHtml = session.token
    ? `<div class="pn-replybar" data-pn-replybar hidden>
        <span data-pn-reply-label></span>
        <button type="button" class="pn-reply-cancel" data-pn-reply-cancel>取消回复</button>
      </div>
      <div class="pn-compose"${all ? ' data-pn-compose hidden' : ''}>
        <textarea data-pn-note maxlength="1000" placeholder="写下你的想法，或补一条史料…"></textarea>
        ${detectBoxHtml()}
        <button class="btn" type="button" data-pn-submit>留下一句</button>
      </div>`
    : `<div class="pn-compose pn-login"><button class="btn" type="button" data-pn-login>${all ? '登录后参与回复' : '登录后写下评论'}</button></div>`;
  const { el, close } = openSheet(`${all
    ? '<div class="sheet-head"><b>本文全部评论</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>'
    : '<div class="pn-top"><button class="sheet-x" data-close aria-label="关闭">×</button></div>'}
    <div class="pn-body${all ? ' wan-body' : ''}">${loading('读取评论…')}</div>
    ${composeHtml}`);
  const body = $('.pn-body', el);
  const noteEl = $('[data-pn-note]', el);
  const submitBtn = $('[data-pn-submit]', el);
  const replyBar = $('[data-pn-replybar]', el);
  const replyLabel = $('[data-pn-reply-label]', el);
  const loginBtn = $('[data-pn-login]', el);
  let currentKey = anchorKey;
  let currentAnchor = draft;
  let replyTo = null;
  let editingId = '';
  let editDetect = null;
  let itemsCache = [];
  let groupsCache = [];
  let totalCache = 0;
  let pendingFocus = focusNoteId;
  // 与站外写作弹层共用停笔识别 / 线索预览 / 手动关联
  const detect = noteEl ? bindDetectBox({ el, noteEl }) : null;
  const composeEl = $('[data-pn-compose]', el);
  const findItem = (id) => itemsCache.find((x) => x.id === id)
    || groupsCache.flatMap((g) => g.items).find((x) => x.id === id);

  const baseUrl = () => scope === 'profile'
    ? `/profiles/${encodeURIComponent(targetId)}/notes`
    : scope === 'material'
      ? `/materials/${encodeURIComponent(targetId)}/notes`
      : `/works/${encodeURIComponent(targetId)}/notes`;
  const detailUrl = () => `${baseUrl()}/${encodeURIComponent(currentKey)}`;
  const createUrl = () => baseUrl();
  const itemUrl = (id) => `${baseUrl()}/${encodeURIComponent(id)}`;

  function clearReply() {
    replyTo = null;
    if (replyBar) replyBar.hidden = true;
    if (replyLabel) replyLabel.textContent = '';
    if (submitBtn) submitBtn.textContent = '留下一句';
    if (noteEl) noteEl.placeholder = '写下你的想法，或补一条史料…';
    if (composeEl && all) composeEl.hidden = true;
  }

  function setReply(item) {
    if (!session.token) { toast('登录后才能回复'); navigate('/me'); return; }
    replyTo = item;
    if (composeEl) composeEl.hidden = false;
    if (replyBar) replyBar.hidden = false;
    if (replyLabel) replyLabel.textContent = `正在回复 @${(item.author && item.author.nickname) || '匿名'}`;
    if (submitBtn) submitBtn.textContent = '发送回复';
    if (noteEl) {
      noteEl.placeholder = `回复 @${(item.author && item.author.nickname) || '匿名'}…`;
      noteEl.focus();
    }
  }

  function itemHtml(it, depth = 0) {
    const mine = Boolean(it.mine);
    const editing = editingId === it.id;
    const menu = [];
    if (session.token) {
      menu.push(commentMenuBtn('reply', '回复', it.id));
      if (mine) {
        menu.push(commentMenuBtn('edit', '编辑', it.id));
        menu.push(commentMenuBtn('delete', '删除', it.id, true));
      }
    }
    const extra = (it.reply_to
        ? `<div class="pn-reply-to">回复 @${disp(it.reply_to.nickname || '匿名')}</div>` : '')
      + (it.edited ? '<div class="cmt-edited">已编辑</div>' : '')
      + (editing ? `<div class="pn-edit" data-pn-edit-box="${esc(it.id)}">
            <textarea data-pn-edit-text="${esc(it.id)}" maxlength="1000">${esc(it.content || '')}</textarea>
            ${detectBoxHtml()}
            <div class="pn-edit-acts">
              <button type="button" class="btn pn-edit-save" data-pn-edit-save="${esc(it.id)}">保存</button>
              <button type="button" class="pn-act" data-pn-edit-cancel>取消</button>
            </div>
          </div>` : '');

    return commentCard(it, {
      cls: depth ? 'pn-reply' : 'pn-item',
      attrs: `data-pn-item="${esc(it.id)}"`,
      extra,
      menu: editing ? [] : menu,
    });
  }

  function renderItems(items) {
    const byId = new Map(items.map((it) => [it.id, it]));
    const rootOf = (it) => {
      let cur = it;
      const seen = new Set();
      while (cur.parent_id && byId.has(cur.parent_id) && !seen.has(cur.parent_id)) {
        seen.add(cur.parent_id);
        cur = byId.get(cur.parent_id);
      }
      return cur.id;
    };
    const roots = [];
    const children = new Map();
    for (const it of items) {
      if (!it.parent_id || !byId.has(it.parent_id)) { roots.push(it); continue; }
      const rootId = rootOf(it);
      if (!children.has(rootId)) children.set(rootId, []);
      children.get(rootId).push(it);
    }
    if (!roots.length) return '';
    return roots.map((root) => {
      const kids = (children.get(root.id) || []).sort((a, b) =>
        String(a.created_at || '').localeCompare(String(b.created_at || '')));
      return `${itemHtml(root)}${kids.length
        ? `<div class="pn-replies">${kids.map((k) => itemHtml(k, 1)).join('')}</div>` : ''}`;
    }).join('');
  }

  function renderBody() {
    if (all) {
      body.innerHTML = groupsCache.length
        ? `<div class="wan-meta">${totalCache} 条评论 · ${groupsCache.length} 处划线</div>`
          + groupsCache.map((g) => `<section class="wan-group">
            <div class="wan-quote" data-wan-jump="${esc(g.anchor_key)}" data-wan-block="${esc(g.block_key)}" role="button" tabindex="0">
              <span class="wan-quote-txt">「${disp(String(g.quote || '').replace(/\s*\n+\s*/g, ' '))}」<button type="button" class="wan-jump" data-wan-jump="${esc(g.anchor_key)}" data-wan-block="${esc(g.block_key)}" title="跳到正文">定位正文 ›</button></span>
            </div>
            ${renderItems(g.items)}
          </section>`).join('')
        : `<div class="empty">本文还没有评论，划选任意一句写下第一句吧</div>`;
      return;
    }
    body.innerHTML = renderItems(itemsCache);
  }

  function focusPendingNote() {
    if (!pendingFocus) return;
    const target = $(`[data-pn-item="${CSS.escape(pendingFocus)}"]`, body);
    pendingFocus = '';
    if (!target) return;
    target.classList.add('cmt-focus');
    requestAnimationFrame(() => target.scrollIntoView({ block: 'center', behavior: 'smooth' }));
  }

  async function load(keepEditing = false) {
    if (!keepEditing) editingId = '';
    try {
      if (all) {
        const data = await api(allUrl);
        groupsCache = data.groups || [];
        totalCache = data.total || 0;
        itemsCache = groupsCache.flatMap((g) => g.items || []);
      } else {
        const data = currentKey ? await api(detailUrl()) : null;
        const anchor = data ? data.anchor : currentAnchor;
        itemsCache = data ? (data.items || []) : [];
        currentAnchor = anchor;
      }
      renderBody();
      focusPendingNote();
    } catch (error) {
      if (error && error.status === 404) { close(); return; }
      body.innerHTML = errorView(error.message);
    }
  }

  async function submit() {
    if (!session.token) { toast('登录后才能评论'); navigate('/me'); return; }
    if (all && !replyTo) { toast('请先点某条评论的「回复」'); return; }
    const content = noteEl.value.trim();
    if (!content) { toast(replyTo ? '先写点回复内容' : '先写点什么'); return; }
    if (!replyTo && !currentAnchor) { toast('没有选中句子'); return; }
    submitBtn.disabled = true;
    try {
      const links = detect ? detect.links() : undefined;
      if (replyTo) {
        await api(`${itemUrl(replyTo.id)}/replies`, {
          method: 'POST', body: { content, verse_links: links },
        });
      } else {
        const saved = await api(createUrl(), {
          method: 'POST',
          body: {
            block_key: currentAnchor.block_key,
            start: currentAnchor.start,
            end: currentAnchor.end,
            end_block_key: currentAnchor.end_block_key || '',
            quote: currentAnchor.quote,
            content,
            verse_links: links,
          },
        });
        currentKey = saved.anchor_key;
      }
      noteEl.value = '';
      if (detect) detect.clear();
      clearReply();
      await load();
      if (onDone) onDone();
    } catch (error) {
      toast(error.message || '提交失败');
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  }

  if (submitBtn) submitBtn.onclick = submit;
  if (loginBtn) loginBtn.onclick = () => { close(); navigate('/me'); };
  const cancelReply = $('[data-pn-reply-cancel]', el);
  if (cancelReply) cancelReply.onclick = clearReply;

  bindCommentMenu(body, async (act, id, card, event) => {
    const editCancel = event.target.closest('[data-pn-edit-cancel]');
    if (editCancel) {
      editingId = '';
      editDetect = null;
      renderBody();
      return;
    }
    const saveBtn = event.target.closest('[data-pn-edit-save]');
    if (saveBtn) {
      const editId = saveBtn.dataset.pnEditSave;
      const box = $(`[data-pn-edit-box="${CSS.escape(editId)}"]`, body);
      const ta = box && $('textarea', box);
      const content = ta ? ta.value.trim() : '';
      if (!content) { toast('评论不能为空'); return; }
      saveBtn.disabled = true;
      try {
        await api(itemUrl(editId), {
          method: 'PATCH',
          body: { content, verse_links: editDetect ? editDetect.links() : undefined },
        });
        editingId = '';
        editDetect = null;
        toast('已保存修改');
        await load();
        if (onDone) onDone();
      } catch (error) {
        toast(error.message || '保存失败');
        saveBtn.disabled = false;
      }
      return;
    }
    if (act === 'reply') {
      const it = findItem(id);
      if (it) setReply(it);
      return;
    }
    if (act === 'edit') {
      const it = findItem(id);
      editingId = id;
      renderBody();
      const box = $(`[data-pn-edit-box="${CSS.escape(id)}"]`, body);
      const ta = box && $('textarea', box);
      if (ta) {
        editDetect = bindDetectBox({ el: box, noteEl: ta, links: (it && it.verse_links) || [] });
        if (it && Array.isArray(it.clues) && it.clues.length) {
          editDetect.renderCluePreview(it.clues);
        }
        ta.focus();
        ta.setSelectionRange(ta.value.length, ta.value.length);
      }
      return;
    }
    if (act === 'delete') {
      const lastOne = itemsCache.length <= 1;
      try {
        await api(itemUrl(id), { method: 'DELETE' });
        if (lastOne) { toast('已删除评论'); close(); if (onDone) onDone(); return; }
        toast('已删除评论');
        await load();
        if (onDone) onDone();
      } catch (error) {
        toast(error.message || '删除失败');
      }
    }
  });
  if (all) {
    const jumpToBody = (event) => {
      if (event.target.closest('.cmt')) return;
      const jump = event.target.closest('[data-wan-jump]');
      if (!jump) return;
      close();
      focusNoteAnchor(jump.dataset.wanJump, jump.dataset.wanBlock);
    };
    body.addEventListener('click', jumpToBody);
    body.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') jumpToBody(event);
    });
  }
  await load();
}

function openProfileNoteSheet(args = {}) {
  return openAnnotationSheet({
    ...args, scope: 'profile', targetId: args.author,
  });
}

function openWorkNoteSheet(args = {}) {
  return openAnnotationSheet({
    ...args, scope: 'work', targetId: args.workId,
  });
}

// 跳回正文中的具体划线位置：关掉弹层、按需补齐小说未展开章节、滚动并短暂高亮。
// 评论卡深链进入时用 instant 直接落到划线处；「全部评论」里点选保持平滑滚动。
async function focusNoteAnchor(anchorKey, blockKey, options = {}) {
  document.querySelectorAll('.sheet-overlay').forEach((el) => el.remove());
  const find = () => viewEl.querySelector(`.pf-annot[data-ann-key="${CSS.escape(anchorKey)}"]`)
    || viewEl.querySelector(`[data-ann-key="${CSS.escape(anchorKey)}"]`)
    || (blockKey ? viewEl.querySelector(`[data-pf-block="${CSS.escape(blockKey)}"]`) : null);
  let target = find();
  if (!target && novelEnsureAnchor) target = await novelEnsureAnchor(anchorKey);
  if (!target && novelFillAll) {
    await novelFillAll();
    target = find();
  }
  if (!target) return false;
  if (options.instant) target.scrollIntoView({ behavior: 'instant', block: 'center' });
  else target.scrollIntoView({ behavior: 'smooth', block: 'center' });
  target.classList.remove('pf-annot-focus');
  void target.offsetWidth;
  target.classList.add('pf-annot-focus');
  setTimeout(() => target.classList.remove('pf-annot-focus'), options.hold || 2600);
  return true;
}

function openMaterialNoteSheet(args = {}) {
  return openAnnotationSheet({
    ...args, scope: 'material', targetId: args.materialKey,
  });
}

// 首页轮播「跳回原文段落」深链：支持 ?b=<block_key>（小说附 &ch=<章号>），平滑滚动到该段并高亮。
// 定位后把 b/ch 从地址栏抹掉（replaceState 不触发重路由），避免页内评论刷新再次跳走。
async function focusBlockDeepLink(myEpoch) {
  const { path, query } = parseHash();
  const blockKey = query.get('b') || '';
  if (!blockKey) return;
  const ch = Number(query.get('ch')) || 0;
  const find = () => viewEl.querySelector(`[data-pf-block="${CSS.escape(blockKey)}"]`);
  let target = find();
  if (!target && novelFillTo) {
    await novelFillTo(ch || 40);
    target = find();
  }
  if (!target && novelFillAll) {
    await novelFillAll();
    target = find();
  }
  if (epoch !== myEpoch) return;
  const nextQuery = new URLSearchParams(query);
  nextQuery.delete('b');
  nextQuery.delete('ch');
  const qs = nextQuery.toString();
  history.replaceState(null, '', `#${path}${qs ? `?${qs}` : ''}`);
  if (!target) return;
  setTimeout(() => {
    if (!target.isConnected) return;
    target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    target.classList.remove('pf-annot-focus');
    void target.offsetWidth;
    target.classList.add('pf-annot-focus');
    setTimeout(() => target.classList.remove('pf-annot-focus'), 3000);
  }, 80);
}

// 共读弹层：按 poem_id 聚合所有公共树上对同一首词/诗的读者解读，读者可直接看、直接接一句。
// 正文保持策展不动，评论走现有写作内核（因诗写，自动以该词为根建公共树，落进共读池）。
async function openReadingsSheet({ poemId, source, author, verse, onDone } = {}) {
  const { el, close } = openSheet(`<div class="sheet-head"><b>共读 · ${disp(source || '这首诗词')}</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="rd-body">${loading('读取共读…')}</div>
    <button class="btn rd-write" data-rd-write>我也写一句</button>`);
  const body = $('.rd-body', el);
  const writeBtn = $('[data-rd-write]', el);

  async function load() {
    try {
      const data = await api(`/readings?poem_id=${encodeURIComponent(poemId)}`, { token: '' });
      const items = data.items || [];
      body.innerHTML = `<div class="rd-meta">${data.participants || 0} 人共读 · ${data.total || 0} 条解读</div>`
        + (items.length
          ? items.map((it) => commentCard(it, {
              cls: 'rd-item',
              extra: it.source === 'profile'
                ? `<div class="rd-anchor">来自${disp(source || '长文')}的一句：「${disp(it.anchor && it.anchor.content)}」</div>`
                : `${it.anchor && it.anchor.content
                    ? `<div class="rd-anchor poem-look" data-verse-id="${esc(it.anchor.verse_id)}" data-focus="${esc(it.anchor.content)}" title="点开看全诗">${disp(it.anchor.content)}</div>`
                    : ''}
                  <button class="rd-tree" data-rd-tree="${esc(it.tree_id)}">看整棵树 ›</button>`,
            })).join('')
          : `<div class="empty">还没有人共读${disp(source || '这首')}，来写下第一句吧</div>`);
    } catch (error) {
      body.innerHTML = errorView(error.message);
    }
  }

  writeBtn.onclick = () => {
    close();
    // 写评论前先看完整诗文与评论，由全诗弹层里的「写评论」进入写作。
    openPoemSheet({
      verseId: (verse && verse.verse_id) || '',
      q: (verse && verse.content) || source || '',
      focus: (verse && verse.content) || '',
      onDone: () => { if (onDone) onDone(); },
    });
  };
  body.onclick = (event) => {
    const t = event.target.closest('[data-rd-tree]');
    if (t) { close(); navigate(`/tree/${encodeURIComponent(t.dataset.rdTree)}`); }
  };
  await load();
}

function openSubscriptionSheet(onDone) {
  if (!session.token) {
    toast('登录后才能订阅');
    navigate('/me');
    return;
  }
  const { el, close } = openSheet(`<div class="sheet-head"><b>我的订阅</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="sub-sheet" data-sub-sheet>${loading('读取订阅…')}</div>`);
  const box = $('[data-sub-sheet]', el);
  let current = [];

  function render() {
    const chosen = (kind) => new Set(current.filter((s) => s.kind === kind).map((s) => s.value));
    const poets = chosen('poet');
    const imgs = chosen('imagery');
    const cols = chosen('collection');
    const chips = (list, kind, chosenSet) => list.map((v) =>
      `<button class="sub-opt${chosenSet.has(v.value ?? v) ? ' on' : ''}" data-toggle="${esc(kind)}|${esc(v.value ?? v)}">${esc(v.label ?? v)}</button>`).join('');
    const bookOpts = SUBSCRIPTION_BOOKS.map((b) => ({ value: b[0], label: b[1] }));
    // 后端已把 poet:<名> 映射为打卡诗单 author:<名>，诗人只保留一组，
    // 选中态兼容旧数据里的 collection:author:<名>，不再出现两组重复诗人。
    // 自定义订阅的诗人也要并入列表，否则添加后既看不到、也取消不了。
    const legacyPoets = [...cols].filter((v) => v.startsWith('author:')).map((v) => v.slice(7));
    const poetNames = [...new Set([...SUBSCRIPTION_AUTHORS, ...poets, ...legacyPoets])];
    const poetOpts = poetNames.map((a) => ({
      value: a,
      on: poets.has(a) || cols.has(`author:${a}`),
    }));
    box.innerHTML = `
      <div class="sub-add">
        <div class="sub-add-t">订阅其他诗人</div>
        <div class="sub-add-row">
          <input type="text" data-custom maxlength="20" placeholder="输入诗人姓名，如 王安石">
          <button class="btn small" data-custom-add>订阅</button>
        </div>
      </div>
      <div class="sub-group-t">经典选本与教材 · 订阅即挑战</div>
      <div class="sub-opts">${chips(bookOpts, 'collection', cols)}</div>
      <div class="sub-group-t">诗人 · 订阅即打卡</div>
      <div class="sub-opts">${poetOpts.map((p) =>
        `<button class="sub-opt${p.on ? ' on' : ''}" data-toggle="poet|${esc(p.value)}">${esc(p.value)}</button>`).join('')}</div>
      <div class="sub-group-t">意象</div>
      <div class="sub-opts">${chips(IMAGERY_PRESETS, 'imagery', imgs)}</div>`;
  }

  async function addCustom() {
    const input = $('[data-custom]', box);
    if (!input) return;
    const value = input.value.trim();
    if (!value) { toast('请输入诗人姓名'); return; }
    if (current.some((s) => s.kind === 'poet' && s.value === value)) {
      toast(`已订阅 ${value}`);
      return;
    }
    try {
      await api('/subscriptions', { method: 'POST', body: { kind: 'poet', value } });
      toast(`已订阅 ${value}`);
      await load();
    } catch (e) { toast(e.message); }
  }

  box.onclick = (event) => {
    if (event.target.closest('[data-custom-add]')) { addCustom(); return; }
    const opt = event.target.closest('[data-toggle]');
    if (!opt) return;
    const [kind, value] = opt.dataset.toggle.split('|');
    const oldCol = kind === 'poet' ? `author:${value}` : '';
    const exists = current.some((s) => s.kind === kind && s.value === value)
      || (oldCol && current.some((s) => s.kind === 'collection' && s.value === oldCol));
    const call = () => api('/subscriptions', { method: exists ? 'DELETE' : 'POST', body: { kind, value } });
    // 切换诗人时一并清理等价的旧诗单订阅，保证单一来源、不重复计数
    (async () => {
      try {
        await call();
        if (exists && oldCol && current.some((s) => s.kind === 'collection' && s.value === oldCol)) {
          await api('/subscriptions', { method: 'DELETE', body: { kind: 'collection', value: oldCol } });
        }
        await load();
      } catch (e) { toast(e.message); }
    })();
  };
  // 输入框每次 render 都会重建，keydown 用事件委托挂在容器上，Enter 才能生效。
  box.onkeydown = (event) => {
    if (event.key !== 'Enter' || !event.target.closest('[data-custom]')) return;
    event.preventDefault();
    addCustom();
  };

  async function load() {
    try {
      const data = await api('/subscriptions');
      current = data.items || [];
      render();
      if (onDone) onDone();
    } catch (e) {
      box.innerHTML = errorView(e.message);
    }
  }
  load();
}

// 诗单详情：全部诗词 + 是否点亮 + 一键订阅/退订（订阅与挑战共用同一诗单）。
function openCollectionSheet(colId, onDone) {
  const { el, close } = openSheet(`<div class="sheet-head"><b>诗单</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="col-sheet" data-col-sheet>${loading('载入诗单…')}</div>`);
  const box = $('[data-col-sheet]', el);
  let data = null;
  let subscribed = false;

  async function load() {
    try {
      data = await api(`/collections/${encodeURIComponent(colId)}`);
      if (!box.isConnected) return;
      try {
        const subs = await api('/subscriptions');
        subscribed = (subs.items || []).some((s) =>
          s.kind === 'collection' && s.value === colId
          || s.kind === 'poet' && `author:${s.value}` === colId);
      } catch { subscribed = false; }
      render();
    } catch (e) {
      if (box.isConnected) box.innerHTML = errorView(e.message);
    }
  }

  function render() {
    const items = data.items || [];
    const pct = data.total ? Math.round(data.done / data.total * 100) : 0;
    box.innerHTML = `
      <div class="col-head">
        <div class="col-title">${disp(data.name)}</div>
        <div class="col-desc">${disp(data.desc)}</div>
        <div class="col-bar"><i style="width:${pct}%"></i></div>
        <div class="col-foot"><span>已遇 ${data.done} / ${data.total} 首</span><span>${data.remaining ? `还差 ${data.remaining} 首` : '已全部点亮 ✓'}</span></div>
        <button class="btn ${subscribed ? 'ghost' : ''} small" data-col-toggle>${subscribed ? '已订阅 · 取消订阅' : '＋ 订阅并打卡'}</button>
      </div>
      <div class="col-list">${items.map((it, i) => {
        const prev = nextLinesPreview(it, 2);
        return `
        <div class="col-item${it.done ? ' on' : ''}" data-col-verse="${i}">
          <span class="col-dot">${it.done ? '✓' : '○'}</span>
          <div class="col-item-txt">
            <div class="col-item-line poem-look" data-verse-id="${esc(it.verse_id || '')}" data-focus="${esc(fullLine(it))}">${disp(fullLine(it))}</div>
            <div class="col-item-meta">${disp([it.dynasty, it.author].filter(Boolean).join(' · '))}《${disp(it.title || '未题')}》</div>
            ${prev ? `<div class="col-item-prev">${disp(prev)}</div>` : ''}
          </div>
        </div>`;
      }).join('')}</div>`;
    $('[data-col-toggle]', box).onclick = async () => {
      try {
        const s = subscribed ? { kind: colId.startsWith('author:') ? 'poet' : 'collection',
          value: colId.startsWith('author:') ? colId.slice(7) : colId }
          : { kind: 'collection', value: colId };
        await api('/subscriptions', { method: subscribed ? 'DELETE' : 'POST', body: s });
        if (onDone) onDone();
        await load();
      } catch (e) { toast(e.message); }
    };
    $$('[data-col-verse]', box).forEach((row) => {
      row.onclick = (event) => {
        const it = items[Number(row.dataset.colVerse)];
        if (!it) return;
        if (event.target.closest('[data-verse-id]')) return; // 点诗句由全局委托弹全诗
        // 写评论一律先弹完整诗文（含评论），在弹层里选句再写。
        close();
        openPoemSheet({ verseId: it.verse_id || '', q: fullLine(it), focus: fullLine(it) });
      };
    });
  }

  load();
}

function libraryCard(item, index) {
  // 与作者页诗作卡（idxPoemCard）完全一致：命中句补全成完整语义句打头，
  // 后续句作预览；点卡片进完整诗文弹层，看评论、选句、写评论都从那里进。
  return poemCard(item, {
    preview: nextLinesPreview(item, 2),
  });
}

/* ---------- 我的 ---------- */

// 微信式列表图标（线性 SVG，避免 emoji 豆腐块）。
const ME_ICONS = {
  journal: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h12a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2V4z"></path><path d="M5 18a2 2 0 0 1 2-2h12M9 8h6M9 12h6"></path></svg>',
  library: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21V5.5z"></path><path d="M8 7h8M8 11h6"></path></svg>',
  discover: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"></circle><path d="m15.5 8.5-2 5-5 2 2-5 5-2z"></path></svg>',
  version: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3 2"></path></svg>',
  visibility: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4.5" y="10.5" width="15" height="10" rx="2.4"></rect><path d="M8 10.5V7.8a4 4 0 0 1 8 0v2.7"></path><circle cx="12" cy="15.5" r="1.2"></circle></svg>',
  install: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="2.5" width="14" height="19" rx="3"></rect><path d="M12 7v8m0 0-3-3m3 3 3-3"></path><path d="M9 18.5h6"></path></svg>',
  font: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7V5h16v2M12 5v14M9 19h6"></path></svg>',
  script: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="4" width="17" height="16" rx="2.5"></rect><path d="M8 8h8M12 8v8M9 16h6"></path></svg>',
  settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"></circle><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06-2 2-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.56V21h-2.8v-.09a1.7 1.7 0 0 0-1-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06-2-2 .06-.06A1.7 1.7 0 0 0 7 15a1.7 1.7 0 0 0-1.56-1H5v-2.8h.09A1.7 1.7 0 0 0 6.65 10a1.7 1.7 0 0 0-.34-1.87l-.06-.06 2-2 .06.06A1.7 1.7 0 0 0 10.18 6a1.7 1.7 0 0 0 1-1.56V4h2.8v.09a1.7 1.7 0 0 0 1 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06 2 2-.06.06A1.7 1.7 0 0 0 19 10v.09a1.7 1.7 0 0 0 1.56 1H21v2.8h-.09a1.7 1.7 0 0 0-1.51 1.11z"></path></svg>',
  moon: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"></path></svg>',
  bell: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"></path><path d="M10 21h4"></path></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13"></path><path d="M10 11v6M14 11v6"></path></svg>',
  guide: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l3-7 3 14 3-7h5"></path></svg>',
  feedback: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 3.5V16H6.5A2.5 2.5 0 0 1 4 13.5z"></path><path d="M8 8h8M8 11h5"></path></svg>',
  admin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l7 3v6c0 4-3 7-7 9-4-2-7-5-7-9V6z"></path><path d="m9 12 2 2 4-4"></path></svg>',
};

// 意见反馈与管理后台入口（「我的」页，两条分支共用）
function feedbackRow() {
  return `<button type="button" class="me-item me-item-link me-btn-row" id="feedback-entry">
    <span class="me-ico">${ME_ICONS.feedback}</span>
    <span class="me-label">意见反馈</span>
    <span class="me-value">哪里不顺手，告诉我们</span>
    <span class="me-arrow">›</span>
  </button>`;
}

function adminEntryRow() {
  return `<a class="me-item me-item-link" href="#/admin">
    <span class="me-ico">${ME_ICONS.admin}</span>
    <span class="me-label">管理后台</span>
    <span class="me-value">站长专用</span>
    <span class="me-arrow">›</span>
  </a>`;
}

function guideReplayRow() {
  return `<button type="button" class="me-item me-item-link me-btn-row" data-onboarding-replay>
    <span class="me-ico">${ME_ICONS.guide}</span>
    <span class="me-label">操作指引</span>
    <span class="me-value">${onboardingDone() ? '再看一次' : '看看怎么用'}</span>
    <span class="me-arrow">›</span>
  </button>`;
}
// 「我的」页字号调整行：减号 / 当前档位 / 加号，整体同比例增减。
function fontScaleRow() {
  return `<div class="me-item font-scale-row">
    <span class="me-ico">${ME_ICONS.font}</span>
    <span class="me-label">字号<small class="me-sub">全站同比例增减</small></span>
    <span class="fs-ctrl">
      <button class="fs-btn" data-font-minus aria-label="缩小字号">−</button>
      <span class="fs-val" id="font-scale-label"></span>
      <button class="fs-btn" data-font-plus aria-label="放大字号">＋</button>
    </span>
  </div>`;
}

function bindFontScale() {
  const minus = $('[data-font-minus]');
  const plus = $('[data-font-plus]');
  if (minus) minus.onclick = () => adjustFontScale(-1);
  if (plus) plus.onclick = () => adjustFontScale(1);
  applyFontScale();
}

// 原顶栏右上角控件收拢到「我的」页：复用相同 id，消息提醒与简繁逻辑无需改动。
function meToolsRow() {
  return `<div class="me-group me-tools-row">
    ${session.token ? `<div class="me-tool-item">
      <button class="notif-bell" id="notif-bell" type="button" aria-label="消息提醒" title="消息提醒" hidden><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"></path><path d="M10 21h4"></path></svg><span class="notif-dot" id="notif-dot" hidden></span></button>
      <span class="me-tool-label">消息</span>
    </div>` : ''}
    <div class="me-tool-item">
      <button class="script-chip" id="script-chip" type="button" title="切换简体/繁体">简</button>
      <span class="me-tool-label">简繁</span>
    </div>
    <div class="me-tool-item">
      <button class="script-chip theme-chip" id="theme-chip" type="button" title="切换日间/夜间模式">日</button>
      <span class="me-tool-label">夜间</span>
    </div>
  </div>`;
}

// 我的：一屏主页面（头像行 + 内容入口 + 设置 + 检查更新 / 回收站 / 夜间模式 + 退出登录）。
// 设置项收进 #/me/settings；「我的诗路」二级页沿用 renderMyPath 的线上布局。
async function renderMe(myEpoch) {
  const dark = session.theme === 'dark';
  const updateRow = `<div class="me-item" id="update-card">${loading('检查更新…')}</div>`;
  const nightRow = `<button class="me-item me-item-link me-btn-row" id="me-theme-row" type="button" aria-pressed="${dark ? 'true' : 'false'}">
    <span class="me-ico">${ME_ICONS.moon}</span>
    <span class="me-label">夜间模式</span>
    <span class="me-switch${dark ? ' on' : ''}" aria-hidden="true"><i></i></span>
  </button>`;

  if (!session.user) {
    viewEl.innerHTML = `<section class="page me-page">
      ${loginCard('登录 / 注册', '用手机号注册或登录，你的树与手账会永久保存在账号里，换设备也能接着用。')}
      <a class="me-item me-item-link" href="#/me/settings" style="margin-top:10px">
        <span class="me-ico">${ME_ICONS.settings}</span>
        <span class="me-label">设置</span>
        <span class="me-value">字号 · 隐私 · 反馈</span>
        <span class="me-arrow">›</span>
      </a>
      <div class="me-sep"></div>
      ${updateRow}
      ${nightRow}
    </section>`;
    bindLoginForm(() => finishLoginAndResume());
    bindNightRow();
    checkForUpdate(myEpoch);
    return;
  }

  // 读取账号绑定状态（手机号是否绑定）
  let account = null;
  try {
    account = await api('/me/account');
  } catch { /* 匿名/旧 token 时忽略，按未绑定处理 */ }
  // 失效 token 会在 api() 里触发 clearSession()，此时回落未登录态，避免继续读 session.user 报错
  if (!session.user) { renderMe(myEpoch); return; }

  const bound = !!(account && account.bound);
  const phoneShown = account && account.phone
    ? account.phone.slice(0, 3) + '****' + account.phone.slice(7)
    : '';

  viewEl.innerHTML = `<section class="page me-page">
    <a class="me-profile" href="#" id="me-profile">
      <span class="me-avatar">${esc(initials(session.user.nickname))}</span>
      <span class="me-profile-main">
        <b>${esc(session.user.nickname)}</b>
        <small>${bound ? esc(phoneShown) + ' · 已绑定' : '尚未绑定手机号，点此绑定'}</small>
      </span>
      <span class="me-arrow">›</span>
    </a>

    <a class="me-item me-item-link" href="#/me/path">
      <span class="me-ico">${ME_ICONS.journal}</span>
      <span class="me-label">我的诗路</span>
      <span class="me-arrow">›</span>
    </a>
    <a class="me-item me-item-link" href="#/discover/mine">
      <span class="me-ico">${ME_ICONS.discover}</span>
      <span class="me-label">我参与的</span>
      <span class="me-arrow">›</span>
    </a>
    <button class="me-item me-item-link me-btn-row" id="me-msg-row" type="button">
      <span class="me-ico" id="notif-bell" aria-label="消息提醒">${ME_ICONS.bell}<span class="notif-dot me-dot" id="notif-dot" hidden></span></span>
      <span class="me-label">消息</span>
      <span class="me-arrow">›</span>
    </button>
    <a class="me-item me-item-link" href="#/me/settings">
      <span class="me-ico">${ME_ICONS.settings}</span>
      <span class="me-label">设置</span>
      <span class="me-value">字号 · 隐私 · 反馈</span>
      <span class="me-arrow">›</span>
    </a>

    <div class="me-sep"></div>
    ${updateRow}
    <a class="me-item me-item-link" href="#/recycle">
      <span class="me-ico">${ME_ICONS.trash}</span>
      <span class="me-label">回收站</span>
      <span class="me-value">误删的共建作品</span>
      <span class="me-arrow">›</span>
    </a>
    ${nightRow}

    <button class="me-logout" id="logout">退出登录</button>
  </section>`;

  const profile = $('#me-profile');
  if (profile) profile.onclick = (event) => {
    event.preventDefault();
    if (!bound) openBindSheet(myEpoch);
    else openAccountSheet(account, myEpoch);
  };
  bindNightRow();
  refreshNotifBadge();
  checkForUpdate(myEpoch);
  $('#logout').onclick = () => {
    clearSession();
    toast('已退出');
    navigate('/');
  };
}

function bindNightRow() {
  const row = $('#me-theme-row');
  if (row) row.onclick = () => {
    toggleTheme();
    const on = session.theme === 'dark';
    row.setAttribute('aria-pressed', on ? 'true' : 'false');
    const sw = $('.me-switch', row);
    if (sw) sw.classList.toggle('on', on);
  };
}

// 设置二级页：字号、简体繁体、操作指引、隐私、意见反馈、管理后台、诗词库。
function renderMeSettings(myEpoch) {
  viewEl.innerHTML = `<div class="me-subhead"><button class="back" data-back-me type="button">‹ 我的</button><b>设置</b></div>
  <section class="page me-page">
    ${fontScaleRow()}
    <button class="me-item me-item-link me-btn-row" id="me-script-row" type="button">
      <span class="me-ico">${ME_ICONS.script}</span>
      <span class="me-label">简体繁体</span>
      <span class="me-value" id="me-script-label">${session.script === 'simplified' ? '简体' : '繁體'}</span>
      <span class="me-arrow">›</span>
    </button>
    ${guideReplayRow()}
    ${session.user ? `<div class="me-item me-item-link" id="vis-manage-entry">
      <span class="me-ico">${ME_ICONS.visibility}</span>
      <span class="me-label">隐私</span>
      <span class="me-value">评论可见范围</span>
      <span class="me-arrow">›</span>
    </div>` : ''}
    ${feedbackRow()}
    ${adminEntryRow()}
    <div class="me-sep"></div>
    <div class="me-item" id="health-card">${loading('服务状态…')}</div>
  </section>`;
  bindBackMe();
  bindFontScale();
  const scriptRow = $('#me-script-row');
  if (scriptRow) scriptRow.onclick = () => toggleScript();
  const visEntry = $('#vis-manage-entry');
  if (visEntry) visEntry.onclick = () => openVisibilitySheet(myEpoch);
  fillHealth(myEpoch);
}

// 我的诗路二级页：内容布局完全沿用 renderMyPath，不改动。
function renderMePath(myEpoch, focus = '') {
  viewEl.innerHTML = `<div class="me-subhead"><button class="back" data-back-me type="button">‹ 我的</button><b>我的诗路</b></div>
  <div id="me-path-body"><div class="mypath">${loading('整理你的诗路…')}</div></div>`;
  bindBackMe();
  renderMyPath(myEpoch, focus, $('#me-path-body'));
}

function bindBackMe() {
  const back = $('[data-back-me]');
  if (back) back.onclick = () => navigate('/me');
}

// 已绑定账号详情：查看手机号 / 退出，风格与浮层一致。
function openAccountSheet(account, myEpoch) {
  const sheet = openSheet(`
    <div class="sheet-head"><b>账号信息</b><button class="sheet-x" data-close>×</button></div>
    <div class="me-account">
      <div class="me-avatar lg">${esc(initials(session.user.nickname))}</div>
      <b>${esc(session.user.nickname)}</b>
      <span>${account && account.phone ? esc(account.phone) : ''}</span>
    </div>
    <button class="btn ghost" id="acct-logout" style="margin-top:14px">退出登录</button>
  `);
  const logout = $('#acct-logout');
  if (logout) logout.onclick = () => {
    sheet.close();
    clearSession();
    toast('已退出');
    navigate('/');
  };
}

// 隐私：从「我的」进入，列出自己写过的评论，逐条切换「公开 / 仅自己可见」。
async function openVisibilitySheet(myEpoch) {
  const sheet = openSheet(`<div class="sheet-head"><b>隐私</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="privacy-tip">
      <div class="privacy-tip-t">你的评论，由你决定谁能看见</div>
      <p>这里是你写过的每一条评论。它们默认公开，诗友可以在下面接着评论；设为「仅自己可见」后，别人就看不到这条评论和它下面的回应，只有你能在诗下看到。想公开时随时切回来。</p>
    </div>
    <div class="privacy-stat" id="privacy-stat"></div>
    <div class="vis-list">${loading('读取我的评论…')}</div>`);
  const el = sheet.el;
  const list = $('.vis-list', el);
  const stat = $('#privacy-stat', el);
  let items = [];

  function renderStat() {
    if (!stat) return;
    const pub = items.filter((t) => t.visibility !== 'private').length;
    const priv = items.length - pub;
    stat.innerHTML = items.length
      ? `<span>公开 <b>${pub}</b> 条</span><i></i><span>仅自己可见 <b>${priv}</b> 条</span>`
      : '';
  }

  try {
    const data = await api('/me/trees?limit=100&sort=active');
    if (epoch !== myEpoch || !list) return;
    items = data.items || [];
    if (!items.length) {
      list.innerHTML = emptyState({
        title: '还没有写过评论',
        text: '看到喜欢的诗句，写一句试试。',
        cta: '去诗库挑一句',
        href: '#/library',
      });
      return;
    }
    list.innerHTML = items.map((tree) => {
      const root = tree.root || {};
      const title = root.title || (Array.isArray(root.paragraphs) && root.paragraphs[0]) || '未题';
      const author = root.author || '';
      const isPrivate = tree.visibility === 'private';
      const note = (tree.note || '').trim() || (root.paragraphs && root.paragraphs[0]) || title;
      return `<div class="vis-row" data-vis-tree="${esc(tree.id)}">
        <div class="vis-body">
          <div class="vis-note">${disp(note)}</div>
          <div class="vis-src">${author ? disp(author) : ''}${author ? '《' : ''}${disp(title)}${author ? '》' : ''}</div>
        </div>
        <button class="vis-switch ${isPrivate ? 'private' : 'public'}" data-vis-toggle="${esc(tree.id)}"
                aria-label="点击切换公开或仅自己可见">
          <span class="vis-switch-dot"></span><span class="vis-switch-text">${isPrivate ? '仅自己可见' : '公开'}</span>
        </button>
      </div>`;
    }).join('');
    renderStat();
  } catch (error) {
    if (list && epoch === myEpoch) list.innerHTML = errorView(error.message);
  }

  list.onclick = async (event) => {
    if (event.target.closest('a.btn')) {
      sheet.close();
      return;
    }
    const btn = event.target.closest('[data-vis-toggle]');
    if (!btn || btn.disabled) return;
    const treeId = btn.dataset.visToggle;
    const isPrivate = btn.classList.contains('private');
    const target = isPrivate ? 'public' : 'private';
    // 乐观切换，失败回滚。
    btn.classList.toggle('private', !isPrivate);
    btn.classList.toggle('public', isPrivate);
    $('.vis-switch-text', btn).textContent = target === 'private' ? '仅自己可见' : '公开';
    try {
      await api(`/trees/${encodeURIComponent(treeId)}`, {
        method: 'PATCH', body: { visibility: target },
      });
      const item = items.find((t) => t.id === treeId);
      if (item) item.visibility = target;
      renderStat();
      toast(target === 'private' ? '已设为仅自己可见' : '已公开，诗友都能看到');
    } catch (error) {
      // 回滚
      btn.classList.toggle('private', isPrivate);
      btn.classList.toggle('public', !isPrivate);
      $('.vis-switch-text', btn).textContent = isPrivate ? '仅自己可见' : '公开';
      toast(error.message);
    }
  };
}

function openBindSheet(myEpoch) {
  const sheet = openSheet(`
    <div class="sheet-head"><b>绑定手机号</b><button class="sheet-x" data-close>×</button></div>
    <div class="anchor-note" style="margin-bottom:12px">绑定后 user_id 不变，你已建的树和手账都会保留，以后用手机号登录即可找回。</div>
    <div class="field"><label>手机号</label><input type="tel" id="bind-phone" maxlength="11" inputmode="numeric" placeholder="11 位手机号"></div>
    <div class="field"><label>设置密码</label><input type="password" id="bind-password" maxlength="64" placeholder="6–64 位密码"></div>
    <button class="btn" id="bind-submit">确认绑定</button>
    <div class="anchor-note" id="bind-error"></div>
  `);
  const phoneEl = $('#bind-phone');
  const pwdEl = $('#bind-password');
  const submit = $('#bind-submit');
  const errorBox = $('#bind-error');
  if (!submit) return;
  submit.onclick = async () => {
    const phone = phoneEl.value.trim();
    const password = pwdEl.value;
    if (!phone || !password) { errorBox.textContent = '请填写手机号和密码'; return; }
    submit.disabled = true;
    errorBox.textContent = '';
    try {
      const data = await api('/auth/bind', { method: 'POST', body: { phone, password } });
      saveSession(data);
      sheet.close();
      toast('绑定成功，账号已永久保存');
      if (myEpoch === epoch) { route(); } else { navigate('/me'); }
    } catch (error) {
      errorBox.textContent = error.message;
      submit.disabled = false;
    }
  };
}

/* ---------- 添加到桌面（PWA） ---------- */

// 判断是否展示「添加到桌面」入口：已在桌面 App 运行、或用户主动关闭过则不展示。
function installEntryCard() {
  if (isInstalled()) return '';
  if (localStorage.getItem('shici.installDismissed') === '1') return '';
  const inApp = inAppBrowser();
  const tip = inApp
    ? '微信/QQ 内无法安装，请先点右上角「···」在浏览器打开'
    : '全屏使用，像 App 一样，图标更漂亮';
  const btnText = inApp ? '方法' : '添加';
  return `<div class="me-item install-card" id="install-card">
    <span class="me-ico">${ME_ICONS.install}</span>
    <span class="me-label">添加到桌面<small class="me-sub">${esc(tip)}</small></span>
    <button class="me-mini-btn" id="install-btn" type="button">${btnText}</button>
    <button class="install-close" id="install-close" type="button" title="不再提示" aria-label="不再提示">×</button>
  </div>`;
}

// 绑定安装按钮与「不再提示」：Android/Chrome 走原生安装，iOS 弹出引导。
function bindInstallCard() {
  const closeBtn = $('#install-close');
  if (closeBtn) closeBtn.onclick = () => {
    localStorage.setItem('shici.installDismissed', '1');
    const card = closeBtn.closest('.install-card');
    const group = card && card.closest('.me-group');
    if (card) card.remove();
    if (group && !group.querySelector('.me-item')) group.remove();
    toast('已关闭，可在浏览器菜单添加到桌面');
  };

  const btn = $('#install-btn');
  if (!btn) return;
  btn.onclick = async () => {
    const result = await promptInstall();
    if (result === 'native' || result === 'installed') {
      localStorage.setItem('shici.installDismissed', '1');
      btn.textContent = '已添加';
      btn.disabled = true;
      toast('已添加到桌面');
    } else if (result === 'ios') {
      showIOSInstallGuide();
    } else if (result === 'inapp') {
      showInAppGuide();
    } else if (result === 'dismissed') {
      toast('已取消添加');
    } else {
      toast('请用浏览器菜单中的「添加到主屏幕」');
    }
  };
}

// 微信 / QQ 等内置浏览器：说明限制，引导先跳到系统浏览器再安装。
function showInAppGuide() {
  const kind = inAppBrowser();
  const name = kind === 'wechat' ? '微信' : kind === 'qq' ? 'QQ' : kind === 'weibo' ? '微博'
    : kind === 'douyin' ? '抖音' : '当前 App';
  const sheet = openSheet(`
    <div class="sheet-head"><b>请先在浏览器中打开</b><button class="sheet-x" data-close>×</button></div>
    <div class="ios-guide">
      <p><b>${esc(name)}内置浏览器不支持安装应用</b>，在这里「添加到桌面」只会存成一个网页快捷方式，仍会带浏览器标识。</p>
      <ol>
        <li>点右上角 <span class="guide-ico">···</span>（或「分享」）<span class="guide-emoji">⋯</span></li>
        <li>选择 <b>「在浏览器中打开」</b>（iPhone 选「在 Safari 中打开」）</li>
        <li>在浏览器里再点「添加到桌面 / 安装应用」即可全屏使用</li>
      </ol>
      <p class="guide-tip">装好后桌面图标就是这本「诗」字印章，不带任何浏览器标识。</p>
      <button class="btn" data-close style="width:100%;margin-top:6px">知道了</button>
    </div>
  `);
  return sheet;
}

function showIOSInstallGuide() {
  const sheet = openSheet(`
    <div class="sheet-head"><b>添加到桌面</b><button class="sheet-x" data-close>×</button></div>
    <div class="ios-guide">
      <p>在 iPhone / iPad 上，请按下面两步操作：</p>
      <ol>
        <li>点底部工具栏中间的 <span class="guide-ico">分享</span> 按钮 <span class="guide-emoji">⬆️</span></li>
        <li>在菜单里选择 <b>「添加到主屏幕」</b></li>
      </ol>
      <p class="guide-tip">添加后会以全屏打开，桌面图标就是这本「诗」字印章，不再带浏览器标识。</p>
      <button class="btn" data-close style="width:100%;margin-top:6px">知道了</button>
    </div>
  `);
  return sheet;
}

async function checkForUpdate(myEpoch) {
  const card = $('#update-card');
  if (!card) return;
  try {
    const info = await api('/changelog', { token: '' });
    if (myEpoch !== epoch) return;
    const latest = info.latest_version || info.current_version;
    const seen = localStorage.getItem('shici.seenVersion') || '';
    const isNew = seen && seen !== latest;
    const value = isNew ? `新版本 ${esc(latest)}` : `v${esc(info.current_version)} · 已最新`;
    card.innerHTML = `
      <span class="me-ico">${ME_ICONS.version}</span>
      <span class="me-label">检查更新${isNew ? '<small class="me-sub">你上次使用的是 ' + esc(seen) + '</small>' : ''}</span>
      <span class="me-value${isNew ? ' has-new' : ''}">${value}</span>
      <span class="me-arrow">›</span>`;
    card.classList.add('me-item-link');
    card.onclick = async () => {
      // 重新拉取确认，标记已读并刷新；始终落到最新版本记录页。
      try {
        const fresh = await api('/changelog', { token: '' });
        localStorage.setItem('shici.seenVersion', fresh.latest_version || fresh.current_version);
      } catch { /* 忽略，仍跳转 */ }
      if (!localStorage.getItem('shici.seenVersion')) localStorage.setItem('shici.seenVersion', latest);
      navigate('/changelog');
    };
    // 首次进入：把当前版本记为已读，避免误报
    if (!seen) localStorage.setItem('shici.seenVersion', latest);
  } catch (error) {
    if (card && myEpoch === epoch) card.innerHTML = `<span class="me-label">检查更新</span><span class="me-value">${esc(error.message)}</span>`;
  }
}

// 进入应用时：若已有新版本（且不是首次安装），居中弹一次提醒，单个「知道了」关闭。
// 与「我的」页检查更新卡片共用 shici.seenVersion；关闭后即视为已读，同一版本只提醒一次。
let updatePrompted = false;
async function promptNewVersionOnLaunch() {
  if (updatePrompted) return;
  updatePrompted = true;
  const seen = localStorage.getItem('shici.seenVersion') || '';
  if (!seen) return; // 首次安装：checkForUpdate 会记当前版本，不打扰
  try {
    // 只取最新一版（几百字节）：完整 /changelog 约 56KB，启动时没必要全量拉。
    const info = await api('/changelog/latest', { token: '' });
    const latest = info.latest_version || info.current_version;
    if (!latest || seen === latest) return;
    const rel = { title: info.title, changes: info.changes };
    const changes = (rel.changes || []).slice(0, 3).map((c) => `<li>${disp(c)}</li>`).join('');
    const { el } = openSheet(`<div class="ver-sheet">
      <div class="ver-badge">发现新版本</div>
      <div class="ver-head">v${esc(latest)}</div>
      ${rel.title ? `<div class="ver-title">${esc(rel.title)}</div>` : ''}
      ${changes ? `<ul class="ver-changes">${changes}</ul>` : ''}
      <div class="ver-actions">
        <button class="btn" data-close>知道了</button>
      </div>
    </div>`, {
      onClose: () => localStorage.setItem('shici.seenVersion', latest),
    });
    el.classList.add('ver-overlay');
  } catch { /* 离线不打扰，静默跳过 */ }
}

async function fillHealth(myEpoch) {
  try {
    const health = await api('/health', { token: '' });
    if (epoch !== myEpoch) return;
    const card = $('#health-card');
    if (!card) return;
    const size = health.db ? `${fmtNumber(health.db.poems)} 首 · ${fmtNumber(health.db.verses)} 句` : '—';
    card.innerHTML = `
      <span class="me-ico">${ME_ICONS.library}</span>
      <span class="me-label">诗词库</span>
      <span class="me-value">${size}</span>`;
  } catch (error) {
    const card = $('#health-card');
    if (card && epoch === myEpoch) card.innerHTML = `<span class="me-label">诗词库</span><span class="me-value">${esc(error.message)}</span>`;
  }
}

/* ---------- 版本记录 ---------- */

async function renderChangelog(myEpoch) {
  viewEl.innerHTML = `<section class="page">
    <div class="sec-title"><span>版本记录</span></div>
    <div id="changelog-list">${loading('读取版本记录…')}</div>
    <button class="btn ghost" id="changelog-check" style="margin-top:14px">检查更新</button>
    <div class="anchor-note" id="changelog-note" style="text-align:center"></div>
  </section>`;

  const note = $('#changelog-note');
  if (note) note.textContent = '当前版本 ' + (session.appVersion || '…');

  try {
    const info = await api('/changelog', { token: '' });
    if (epoch !== myEpoch) return;
    session.appVersion = info.current_version;
    const releases = info.releases || [];
    const latest = info.latest_version || info.current_version;
    const list = $('#changelog-list');
    if (!list) return;

    list.innerHTML = releases.map((rel, idx) => {
      const isLatest = rel.version === latest;
      const items = (rel.changes || []).map((c) => `<li>${esc(c)}</li>`).join('');
      return `<section class="panel release${isLatest ? ' latest' : ''}" style="margin-bottom:12px">
        <div class="release-head">
          <div><b>v${esc(rel.version)}</b>${isLatest ? '<span class="release-tag">最新</span>' : ''}</div>
          <time>${esc(rel.date)}</time>
        </div>
        <div class="release-title">${esc(rel.title || '')}</div>
        <ul class="release-changes">${items}</ul>
      </section>`;
    }).join('');

    const check = $('#changelog-check');
    if (check) check.onclick = () => {
      const seen = localStorage.getItem('shici.seenVersion') || '';
      localStorage.setItem('shici.seenVersion', latest);
      toast(seen && seen !== latest ? `已更新至 v${latest}` : `当前已是最新版本 v${latest}`);
    };
  } catch (error) {
    const list = $('#changelog-list');
    if (list && epoch === myEpoch) list.innerHTML = `<div class="empty">${esc(error.message)}</div>`;
  }
}

/* ---------- 登录 ---------- */

function loginCard(title, text) {
  return `<section class="panel">
    <div class="sec-title" style="margin-top:0"><span>${esc(title)}</span><em>账号</em></div>
    <div class="anchor-note" style="margin-bottom:12px">${esc(text)}</div>
    <div class="auth-tabs" id="auth-tabs">
      <button type="button" class="auth-tab on" data-mode="login">登录</button>
      <button type="button" class="auth-tab" data-mode="register">注册</button>
    </div>
    <div class="field">
      <label>手机号</label>
      <input type="tel" id="login-phone" maxlength="11" inputmode="numeric" placeholder="11 位手机号">
    </div>
    <div class="field">
      <label>密码</label>
      <input type="password" id="login-password" maxlength="64" placeholder="6–64 位密码">
    </div>
    <div class="field" id="login-nickname-field" style="display:none">
      <label>昵称</label>
      <input type="text" id="login-nickname" maxlength="32" placeholder="给自己起个昵称">
    </div>
    <button class="btn" id="login-submit">登录</button>
    <div class="anchor-note" id="login-error"></div>
    <div class="anchor-note">曾用昵称玩过？进入后在「我的」里绑定手机号，之前的树不会丢。</div>
  </section>`;
}

function saveSession(data) {
  session.token = data.token;
  session.user = data.user;
  localStorage.setItem('shici.token', data.token);
  localStorage.setItem('shici.user', JSON.stringify(data.user));
  syncHeader();
  pingActivity();
}

function bindLoginForm(onSuccess) {
  const phoneInput = $('#login-phone');
  const passwordInput = $('#login-password');
  const nicknameInput = $('#login-nickname');
  const nicknameField = $('#login-nickname-field');
  const submit = $('#login-submit');
  const errorBox = $('#login-error');
  const tabs = $('#auth-tabs');
  if (!phoneInput || !submit) return;

  let mode = 'login';
  tabs && $$('.auth-tab', tabs).forEach((btn) => {
    btn.onclick = () => {
      mode = btn.dataset.mode;
      $$('.auth-tab', tabs).forEach((b) => b.classList.toggle('on', b === btn));
      nicknameField.style.display = mode === 'register' ? '' : 'none';
      submit.textContent = mode === 'register' ? '注册并进入' : '登录';
      errorBox.textContent = '';
    };
  });

  const run = async () => {
    const phone = phoneInput.value.trim();
    const password = passwordInput.value;
    if (!phone || !password) {
      errorBox.textContent = '请填写手机号和密码';
      return;
    }
    submit.disabled = true;
    errorBox.textContent = '';
    try {
      const body = mode === 'register'
        ? { phone, password, nickname: (nicknameInput && nicknameInput.value.trim()) || '诗友' }
        : { phone, password };
      const data = await api(
        mode === 'register' ? '/auth/register' : '/auth/login/password',
        { method: 'POST', body, token: '' }
      );
      saveSession(data);
      toast(mode === 'register' ? `欢迎，${data.user.nickname}` : `欢迎回来，${data.user.nickname}`);
      if (onSuccess) onSuccess();
      else route();
    } catch (error) {
      errorBox.textContent = error.message;
      submit.disabled = false;
    } finally {
      submit.disabled = false;
      submit.textContent = mode === 'register' ? '注册并进入' : '登录';
    }
  };

  submit.onclick = run;
  [phoneInput, passwordInput, nicknameInput].forEach((el) => {
    if (el) el.addEventListener('keydown', (event) => { if (event.key === 'Enter') run(); });
  });
}

/* ---------- 意见反馈与管理后台（v0.104.19） ---------- */

// 活跃上报：已登录用户每次打开应用报一次（按北京时间日去重），供后台统计日活。
function pingActivity() {
  if (!session.token) return;
  const today = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
  try {
    if (sessionStorage.getItem('shici.pingDay') === today) return;
    sessionStorage.setItem('shici.pingDay', today);
  } catch (_) { /* 隐私模式忽略 */ }
  api('/me/ping', { method: 'POST', body: {}, timeout: 5000 }).catch(() => {});
}

// 意见反馈弹层：登录/未登录都能提交，登录用户由后端自动带上昵称与手机号。
function openFeedbackSheet() {
  const sheet = openSheet(`
    <div class="sheet-head"><b>意见反馈</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <p class="fb-tip">用着哪里不顺手、遇到什么问题、想要什么新功能，都可以写在这里。每一条我们都会认真看。</p>
    <textarea id="fb-content" class="fb-input" maxlength="500" rows="5" placeholder="写下你的想法…"></textarea>
    <input id="fb-contact" class="fb-input fb-contact" maxlength="60" placeholder="联系方式（选填，手机号或微信号）">
    <div class="fb-foot">
      <span class="fb-count" id="fb-count">0 / 500</span>
      <button class="write-go" id="fb-submit" type="button">提交反馈</button>
    </div>
    <div class="anchor-note" id="fb-note"></div>
  `);
  const el = sheet.el;
  const contentEl = $('#fb-content', el);
  const contactEl = $('#fb-contact', el);
  const countEl = $('#fb-count', el);
  const submit = $('#fb-submit', el);
  const note = $('#fb-note', el);
  if (contentEl && countEl) {
    contentEl.addEventListener('input', () => { countEl.textContent = `${contentEl.value.length} / 500`; });
  }
  if (!submit) return;
  submit.onclick = async () => {
    const content = contentEl ? contentEl.value.trim() : '';
    if (!content) {
      note.textContent = '先写点什么再提交';
      if (contentEl) contentEl.focus();
      return;
    }
    submit.disabled = true;
    submit.textContent = '提交中…';
    note.textContent = '';
    try {
      await api('/feedback', {
        method: 'POST',
        body: {
          content,
          contact: contactEl ? contactEl.value.trim() : '',
          page: (location.hash || '').slice(0, 120),
        },
        token: session.token || '',
      });
      sheet.close();
      toast('已经收到，谢谢你');
    } catch (error) {
      note.textContent = error.message || '提交失败，稍后再试';
      submit.disabled = false;
      submit.textContent = '提交反馈';
    }
  };
}

// 管理后台：口令登录后查看用户与使用统计、反馈列表；令牌只存 sessionStorage。
const ADMIN_TOKEN_KEY = 'shici.adminToken';
let adminState = {
  tab: 'users',
  q: '',
  users: [],
  usersTotal: 0,
  usersOffset: 0,
  feedback: [],
  feedbackTotal: 0,
  feedbackOffset: 0,
  overview: null,
  unread: 0,
};

function adminToken() {
  return session.adminToken || '';
}

function setAdminToken(token) {
  session.adminToken = token || '';
  try {
    if (token) sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
    else sessionStorage.removeItem(ADMIN_TOKEN_KEY);
  } catch (_) { /* 隐私模式忽略 */ }
}

function adminApi(path, { method = 'GET', body } = {}) {
  return api(path, { method, body, token: '', headers: { 'X-Admin-Token': adminToken() } });
}

function adminAuthLost(myEpoch, error) {
  setAdminToken('');
  drawAdminLogin(myEpoch, error && error.status === 403
    ? (error.message || '管理后台未开启')
    : '口令已过期，请重新输入');
}

async function renderAdmin(myEpoch) {
  if (!adminToken()) {
    drawAdminLogin(myEpoch, '');
    return;
  }
  await openAdminHome(myEpoch);
}

function drawAdminLogin(myEpoch, message = '') {
  viewEl.onclick = null;
  viewEl.innerHTML = `<section class="page admin-page">
    <div class="back-row"><button class="back" type="button" data-back data-back-to="/me">‹ 我的</button></div>
    <div class="admin-login hb">
      <div class="hb-head"><h2>管理后台</h2></div>
      <p class="admin-tip">仅站长可见。输入管理口令后查看用户、使用情况和反馈。</p>
      <input id="admin-pw" class="admin-input" type="password" autocomplete="current-password" placeholder="管理口令">
      <button id="admin-go" class="write-go" type="button">进入</button>
      <p class="admin-err" id="admin-err">${esc(message)}</p>
    </div>
  </section>`;
  const pw = $('#admin-pw');
  const go = $('#admin-go');
  const err = $('#admin-err');
  if (!pw || !go) return;
  const submit = async () => {
    const password = pw.value;
    if (!password) {
      err.textContent = '请输入管理口令';
      return;
    }
    go.disabled = true;
    err.textContent = '';
    try {
      const data = await api('/admin/login', { method: 'POST', body: { password }, token: '' });
      setAdminToken(data.token || '');
      await openAdminHome(myEpoch);
    } catch (error) {
      err.textContent = error.message || '进入失败';
    } finally {
      go.disabled = false;
    }
  };
  go.onclick = submit;
  pw.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') submit();
  });
}

async function openAdminHome(myEpoch) {
  adminState.tab = 'users';
  adminState.q = '';
  adminState.users = [];
  adminState.feedback = [];
  adminState.overview = null;
  viewEl.innerHTML = `<section class="page admin-page">
    <div class="back-row">
      <button class="back" type="button" data-back data-back-to="/me">‹ 我的</button>
      <button class="admin-lock" type="button" id="admin-lock">退出管理</button>
    </div>
    <div class="hb-head admin-head"><h2>管理后台</h2></div>
    <div class="admin-stats" id="admin-stats">${loading('统计中…')}</div>
    <div class="admin-tabs">
      <button class="admin-tab on" type="button" data-admin-tab="users">用户</button>
      <button class="admin-tab" type="button" data-admin-tab="feedback" id="admin-fb-tab">反馈</button>
    </div>
    <div class="admin-panel" id="admin-panel">${loading('载入中…')}</div>
  </section>`;

  const lock = $('#admin-lock');
  if (lock) lock.onclick = () => {
    setAdminToken('');
    drawAdminLogin(myEpoch, '已退出管理后台');
  };

  viewEl.onclick = async (event) => {
    const tabBtn = event.target.closest('[data-admin-tab]');
    if (tabBtn) {
      adminState.tab = tabBtn.dataset.adminTab === 'feedback' ? 'feedback' : 'users';
      $$('[data-admin-tab]', viewEl).forEach((b) => b.classList.toggle('on', b === tabBtn));
      drawAdminPanel(myEpoch);
      return;
    }
    const searchGo = event.target.closest('#admin-search-go');
    if (searchGo) {
      const qEl = $('#admin-q');
      adminState.q = qEl ? qEl.value.trim() : '';
      drawAdminPanel(myEpoch);
      return;
    }
    const more = event.target.closest('#admin-more');
    if (more) {
      more.disabled = true;
      await adminLoadMore(myEpoch);
      return;
    }
    const readBtn = event.target.closest('[data-fb-read]');
    if (readBtn) {
      readBtn.disabled = true;
      try {
        await adminApi(`/admin/feedback/${encodeURIComponent(readBtn.dataset.fbRead)}/status`, {
          method: 'POST',
          body: { read: true },
        });
        await refreshAdminOverview();
      } catch (error) {
        if (error.status === 401 || error.status === 403) {
          adminAuthLost(myEpoch, error);
          return;
        }
        toast(error.message || '操作失败');
      }
      await loadFeedbackPanel(myEpoch);
    }
  };

  const results = await Promise.all([
    refreshAdminOverview().catch((error) => error),
    drawAdminPanel(myEpoch),
  ]);
  if (results[0] && (results[0].status === 401 || results[0].status === 403)) {
    adminAuthLost(myEpoch, results[0]);
  }
}

async function refreshAdminOverview() {
  const data = await adminApi('/admin/overview');
  adminState.overview = data;
  adminState.unread = Number((data.feedback || {}).new || 0);
  drawAdminStats();
  const fbTab = $('#admin-fb-tab');
  if (fbTab) fbTab.textContent = adminState.unread ? `反馈 · ${adminState.unread} 未读` : '反馈';
}

function drawAdminStats() {
  const box = $('#admin-stats');
  const data = adminState.overview;
  if (!box || !data) return;
  const u = data.users || {};
  const a = data.active || {};
  const c = data.content || {};
  const f = data.feedback || {};
  const cell = (num, label, sub = '') => `<div class="ad-stat"><b>${fmtNumber(num)}</b><span>${esc(label)}</span>${sub ? `<em>${esc(sub)}</em>` : ''}</div>`;
  box.innerHTML = [
    cell(u.total, '总用户', `今日 +${fmtNumber(u.today)}`),
    cell(u.week, '近 7 天新注册'),
    cell(a.today, '今日活跃'),
    cell(a.week, '近 7 天活跃'),
    cell(c.posts, '帖子', `今日 +${fmtNumber(c.posts_today)}`),
    cell(c.replies, '回复', `今日 +${fmtNumber(c.replies_today)}`),
    cell(c.notes, '划线共评', `今日 +${fmtNumber(c.notes_today)}`),
    cell(f.new, '未读反馈', `共 ${fmtNumber(f.total)} 条`),
  ].join('');
}

async function drawAdminPanel(myEpoch) {
  const panel = $('#admin-panel');
  if (!panel) return;
  if (adminState.tab === 'feedback') {
    await loadFeedbackPanel(myEpoch);
    return;
  }
  panel.innerHTML = `<div class="admin-search">
      <input id="admin-q" type="search" autocomplete="off" placeholder="搜昵称或手机号" value="${esc(adminState.q)}">
      <button id="admin-search-go" type="button">搜索</button>
    </div>
    <div id="admin-list">${loading('读取用户…')}</div>`;
  const qEl = $('#admin-q', panel);
  if (qEl) {
    qEl.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        adminState.q = qEl.value.trim();
        drawAdminPanel(myEpoch);
      }
    });
  }
  try {
    const data = await adminApi(`/admin/users?limit=30&offset=0&q=${encodeURIComponent(adminState.q)}`);
    if (myEpoch !== epoch) return;
    adminState.users = data.items || [];
    adminState.usersTotal = Number(data.total || 0);
    adminState.usersOffset = adminState.users.length;
    renderUsersList();
  } catch (error) {
    if (myEpoch !== epoch) return;
    if (error.status === 401 || error.status === 403) {
      adminAuthLost(myEpoch, error);
      return;
    }
    const list = $('#admin-list');
    if (list) list.innerHTML = `<div class="admin-empty">${esc(error.message || '读取失败')}</div>`;
  }
}

function renderUsersList() {
  const box = $('#admin-list');
  if (!box) return;
  const total = adminState.usersTotal;
  const rows = adminState.users.map((u) => `<div class="ad-user">
      <div class="ad-u-head"><b>${disp(u.nickname)}</b><span class="ad-phone">${u.phone ? esc(u.phone) : '未绑定手机号'}</span></div>
      <div class="ad-u-meta">注册 ${fmtTime(u.created_at)} · 最后活跃 ${u.last_seen_at ? fmtTime(u.last_seen_at) : '—'}</div>
      <div class="ad-u-counts">帖 ${fmtNumber(u.posts)} · 回复 ${fmtNumber(u.replies)} · 划线 ${fmtNumber(u.notes)} · 订阅 ${fmtNumber(u.subs)}</div>
    </div>`).join('');
  box.innerHTML = `<div class="admin-meta">${adminState.q ? `“${esc(adminState.q)}” 匹配 ${fmtNumber(total)} 位用户` : `共 ${fmtNumber(total)} 位用户`}</div>
    <div class="ad-list">${rows || '<div class="admin-empty">没有匹配的用户</div>'}</div>
    ${adminState.users.length < total ? '<button class="admin-more" id="admin-more" type="button">加载更多</button>' : ''}`;
}

async function loadFeedbackPanel(myEpoch) {
  const panel = $('#admin-panel');
  if (!panel) return;
  panel.innerHTML = loading('读取反馈…');
  try {
    const data = await adminApi('/admin/feedback?limit=30&offset=0');
    if (myEpoch !== epoch) return;
    adminState.feedback = data.items || [];
    adminState.feedbackTotal = Number(data.total || 0);
    adminState.unread = Number(data.unread || 0);
    adminState.feedbackOffset = adminState.feedback.length;
    renderFeedbackList();
    const fbTab = $('#admin-fb-tab');
    if (fbTab) fbTab.textContent = adminState.unread ? `反馈 · ${adminState.unread} 未读` : '反馈';
  } catch (error) {
    if (myEpoch !== epoch) return;
    if (error.status === 401 || error.status === 403) {
      adminAuthLost(myEpoch, error);
      return;
    }
    panel.innerHTML = `<div class="admin-empty">${esc(error.message || '读取失败')}</div>`;
  }
}

function renderFeedbackList() {
  const box = $('#admin-panel');
  if (!box) return;
  const total = adminState.feedbackTotal;
  const rows = adminState.feedback.map((f) => `<div class="ad-fb${f.status === 'new' ? ' is-new' : ''}">
      <div class="ad-fb-head">
        <b>${esc(f.nickname || '未登录用户')}</b>
        ${f.status === 'new' ? '<i class="ad-fb-tag">未读</i>' : ''}
        <span class="ad-fb-time">${fmtTime(f.created_at)}</span>
      </div>
      <div class="ad-fb-content">${disp(f.content)}</div>
      <div class="ad-fb-foot">
        <span class="ad-fb-contact">${f.contact ? `联系：${esc(f.contact)}` : (f.phone ? `手机：${esc(f.phone)}` : '未留联系方式')}</span>
        ${f.status === 'new'
          ? `<button class="ad-fb-btn" type="button" data-fb-read="${esc(f.id)}">标为已读</button>`
          : '<span class="ad-fb-read">已读</span>'}
      </div>
    </div>`).join('');
  box.innerHTML = `<div class="admin-meta">共 ${fmtNumber(total)} 条反馈${adminState.unread ? `，未读 ${adminState.unread} 条` : ''}</div>
    <div class="ad-list">${rows || '<div class="admin-empty">还没有收到反馈</div>'}</div>
    ${adminState.feedback.length < total ? '<button class="admin-more" id="admin-more" type="button">加载更多</button>' : ''}`;
}

async function adminLoadMore(myEpoch) {
  try {
    if (adminState.tab === 'feedback') {
      const data = await adminApi(`/admin/feedback?limit=30&offset=${adminState.feedbackOffset}`);
      if (myEpoch !== epoch) return;
      adminState.feedback = adminState.feedback.concat(data.items || []);
      adminState.feedbackTotal = Number(data.total || 0);
      adminState.unread = Number(data.unread || 0);
      adminState.feedbackOffset = adminState.feedback.length;
      renderFeedbackList();
    } else {
      const data = await adminApi(`/admin/users?limit=30&offset=${adminState.usersOffset}&q=${encodeURIComponent(adminState.q)}`);
      if (myEpoch !== epoch) return;
      adminState.users = adminState.users.concat(data.items || []);
      adminState.usersTotal = Number(data.total || 0);
      adminState.usersOffset = adminState.users.length;
      renderUsersList();
    }
  } catch (error) {
    if (myEpoch !== epoch) return;
    if (error.status === 401 || error.status === 403) {
      adminAuthLost(myEpoch, error);
      return;
    }
    toast(error.message || '加载失败');
    const btn = $('#admin-more');
    if (btn) btn.disabled = false;
  }
}

/* ---------- 浮层 ---------- */

function openSheet(html, { onClose, className = '' } = {}) {
  const overlay = document.createElement('div');
  overlay.className = 'sheet-overlay';
  overlay.innerHTML = `<div class="sheet${className ? ` ${className}` : ''}" role="dialog" aria-modal="true">${html}</div>`;
  document.body.appendChild(overlay);

  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    overlay.classList.remove('on');
    setTimeout(() => {
      overlay.remove();
      if (onClose) onClose();
    }, 300);
  };

  overlay.addEventListener('click', (event) => {
    if (event.target === overlay) close();
  });
  $$('[data-close]', overlay).forEach((btn) => btn.addEventListener('click', close));

  requestAnimationFrame(() => overlay.classList.add('on'));
  return { el: overlay, close, isClosed: () => closed };
}

/* ---------- 诗文全文查看 ---------- */
// 任何显示诗句的元素加 data-verse-id（有句 id）或 data-verse-q（仅文本，搜索兜底），
// 由 document 捕获阶段的全局委托打开全文弹层。focus 用于高亮当前引用的那句。
// 逐句渲染全诗弹层正文：点选粒度是「完整语义句」（到 。！？ 收尾），不是一个逗号分句。
// 同一语义句内的各分句共享 pick 属性，点任一分句都整句高亮、整句作为「这句」挂到评论上。
function poemSheetLines(verse, focusLine, byNorm, picks = []) {
  let group = 0;
  const renderClause = (line) => {
    const html = disp(line);
    let parts = html.match(/[^，。！？；、]+[，。！？；、]?|[，。！？；、]+/g) || [html];
    const merged = [];
    for (const part of parts) {
      if (netLen(part) <= 1 && merged.length) merged[merged.length - 1] += part;
      else merged.push(part);
    }
    const sentence = String(line || '').trim();
    // 优先整句命中，再退回语义句里第一个命中 verse 表的分句；文本始终取整句
    let primary = byNorm.get(norm(toSimple(sentence))) || null;
    if (!primary) {
      for (const part of merged) {
        const v = byNorm.get(norm(toSimple(part)));
        if (v) { primary = v; break; }
      }
    }
    if (!primary) return merged.map((part) => `<span class="clause">${part}</span>`).join('');
    const gid = `s${group++}`;
    picks.push({ group: gid, verse_id: primary.verse_id, content: sentence });
    return merged.map((part) =>
      `<span class="clause pickable" data-pick-group="${gid}" data-pick-verse="${esc(primary.verse_id)}" data-pick-content="${esc(sentence)}" title="选这句接着写">${part}</span>`
    ).join('');
  };
  const stanzas = verse.poem && verse.poem.stanzas;
  return stanzaLines(stanzas, focusLine, renderClause)
    || renderRows(groupIntoRows(verse.paragraphs), focusLine, renderClause);
}

// 全诗弹层里的一条评论：直接显示正文，注明评论者与挂靠的诗篇；
// 点一条进对应树并定位到该评论，正文里标红的诗句仍可点开对应全诗。
function poemCommentCard(item) {
  const root = item.root || {};
  const isProfile = item.source === 'profile';
  const label = isProfile
    ? profileNoteSourceLabel(item)
    : (root.title ? `《${disp(root.title)}》` : '');
  return commentCard(item, {
    cls: 'acmt ps-cmt',
    attrs: isProfile
      ? `data-cmt-source="profile" data-cmt-note="${esc(item.note_id || '')}" data-note-href="${esc(profileNoteHref(item))}"`
      : `data-cmt-tree="${esc(item.tree_id)}" data-cmt-node="${esc(item.node_id)}"`,
    extra: label ? `<div class="cmt-src">${label}</div>` : '',
  });
}

// 诗文全文查看：tree/parent 为树页上下文，选句写评论时直接接到原树，不另起新树。
// 全诗下方同时列出「关于这首诗的评论」；showComments 时打开即滚动到评论区。
async function openPoemSheet({ verseId, q, focus = '', tree = null, parent = null, onDone, showComments = false } = {}) {
  // 关闭按钮在建层时就存在，由 openSheet 内置绑定；内容注入独立容器。
  const { el, close } = openSheet(`<div class="poem-sheet">
    <button class="sheet-x poem-sheet-x" data-close title="关闭" aria-label="关闭">×</button>
    <div class="poem-sheet-content">${loading('读取全诗…')}</div>
  </div>`);
  const content = $('.poem-sheet-content', el);

  let verse = null;
  try {
    if (verseId) {
      verse = await api(`/verses/${encodeURIComponent(verseId)}`, { token: '' });
      verse.paragraphs = (verse.poem && verse.poem.paragraphs) || [verse.content];
    } else if (q) {
      const data = await api('/verses/search', {
        method: 'POST',
        body: { q, limit: 20, include: 'poem', track: false },
      });
      const items = data.items || [];
      const hit = items.find((it) => it.poem && it.poem.paragraphs && it.poem.paragraphs.length) || items[0];
      if (!hit) {
        content.innerHTML = `<div class="empty">没找到这首诗的全文</div>`;
        return;
      }
      verse = { ...hit, paragraphs: (hit.poem && hit.poem.paragraphs) || [hit.content] };
    }
  } catch (error) {
    content.innerHTML = errorView(error.message);
    return;
  }
  if (!verse) {
    content.innerHTML = `<div class="empty">暂无全文</div>`;
    return;
  }

  // 逐句 verse_id：按归一文本建索引，供点选任意一句时精确挂到该句；
  // 同时取这首诗的公开评论（与卡片上的「N 条评论」同口径），直接铺在诗下。
  const byNorm = new Map();
  let commentData = { total: 0, items: [] };
  if (verse.poem_id) {
    const [verseData, cmtData] = await Promise.all([
      api(`/poems/${encodeURIComponent(verse.poem_id)}/verses`, { token: '' }).catch(() => null),
      api(`/poems/${encodeURIComponent(verse.poem_id)}/comments?offset=0&limit=2`).catch(() => null),
    ]);
    for (const item of (verseData && verseData.items) || []) {
      const key = norm(toSimple(item.content || ''));
      if (key && !byNorm.has(key)) {
        byNorm.set(key, {
          verse_id: item.verse_id,
          content: item.content,
          author: verse.author || '',
          title: verse.title || '',
          dynasty: verse.dynasty || '',
        });
      }
    }
    if (cmtData && typeof cmtData === 'object') commentData = cmtData;
  }

  const focusLine = focus || verse.content || '';
  const picks = [];
  const lines = poemSheetLines(verse, focusLine, byNorm, picks);
  const prologue = (verse.prologue || '').trim();
  const prologueHtml = prologue
    ? `<div class="poem-sheet-prologue">${disp(prologue)}</div>`
    : '';
  // 古文（赋/记/说/序/论/表/铭）加一个淡色体裁标记，与诗词区分；不引新颜色。
  const genreTag = verse.kind === 'wen' && verse.genre
    ? `<span class="genre-tag">${disp(verse.genre)}</span>` : '';
  const cmts = Array.isArray(commentData.items) ? commentData.items : [];
  const cmtTotal = Number(commentData.total || cmts.length);
  let cmtOffset = cmts.length;
  content.innerHTML = `
    <div class="ps-head">
      <h3>${disp(verse.title || '未题')}${genreTag}</h3>
      <div class="poem-sheet-meta">${bylineChips(verse.dynasty, verse.author)}</div>
    </div>
    ${prologueHtml}
    <div class="poem-sheet-lines">${lines}</div>
    <div class="ps-cmts" id="ps-cmts">
      <div class="ps-cmts-head"><span>关于这首诗的评论</span><em>${cmtTotal ? `${cmtTotal} 条` : ''}</em></div>
      <div id="ps-cmt-list">${cmtTotal
        ? cmts.map((it) => poemCommentCard(it)).join('')
        : '<div class="ps-cmt-empty">还没有人评过这首诗，点下方「写评论」写第一句。</div>'}</div>
      <div id="ps-cmt-more"></div>
    </div>
    <div class="poem-sheet-acts">
      <button class="btn" data-poem-start>写评论</button>
      <button class="btn ghost" data-close>关闭</button>
    </div>`;

  // 当前选中的「这句」：默认聚焦的完整语义句，点选某句后改为该整句（不再半句）。
  const focusPick = picks.find((p) => sameLine(p.content, focusLine)) || picks[0];
  let picked = focusPick
    ? {
      verse_id: focusPick.verse_id,
      content: focusPick.content,
      author: verse.author || '',
      title: verse.title || '',
      dynasty: verse.dynasty || '',
    }
    : {
      verse_id: verse.verse_id || '',
      content: completeVerse(verse.content || '', verse.paragraphs),
      author: verse.author || '',
      title: verse.title || '',
      dynasty: verse.dynasty || '',
    };
  const linesEl = $('.poem-sheet-lines', el);
  if (linesEl) {
    linesEl.addEventListener('click', (event) => {
      const span = event.target.closest('.clause.pickable');
      if (!span) return;
      linesEl.querySelectorAll('.clause.picked').forEach((n) => n.classList.remove('picked'));
      linesEl.querySelectorAll('.s.hi, .l.hi').forEach((n) => n.classList.remove('hi'));
      // 同一语义句的所有分句一起高亮，点哪段都是整句
      const group = span.dataset.pickGroup;
      if (group) {
        linesEl.querySelectorAll(`.clause.pickable[data-pick-group="${group}"]`)
          .forEach((n) => n.classList.add('picked'));
      } else {
        span.classList.add('picked');
      }
      const sent = span.closest('.s');
      if (sent) sent.classList.add('hi');
      picked = {
        verse_id: span.dataset.pickVerse || '',
        content: span.dataset.pickContent || '',
        author: verse.author || '',
        title: verse.title || '',
        dynasty: verse.dynasty || '',
      };
    });
  }

  // 评论区：点卡片进树并定位到这条评论；点正文里的诗句仍走全局委托看对应全诗。
  const cmtList = $('#ps-cmt-list', el);
  const cmtMore = $('#ps-cmt-more', el);
  const cmtBox = $('#ps-cmts', el);
  if (cmtBox) {
    cmtBox.addEventListener('click', (event) => {
      const card = event.target.closest('.ps-cmt');
      if (!card || event.target.closest('[data-verse-id]')) return;
      const href = card.dataset.cmtSource === 'profile'
        ? (card.dataset.noteHref || '')
        : `/tree/${encodeURIComponent(card.dataset.cmtTree)}?focus=${encodeURIComponent(card.dataset.cmtNode)}`;
      // 人物志评论可能是在「作品评论 → 点诗句看诗评」堆了两层弹层后点回来：
      // 先统一收掉所有弹层，避免回到原资料页又叠出第二层同样的评论弹层。
      document.querySelectorAll('.sheet-overlay').forEach((overlay) => {
        const btn = overlay.querySelector('[data-close]');
        if (btn) btn.click();
      });
      if (href) navigate(href);
    });
  }
  function renderCmtMore() {
    if (!cmtMore) return;
    cmtMore.innerHTML = cmtOffset < cmtTotal
      ? `<button class="btn ghost" type="button" data-ps-cmt-more>展开全部 ${cmtTotal} 条评论</button>` : '';
    const btn = $('[data-ps-cmt-more]', el);
    if (!btn) return;
    btn.onclick = async () => {
      btn.disabled = true;
      btn.textContent = '载入中…';
      try {
        while (cmtOffset < cmtTotal) {
          const page = await api(`/poems/${encodeURIComponent(verse.poem_id)}/comments?offset=${cmtOffset}&limit=50`);
          if (!cmtList || !cmtList.isConnected) return;
          const more = Array.isArray(page.items) ? page.items : [];
          if (!more.length) break;
          cmtList.insertAdjacentHTML('beforeend', more.map((it) => poemCommentCard(it)).join(''));
          cmtOffset += more.length;
        }
      } catch (error) {
        toast(error.message || '评论载入失败');
      }
      if (cmtList && cmtList.isConnected) renderCmtMore();
    };
  }
  renderCmtMore();
  if (showComments && cmtBox) {
    setTimeout(() => cmtBox.scrollIntoView({ block: 'start', behavior: 'smooth' }), 90);
  }

  const startBtn = $('[data-poem-start]', el);
  if (startBtn) {
    startBtn.onclick = () => {
      close();
      const chosen = picked.verse_id ? picked : verse;
      if (tree && tree.id && tree.permissions && tree.permissions.can_reply) {
        // 树页上下文：以选中句另起新树，同时作为分支挂回当前树（双向可链接）。
        openWriteSheet({ mode: 'branch', tree, parent: parent || null, anchorVerse: chosen, onDone: onDone || refreshCurrent });
      } else {
        openWriteSheet({ mode: 'verse', verse: chosen, onDone: onDone || undefined });
      }
    };
  }
  // 底部「关闭」是异步注入的，手动补绑（顶部 × 已由 openSheet 绑定）。
  const closeBtn = $('[data-poem-start] ~ [data-close]', el);
  if (closeBtn) closeBtn.onclick = close;
}

function confirmSheet(message, okText = '确定') {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      resolve(value);
    };
    const { el, close } = openSheet(`<h3>请确认</h3>
      <div class="hint">${esc(message)}</div>
      <button class="btn" data-ok>${esc(okText)}</button>
      <button class="btn ghost" data-close>取消</button>`, { onClose: () => finish(false) });

    $('[data-ok]', el).onclick = () => {
      finish(true);
      close();
    };
  });
}

// 手动关联 / 长按改挂：搜一句诗，选中后回调。range 为被关联的文字片段位置。
function openManualLink({ verseId, focus, range, onPick } = {}) {
  const st = { results: [], timer: 0 };
  const { el, close } = openSheet(`<div class="sheet-head"><b>${range ? '改挂诗句' : '手动关联诗句'}</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    ${range && range.text ? `<div class="anchor-note">选中文字：「${esc(range.text)}」</div>` : ''}
    <div class="field"><input type="text" data-ml-q maxlength="60" placeholder="搜诗句，例如：天生我材必有用"></div>
    <div class="hits" data-ml-hits hidden></div>`);
  const inputEl = $('[data-ml-q]', el);
  const hitsEl = $('[data-ml-hits]', el);

  if (focus) {
    inputEl.value = focus;
  }

  async function search(q) {
    try {
      const data = await api('/verses/search', { method: 'POST', body: { q, limit: 8, include: 'poem', track: false } });
      st.results = data.items || [];
      if (!st.results.length) { hitsEl.hidden = true; return; }
      hitsEl.hidden = false;
      hitsEl.innerHTML = st.results.map((item, index) => `<div class="hit" data-ml-idx="${index}">
        <b>${disp(fullLine(item))}</b><small>${disp(item.author)}《${disp(item.title)}》</small>
      </div>`).join('');
    } catch { hitsEl.hidden = true; }
  }
  if (focus) search(focus);

  inputEl.addEventListener('input', () => {
    clearTimeout(st.timer);
    const q = inputEl.value.trim();
    if (!q) { st.results = []; hitsEl.hidden = true; return; }
    st.timer = setTimeout(() => search(q), 320);
  });

  hitsEl.onclick = (event) => {
    const hit = event.target.closest('[data-ml-idx]');
    if (!hit) return;
    const item = st.results[Number(hit.dataset.mlIdx)];
    if (!item) return;
    if (onPick) onPick(item, range || null);
    close();
  };
  setTimeout(() => inputEl.focus(), 60);
}

// 统一写作内核：五种入口（从零写 / 续自己 / 评别人 / 因诗写 / 选句分枝）都走这里。
// mode: 'free' 无树从零写 | 'reply' 挂到已有树 | 'verse' 因某句诗而写（无树，以该诗为根）
//       | 'branch' 以选中句新起一棵树，同时作为分支挂回当前树。
function openWriteSheet({ mode = 'reply', tree = null, parent = null, verse = null, anchorVerse = null, presetVerse = null, presetSuggestions = null, onDone, editNode = null, presetText = '', presetLinks = null } = {}) {
  if (!session.token) {
    stashPendingWrite({ mode, tree, parent, verse, anchorVerse, presetVerse, presetText });
    toast('登录后才能写');
    navigate('/me?from=write');
    return;
  }

  const root = (tree && tree.root) || {};
  // 因诗写：预填的诗即主诗（anchor），也是新树的根。
  // anchor.content 保留原始短句供正文标红兜底匹配（如「万语千言」），展示另走 fullLine。
  const verseAnchor = verse ? {
    verse_id: verse.verse_id || '',
    content: verse.content || (Array.isArray(verse.paragraphs) && verse.paragraphs[0]) || '',
    paragraphs: verse.paragraphs || (verse.poem && verse.poem.paragraphs) || [],
    author: verse.author || '',
    title: verse.title || '',
    dynasty: verse.dynasty || '',
  } : null;
  const fallbackAnchor = {
    verse_id: root.verse_id || '',
    content: (tree && tree.__rootVerse && tree.__rootVerse.content)
      || (Array.isArray(root.paragraphs) && root.paragraphs[0])
      || '',
    paragraphs: (tree && tree.__rootVerse && tree.__rootVerse.paragraphs)
      || root.paragraphs || [],
    author: root.author || '',
    title: root.title || '',
  };
  const rootAnchor = verseAnchor || fallbackAnchor;
  // 从全诗弹层选中的句子：即便在树页「接一句」，也以选中的这句为主诗（anchor + 标红）。
  const pickedAnchor = anchorVerse ? {
    verse_id: anchorVerse.verse_id || '',
    content: anchorVerse.content || '',
    author: anchorVerse.author || '',
    title: anchorVerse.title || '',
    dynasty: anchorVerse.dynasty || '',
  } : null;

  const parentLabel = parent
    ? `${parent.author ? parent.author.nickname : '匿名'}「${truncate(parent.content || (parent.anchor && parent.anchor.content) || '引诗', 14)}」`
    : '诗根';

  const title = editNode ? '编辑接力' : mode === 'branch' ? '以此句写' : mode === 'verse' ? '以此句写' : mode === 'free' ? '写下想法' : '接一句';
  // v0.104.0：广场发帖（无树、free 模式）可选公开到广场 / 仅自己可见；公开且不挂诗即纯文字帖。
  const freeCompose = !editNode && !tree && mode === 'free';
  const presetAnchor = presetVerse ? {
    verse_id: presetVerse.verse_id || '',
    content: presetVerse.content || '',
    author: presetVerse.author || '',
    title: presetVerse.title || '',
    dynasty: presetVerse.dynasty || '',
    match: presetVerse.match || '',
    reason: presetVerse.reason || '',
  } : null;
  const st = {
    mode, tree, verse,
    parentId: parent ? parent.id : null,
    anchor: editNode ? (editNode.anchor || rootAnchor) : (parent ? parent.anchor : rootAnchor),
    // 因诗写、从全诗弹层选中的句子、首页写想法预匹配的诗句，直接作为主诗；
    // 其余模式由识别/推荐/自动匹配决定。
    explicit: pickedAnchor || (mode === 'verse' && verseAnchor ? verseAnchor : null) || presetAnchor,
    // 自动带入的主诗（首页预匹配）可被正文里识别到的诗句覆盖；用户手选/所选句不被覆盖。
    // 首页强匹配可被正文识别细化；推荐是用户亲手点的，视为已选，不被识别结果覆盖。
    explicitAuto: !pickedAnchor && !(mode === 'verse' && verseAnchor) && Boolean(presetAnchor)
      && presetAnchor.match !== 'recommend',
    explicitSource: pickedAnchor || (mode === 'verse' && verseAnchor)
      ? 'manual'
      : (presetAnchor ? (presetAnchor.match || 'preset') : ''),
    token: makeToken(),
    busy: false,
    links: editNode ? (editNode.verse_links || []).slice() : (Array.isArray(presetLinks) ? presetLinks.slice() : []),  // 编辑或首页预识别回填
    detectSeq: 0,       // 识别请求序号，防竞态
    suggestSeq: 0,      // 联想推荐序号，防竞态
    suggestions: Array.isArray(presetSuggestions) ? presetSuggestions.slice() : [],
    suggestText: presetText || '',
    // v0.102.3：正文识别到多首诗时不替用户挑，列出候选让其选择；anchorSkipped 表示明确选了「都不挂」。
    anchorChoices: [],
    anchorSkipped: false,
    visibility: 'public',
  };

  const { el, close } = openSheet(`<div class="sheet-head"><b>${title}</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    ${parent && !editNode ? `<div class="reply-to">回复 ${esc(parentLabel)} · <button data-clear-parent>改挂诗根</button></div>` : ''}
    <div class="field"><textarea data-note maxlength="2000" placeholder="此刻想法，或接一句诗…">${editNode ? esc(editNode.content || '') : esc(presetText || '')}</textarea></div>
    ${detectBoxHtml()}
    <div class="suggest-box" data-suggest hidden></div>
    <div class="anchor-note" data-anchor-note></div>
    ${freeCompose ? `<div class="write-vis" data-vis-row>
      <span class="write-vis-lab">谁能看到</span>
      <div class="seg sm" data-vis-seg>
        <button type="button" data-vis="public" class="on">公开到广场</button>
        <button type="button" data-vis="private">仅自己可见</button>
      </div>
    </div>
    <div class="anchor-note write-vis-note" data-vis-note></div>` : ''}
    <button class="btn" data-submit>${editNode ? '保存修改' : '接到树上'}</button>`);

  const replyToEl = $('.reply-to', el);
  const noteEl = $('[data-note]', el);
  const anchorNoteEl = $('[data-anchor-note]', el);
  const suggestEl = $('[data-suggest]', el);

  function currentAnchor() {
    return st.explicit || st.anchor || rootAnchor;
  }

  // 不挂诗时写入的是个人「我的想法」，按钮不再叫「接到树上」。
  function submitLabel() {
    if (editNode) return '保存修改';
    if (mode === 'branch') return '接到树上';
    if (st.anchorChoices.length > 1 && !st.explicit && !st.anchorSkipped) return '先选挂哪首';
    if (freeCompose) return st.visibility === 'private' ? '只存给自己' : '发到讨论广场';
    const anchor = currentAnchor();
    return anchor && anchor.verse_id && anchor.content ? '接到树上' : '写下想法';
  }
  function updateSubmitLabel() {
    const btn = $('[data-submit]', el);
    if (!btn || st.busy) return;
    btn.textContent = submitLabel();
  }

  const matchLabel = (src) => (src === 'detect' ? '识别到诗句'
    : src === 'snippet' ? '短句匹配'
      : src === 'imagery' ? '自动匹配'
        : src === 'recommend' ? '推荐' : '自动匹配');
  const anchorFromLink = (link) => ({
    verse_id: link.verse_id || '',
    content: link.content || '',
    author: link.author || '',
    title: link.title || '',
    dynasty: link.dynasty || '',
    match: 'detect',
    reason: '识别到诗句',
  });

  // 把识别到的诗句按诗聚类（多首候选 / 单首自动挂都用它）。
  const poemGroups = (links) => {
    const map = new Map();
    for (const link of links || []) {
      const key = link.poem_id || link.verse_id;
      if (!map.has(key)) {
        map.set(key, {
          key,
          verse_id: link.verse_id || '',
          poem_id: link.poem_id || '',
          title: link.title || '',
          author: link.author || '',
          dynasty: link.dynasty || '',
          content: link.content || '',
          n: 0,
        });
      }
      map.get(key).n += 1;
    }
    return [...map.values()];
  };

  function updateVisNote() {
    const noteRow = $('[data-vis-note]', el);
    if (!noteRow) return;
    const anchor = currentAnchor();
    const unresolved = st.anchorChoices.length > 1 && !st.explicit && !st.anchorSkipped;
    const hasAnchor = !unresolved && Boolean(anchor && anchor.verse_id && anchor.content);
    const priv = st.visibility === 'private';
    noteRow.textContent = priv
      ? (hasAnchor || unresolved ? '仅自己可见：只存给自己，不进广场。' : '仅自己可见：存进「我的想法」，别人看不到。')
      : (unresolved
        ? '公开到广场：先选挂哪首，或选「都不挂」。'
        : (hasAnchor ? '公开到广场：所有人可见，可以被回复。' : '公开到广场：不挂诗，按纯文字帖发。'));
  }

  function renderAnchor() {
    updateSubmitLabel();
    updateVisNote();
    const anchor = currentAnchor();
    if (!anchor || !anchor.verse_id || !anchor.content) {
      if (st.anchorChoices.length > 1 && !st.anchorSkipped) {
        anchorNoteEl.innerHTML = `<div class="anchor-choose-tip">这段文字里提到 ${st.anchorChoices.length} 首诗，挂到哪首？</div>`
          + `<div class="anchor-choose">${st.anchorChoices.map((g, i) => `<button type="button" class="anchor-choice" data-anchor-pick="${i}">`
            + `<b>${esc(g.title ? `《${g.title}》` : g.content)}</b>`
            + `<small>${esc([g.dynasty, g.author].filter(Boolean).join(' · '))}${g.n > 1 ? ` · ${g.n} 句` : ''}</small>`
            + `</button>`).join('')}`
          + '<button type="button" class="anchor-choice anchor-skip" data-anchor-skip>都不挂，只记想法</button></div>';
        return;
      }
      anchorNoteEl.innerHTML = '<span class="anchor-empty">不挂诗，只写下想法</span>';
      return;
    }
    const shown = completeVerse(anchor.content, anchor.paragraphs || []) || anchor.content;
    const quote = shown ? `「${esc(shown)}」` : esc(anchor.title || '');
    const book = anchor.title ? `《${esc(anchor.title)}》` : '';
    const by = anchor.author ? `<span class="anchor-by">${esc(anchor.author)}</span>` : '';
    const label = st.explicit ? (st.explicitAuto ? matchLabel(st.explicitSource) : '所选句') : '承接';
    anchorNoteEl.innerHTML = `${label} ${book}${by} <b>${quote}</b>${st.explicit && mode !== 'branch' ? `<button data-reset>${st.anchorChoices.length > 1 ? '换一首' : '取消'}</button>` : ''}`;
  }

  renderAnchor();

  // 与划线评论弹层共用同一套停笔识别 / 线索预览 / 手动关联组件
  const detect = bindDetectBox({
    el,
    noteEl,
    links: st.links,
    onLinksChange: (list) => { st.links = list; },
    onDetect: ({ text, links }) => {
      // 正文里识别到诗句：若当前是首页预匹配/无主诗，以识别结果为准；
      // 用户手选/因诗写的句子不覆盖。
      if (links.length && (!st.explicit || st.explicitAuto)) {
        const groups = poemGroups(links);
        if (groups.length > 1) {
          // 多个候选诗：不替用户挑第一首，列出候选让用户选（或选都不挂）。
          st.explicit = null;
          st.explicitAuto = true;
          st.explicitSource = '';
          st.anchorChoices = groups;
          st.anchorSkipped = false;
          renderAnchor();
          ++st.suggestSeq;
          renderSuggest([]);
          return;
        }
        st.anchorChoices = [];
        st.anchorSkipped = false;
        st.explicit = anchorFromLink(links[0]);
        st.explicitAuto = true;
        st.explicitSource = 'detect';
        renderAnchor();
        ++st.suggestSeq;
        renderSuggest([]);
        return;
      }
      if (!links.length && !st.explicit) {
        st.anchorChoices = [];
        st.anchorSkipped = false;
        renderAnchor();
      }
      // 没有识别到诗句时（且未预填主诗）→ 联想/推荐候选；推荐只展示，不自动挂。
      if (!links.length && !st.explicit && mode !== 'reply') {
        if (st.suggestText === text && st.suggestions.length) {
          renderSuggest(st.suggestions);
          return;
        }
        const sseq = ++st.suggestSeq;
        api('/verses/associate', { method: 'POST', body: { text, limit: 3 } })
          .then((res) => {
            if (sseq !== st.suggestSeq || !el.isConnected) return;
            st.suggestText = text;
            renderSuggest(res.items || []);
          })
          .catch(() => { st.suggestText = text; renderSuggest([]); });
      } else {
        ++st.suggestSeq;
        renderSuggest([]);
      }
    },
    onEmpty: () => {
      st.explicit = mode === 'verse' && verseAnchor ? verseAnchor : null;
      st.explicitAuto = false;
      st.explicitSource = st.explicit ? 'manual' : '';
      st.anchorChoices = [];
      st.anchorSkipped = false;
      renderSuggest([]);
      renderAnchor();
    },
  });
  // 预填文本直接打开弹层也要识别一次（如首页「写下来」/ 粘贴诗句后立即提交）。
  if (presetText) detect.runNow();
  if (!st.explicit && st.suggestions.length) renderSuggest(st.suggestions);
  // 编辑态：回填文字内已识别的诗句关联预览 + 线索预览
  if (editNode && Array.isArray(editNode.clues) && editNode.clues.length) {
    detect.renderCluePreview(editNode.clues);
  }

  // 谁能看到：公开到广场 / 仅自己可见（只对广场发帖生效）
  const visRow = $('[data-vis-row]', el);
  if (visRow) {
    visRow.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-vis]');
      if (!btn) return;
      st.visibility = btn.dataset.vis === 'private' ? 'private' : 'public';
      visRow.querySelectorAll('[data-vis]').forEach((b) => {
        b.classList.toggle('on', b.dataset.vis === st.visibility);
      });
      updateVisNote();
      updateSubmitLabel();
    });
  }

  if (replyToEl) {
    $('[data-clear-parent]', el).onclick = () => {
      st.parentId = null;
      st.anchor = rootAnchor;
      st.explicit = null; // 一诗一树，改挂诗根时同样清掉选中句
      replyToEl.remove();
      renderAnchor();
    };
  }

  // 联想推荐：识别不到诗时给候选，点选才设为主诗；不选则不挂诗（不再自动取第一首）。
  function renderSuggest(items) {
    st.suggestions = items || [];
    st.suggestText = st.suggestions.length ? (st.suggestText || noteEl.value.trim()) : '';
    if (!st.suggestions.length) {
      suggestEl.hidden = true;
      suggestEl.innerHTML = '';
      return;
    }
    const isRec = st.suggestions[0] && st.suggestions[0].match === 'recommend';
    suggestEl.hidden = false;
    suggestEl.innerHTML = `<div class="suggest-label">${isRec
      ? '没有匹配到诗句，为你推荐——点一首作线索，不点则不挂诗'
      : '没认出诗句？为你想到——点一句作为这首诗的线索'}</div>`
      + st.suggestions.map((it, i) => `<div class="suggest-item" data-suggest-idx="${i}">
          <b>${disp(fullLine(it))}</b><small>${disp([it.dynasty, it.author].filter(Boolean).join(' · ') || '佚名')}《${disp(it.title || '')}》</small>
        </div>`).join('');
  }

  suggestEl.addEventListener('click', (event) => {
    const row = event.target.closest('[data-suggest-idx]');
    if (!row) return;
    const picked = st.suggestions[Number(row.dataset.suggestIdx)];
    if (!picked) return;
    st.explicit = {
      verse_id: picked.verse_id,
      content: picked.content,
      author: picked.author || '',
      title: picked.title || '',
      dynasty: picked.dynasty || '',
      match: picked.match || '',
      reason: picked.reason || '',
    };
    st.explicitAuto = false;
    st.explicitSource = picked.match || 'manual';
    st.anchorChoices = [];
    st.anchorSkipped = false;
    renderAnchor();
    suggestEl.querySelectorAll('.suggest-item').forEach((n) => n.classList.toggle('on', n === row));
    toast('已选为这首诗的线索');
  });

  anchorNoteEl.onclick = (event) => {
    const pick = event.target.closest('[data-anchor-pick]');
    if (pick) {
      const g = st.anchorChoices[Number(pick.dataset.anchorPick)];
      if (!g) return;
      st.explicit = {
        verse_id: g.verse_id,
        content: g.content,
        author: g.author,
        title: g.title,
        dynasty: g.dynasty,
        match: 'detect',
        reason: '识别到诗句',
      };
      st.explicitAuto = false;
      st.explicitSource = 'detect';
      st.anchorSkipped = false;
      renderAnchor();
      return;
    }
    if (event.target.closest('[data-anchor-skip]')) {
      st.explicit = null;
      st.explicitAuto = false;
      st.explicitSource = '';
      st.anchorSkipped = true;
      renderAnchor();
      return;
    }
    if (!event.target.closest('[data-reset]')) return;
    st.explicit = null;
    st.explicitAuto = false;
    st.explicitSource = '';
    if (!(st.anchorChoices.length > 1)) st.anchorSkipped = false;
    renderAnchor();
  };

  $('[data-submit]', el).onclick = async () => {
    if (st.busy) return;
    const note = noteEl.value.trim();
    if (!editNode && !note && !st.explicit) {
      toast('写点想法，或挑一句诗');
      noteEl.focus();
      return;
    }
    if (!editNode && st.anchorChoices.length > 1 && !st.explicit && !st.anchorSkipped) {
      toast('先选挂到哪首诗，或选「都不挂」');
      return;
    }

    // 提交前兜底识别：输入后立刻点提交时 500ms 防抖可能尚未返回，
    // 现场补一次识别（最多等 700ms，超时/失败不阻塞）；用户手动删过关联则不补。
    if (!editNode && note && !st.links.length && !st.explicit
        && !detect.state().dirty && detect.state().lastText !== note) {
      try {
        await Promise.race([
          detect.runNow(),
          new Promise((resolve) => setTimeout(resolve, 700)),
        ]);
      } catch (_) { /* 识别失败照常提交 */ }
    }

    // 主诗（anchor）：用户手选/因诗写 > 正文识别到的诗句 > 首页预匹配。
    // 推荐候选只展示供点选，不再自动取第一首；都没选就允许不挂诗。
    let primary = st.explicit || null;
    let primarySource = primary ? (primary.match || st.explicitSource || 'manual') : '';
    if (!primary && st.links.length && !st.anchorSkipped) {
      primary = anchorFromLink(st.links[0]);
      primarySource = 'detect';
    }
    const autoMatched = Boolean(primary) && (st.explicitAuto || (!st.explicit && st.links.length > 0));
    const type = !note && primary ? 'reference' : 'note';
    const button = $('[data-submit]', el);
    st.busy = true;
    button.disabled = true;
    button.textContent = editNode ? '保存中…' : '写下…';

    try {
      let targetTree = tree;
      let freeTree = false;
      // 无树模式（广场发帖 / 首页写想法）：公开且挂诗 → 按诗建/复用公开诗树；
      // 公开不挂诗 → 新建空根公开树（纯文字帖）；仅自己可见 → 写入个人私密自由想法树。
      if (!editNode && !targetTree) {
        const priv = freeCompose && st.visibility === 'private';
        if (primary && primary.verse_id && !priv) {
          targetTree = await api('/trees', {
            method: 'POST',
            body: { root_verse_id: primary.verse_id, visibility: 'public' },
          });
        } else if (primary && primary.verse_id) {
          targetTree = await api('/trees/free', { method: 'POST', body: {} });
          freeTree = true;
        } else if (priv || !freeCompose) {
          targetTree = await api('/trees/free', { method: 'POST', body: {} });
          freeTree = true;
        } else {
          targetTree = await api('/trees', {
            method: 'POST',
            body: { root_verse_id: '', visibility: 'public' },
          });
        }
      }

      if (editNode) {
        await api(`/nodes/${encodeURIComponent(editNode.id)}`, {
          method: 'PATCH',
          body: { content: note, verse_links: st.links },
        });
      } else if (mode === 'branch' && tree && tree.id) {
        // 选句分枝：以选中句新起一棵公开树，同时作为分支挂回当前树（双向可链接）。
        if (!primary || !primary.verse_id) {
          toast('挑一句诗作为新树的根');
          st.busy = false;
          button.disabled = false;
          button.textContent = submitLabel();
          return;
        }
        const res = await api(`/trees/${encodeURIComponent(tree.id)}/branches`, {
          method: 'POST',
          body: {
            parent_id: st.parentId,
            root_verse_id: primary.verse_id,
            type,
            content: note,
            verse_links: st.links,
            client_token: st.token,
          },
        });
        close();
        toast('已接到树上');
        navigate(`/tree/${encodeURIComponent(res.tree.id)}?view=owner`);
        return;
      } else {
        // 主诗既作 anchor，也要留进 verse_links：正文里识别到的诗句（含主诗）都要能标红点开看全诗。
        const links = st.links;
        await api(`/trees/${encodeURIComponent(targetTree.id)}/nodes`, {
          method: 'POST',
          body: {
            parent_id: st.parentId,
            type,
            content: note,
            anchor_verse_id: primary ? primary.verse_id : (freeTree ? '' : null),
            anchor_source: primary ? primarySource : '',
            verse_links: links,
            client_token: st.token,
          },
        });
      }
      close();
      if (freeCompose) {
        const priv = st.visibility === 'private';
        toast(priv ? '已存为私密想法' : '已发到讨论广场');
        if (priv) plazaMineTab = 'posts';
        if (onDone) onDone();
        else navigate(priv ? '/discover/mine' : '/discover');
        return;
      }
      const msg = editNode ? '已保存修改'
        : autoMatched ? '已写下 · 为你匹配了一句诗作线索'
        : (mode === 'reply' ? '已接到树上' : '已写下');
      toast(msg);
      if (onDone) onDone();
      else if (mode !== 'reply') navigate(`/tree/${encodeURIComponent(targetTree.id)}?view=owner`);
    } catch (error) {
      toast(error.message);
      st.busy = false;
      button.disabled = false;
      button.textContent = submitLabel();
    }
  };
}

// 兼容旧入口名：树卡内的回复 / 编辑继续可用。
function openReplySheet(args) {
  return openWriteSheet({ mode: 'reply', ...(args || {}) });
}

// 从首页「接着自己写 / 接着别人评」进入：带 tree 与 parent 的快捷封装。
function openContinueSheet({ tree, parent, label }) {
  return openWriteSheet({ mode: 'reply', tree, parent, presetText: '' , label });
}

function openStartTreeSheet(item) {
  if (!session.token) {
    toast('登录后才能起树');
    navigate('/me');
    return;
  }

  const st = { busy: false };

  const { el, close } = openSheet(`<div class="sheet-head"><b>以此句入树</b><button class="sheet-x" data-close aria-label="关闭">×</button></div>
    <div class="picked-poem">「${disp(fullLine(item))}」
      <div class="by">${disp([item.dynasty, item.author].filter(Boolean).join(' · ') || '佚名')}《${disp(item.title)}》</div>
    </div>
    <button class="btn" data-create>进入这首诗</button>`);

  $('[data-create]', el).onclick = async () => {
    if (st.busy) return;
    const button = $('[data-create]', el);
    st.busy = true;
    button.disabled = true;
    button.textContent = '打开中…';
    try {
      const tree = await api('/trees', {
        method: 'POST',
        body: { root_verse_id: item.verse_id, visibility: 'public' },
      });
      close();
      toast('已打开这首诗的树');
      navigate(`/tree/${encodeURIComponent(tree.id)}?view=owner`);
    } catch (error) {
      toast(error.message);
      st.busy = false;
      button.disabled = false;
      button.textContent = '进入这首诗';
    }
  };
}

/* ---------- 全局交互 ---------- */

globalQ.addEventListener('input', () => {
  clearTimeout(headerTimer);
  const q = globalQ.value.trim();
  headerTimer = setTimeout(() => {
    if (location.hash.startsWith('#/library') && librarySearch) {
      librarySearch(q);
      const target = `#/library${q ? `?q=${encodeURIComponent(q)}` : ''}`;
      if (location.hash !== target) history.replaceState(null, '', target);
    } else {
      navigate(`/library${q ? `?q=${encodeURIComponent(q)}` : ''}`);
    }
  }, 320);
});

globalQ.addEventListener('keydown', (event) => {
  if (event.key !== 'Enter') return;
  clearTimeout(headerTimer);
  const q = globalQ.value.trim();
  if (location.hash.startsWith('#/library') && librarySearch) librarySearch(q);
  else navigate(`/library${q ? `?q=${encodeURIComponent(q)}` : ''}`);
});

// 醒目「查诗词」主按钮：有词即查，空词聚焦并提示全库检索能力
const searchGo = $('[data-search-go]');
if (searchGo) searchGo.addEventListener('click', () => {
  clearTimeout(headerTimer);
  const q = globalQ.value.trim();
  if (!q) {
    globalQ.focus();
    toast('输入诗句、作者或词牌，93 万首诗词随便查');
    return;
  }
  if (location.hash.startsWith('#/library') && librarySearch) librarySearch(q);
  navigate(`/library?q=${encodeURIComponent(q)}`);
});
const searchFocus = $('[data-search-focus]');
if (searchFocus) searchFocus.addEventListener('click', () => globalQ.focus());

// 捕获阶段拦截「看全文」：优先于卡片自身的起树/进树页点击。
document.addEventListener('click', (event) => {
  // 按钮点击（如识别 chip 的 × 删除）不触发「看全诗」；
  // 但本身带 data-verse-id 的诗句按钮（回响诗句等）应当正常打开全诗
  const btn = event.target.closest('button');
  if (btn && !btn.matches('[data-verse-id]')) return;
  const link = event.target.closest('[data-verse-id], [data-verse-q]');
  if (!link) return;
  if (link.dataset.held) { event.preventDefault(); event.stopPropagation(); return; } // 长按改挂后抑制弹层
  const verseId = link.dataset.verseId || '';
  const q = link.dataset.verseQ || '';
  if (!verseId && !q) return; // 属性为空时不拦截，保证卡片原有点击正常
  event.preventDefault();
  event.stopPropagation();
  // 仅在树页路由里点开才带当前树上下文（避免首页误带残留的 activeTree）；
  // 选句写评论时以选中句新起一棵树，同时作为分支挂回这棵树。
  const inTree = /^#\/tree\//.test(location.hash) && activeTree;
  const nodeEl = inTree && link.closest('.cmt[data-node]');
  const parent = nodeEl
    ? (activeTree.nodes || []).find((n) => n.id === nodeEl.dataset.node) || null
    : null;
  openPoemSheet({
    verseId,
    q,
    focus: link.dataset.focus || '',
    tree: inTree ? activeTree : null,
    parent,
    showComments: Boolean(link.dataset.openComments),
  });
}, true);

document.addEventListener('click', (event) => {
  const shareBtn = event.target.closest('[data-act="share"]');
  if (shareBtn) {
    event.preventDefault();
    event.stopPropagation();
    const card = shareBtn.closest('.cmt');
    const data = card && commentShareRegistry.get(card.dataset.shareKey);
    if (data) openShareCard({ ...data, simplified: session.script === 'simplified' });
    return;
  }
  if (event.target.closest('[data-compose]')) {
    event.preventDefault();
    openWriteSheet({ mode: 'free' });
    return;
  }
  if (event.target.closest('[data-back]')) {
    event.preventDefault();
    const dest = event.target.closest('[data-back]').dataset.backTo;
    if (dest) navigate(dest);
    else goBack();
    return;
  }
  if (event.target.closest('[data-retry]')) {
    event.preventDefault();
    route();
  }
  const chip = event.target.closest('[data-idx-kind]');
  if (chip) {
    event.preventDefault();
    event.stopPropagation();
    const kind = chip.dataset.idxKind;
    const val = chip.dataset.idxVal || '';
    if (!val) return;
    // 若从弹层内点击，先关掉浮层（其关闭按钮已绑定）
    const sheetClose = document.querySelector('.sheet-overlay [data-close]');
    if (sheetClose) sheetClose.click();
    navigate(kind === 'dynasty'
      ? `/dynasty/${encodeURIComponent(val)}`
      : `/author/${encodeURIComponent(val)}`);
    return;
  }
  // 内容衍生线索：朝代/作者进现有索引页，意象进意象索引页。
  const clue = event.target.closest('[data-clue-kind]');
  if (clue) {
    event.preventDefault();
    event.stopPropagation();
    const kind = clue.dataset.clueKind;
    const val = clue.dataset.clueVal || '';
    if (!val) return;
    navigate(kind === 'dynasty' ? `/dynasty/${encodeURIComponent(val)}`
      : kind === 'author' ? `/author/${encodeURIComponent(val)}`
      : `/imagery/${encodeURIComponent(val)}`);
    return;
  }
  // 评论摘要卡整卡可点进对应树（不用嵌套 <a>，避免线索 chip 的链接把结构截断）
  const card = event.target.closest('[data-card-href]');
  if (card && !event.target.closest('a,button')) {
    event.preventDefault();
    navigate(card.dataset.cardHref);
  }
});

document.addEventListener('keydown', (event) => {
  if (event.key !== 'Enter') return;
  const card = event.target.closest && event.target.closest('[data-card-href]');
  if (card && event.target === card) {
    event.preventDefault();
    navigate(card.dataset.cardHref);
  }
});

window.addEventListener('hashchange', () => route());
// 控件已移入「我的」页动态渲染，统一用事件委托绑定
document.addEventListener('click', (event) => {
  if (event.target.closest('[data-onboarding-replay]')) {
    event.preventDefault();
    openOnboarding({ auto: false });
    return;
  }
  if (event.target.closest('#feedback-entry')) {
    event.preventDefault();
    openFeedbackSheet();
    return;
  }
  if (event.target.closest('#script-chip')) toggleScript();
  if (event.target.closest('#theme-chip')) toggleTheme();
  if (event.target.closest('#me-msg-row')) openNotificationSheet();
});
/* ---------- 「回响」S2：待续主轴 + 三块压缩辅线 ---------- */
// 只追加在「我的诗路」底部与对应原树下；首页、讨论广场、帖子详情、我的主页面均不改。
// 诗句正文一律按 verse_id 从主库回查，点诗句走全局诗文弹层委托。
const echoState = {
  openPend: new Set(),
  openLink: '',
  echoIdx: 0,
  echoOpen: false,
  mainData: null,
  publicData: null,
  echoPool: [],
  nuPick: '',
  nuDone: null,
  nuText: '',
  nuAnswer: '',
  nuItem: null,
  nuResult: null,
  detects: {},
  askDetect: null,
};

function ecVerseHtml(v) {
  const by = [v.author, v.title ? `《${v.title}》` : ''].filter(Boolean).join('');
  return `<button type="button" class="ec-v poem-look" data-verse-id="${esc(v.verse_id || '')}" data-focus="${esc(v.quote || '')}" title="查看全诗">
    <b>${disp(v.quote || '')}</b><span>${disp(by)}</span>
  </button>`;
}

function ecPendingHtml(p, i, compact = false) {
  const key = String(i);
  const open = echoState.openPend.has(key);
  const replies = p.replies || [];
  const mine = replies.filter((r) => r.mine);
  const others = replies.filter((r) => !r.mine);
  const body = open ? `<div class="ec-pend-body">
    ${p.note ? `<div class="ec-note">${disp(p.note)}</div>` : ''}
    ${(p.answers || []).length ? `<p class="ec-cap">后来替你找到的 ${p.answers.length} 句</p>` : ''}
    ${(p.answers || []).map(ecVerseHtml).join('')}
    ${mine.concat(others).map((r) => `<div class="ec-answered ${r.mine ? '' : 'other'}">${disp(r.content)}<small>${r.mine ? '你的补充 · 已记在这条问题下，同步到原树' : `${disp(r.author || '')} 接了这句 · 和你的问题并列`}</small></div>`).join('')}
    ${p.can_answer
      ? `<div class="ec-reply-row">
          <div class="ec-reply-box">
            <textarea data-ec-reply="${esc(key)}" placeholder="补一句你的回答…"></textarea>
            ${detectBoxHtml()}
          </div>
          <button type="button" class="ec-btn primary" data-ec-send="${esc(key)}">补上</button>
        </div>`
      : `<p class="ec-pend-meta">登录后即可接一句</p>`}
  </div>` : '';
  return `<div class="ec-pend ${open ? 'open' : ''}">
    <button type="button" class="ec-pend-q" data-ec-pend="${esc(key)}">
      <span><b>${disp(p.short || p.question)}</b>
        <span class="ec-pend-meta">${esc(p.date || '')} ${p.mine ? '你问过' : `${disp(p.asker || '')}问过`}${replies.length ? ' · 已接上' : ''}</span>
      </span>
      <span class="ec-chev">›</span>
    </button>
    ${body}
  </div>`;
}

function ecRenderMain(root, data) {
  if (!root) return;
  echoState.mainData = data;
  const items = data.items || [];
  if (!items.length) { root.innerHTML = ''; return; }
  const answered = items.reduce((n, p) => n + (p.replies || []).length, 0);
  root.innerHTML = `<div class="ec-sec" id="ec-pend-sec">
    <button type="button" class="ec-card ec-main ec-goto-topics" data-ec-topics>
      <b>${items.length} 个话题 · ${answered} 条回答</b><span class="ec-chev">›</span>
    </button>
  </div>`;
}

function ecRenderEcho(root, data) {
  if (!root) return;
  const pool = echoState.echoPool;
  if (!pool.length) { root.innerHTML = ''; return; }
  const item = pool[echoState.echoIdx % pool.length];
  const asked = /吗|呢|？|哪里|什么|如何|哪些/.test(item.content || '');
  root.innerHTML = `<div class="ec-sec ec-sub">
    <div class="sec-title"><span>当时的话</span><em>顺手回看</em></div>
    <div class="ec-card" style="padding:11px 12px">
      <div class="ec-echo-head"><span class="ec-echo-tag">你写过</span><span class="ec-pend-meta">${esc(item.date || '')}</span></div>
      <p class="ec-echo-text ${echoState.echoOpen ? 'open' : ''}">${disp(item.content || '')}</p>
      ${(item.links || []).length ? `<div class="ec-mini-links">${item.links.slice(0, 4).map((v) => `<button type="button" class="ec-mini-link poem-look" data-verse-id="${esc(v.verse_id || '')}" data-focus="${esc(v.quote || '')}">${disp(v.quote || '')}</button>`).join('')}</div>` : ''}
      <div class="ec-echo-acts">
        <button type="button" class="ec-btn" data-ec-echo="next">换一条</button>
        <button type="button" class="ec-btn" data-ec-echo="open">${echoState.echoOpen ? '收起' : '展开'}</button>
        ${asked ? '<button type="button" class="ec-linkbtn" data-ec-jump>这条里有你问过的话 → 去待续</button>' : ''}
      </div>
    </div>
  </div>`;
}

function ecRenderLinks(root, data) {
  if (!root) return;
  const items = data.items || [];
  if (!items.length) { root.innerHTML = ''; return; }
  root.innerHTML = `<div class="ec-sec ec-sub">
    <div class="sec-title"><span>你曾把这几句连在一起</span><em>答案的来处 · 点开看</em></div>
    ${items.map((g) => {
      const open = echoState.openLink === g.node_id;
      return `<div class="ec-card ec-lg ${open ? 'open' : ''}" style="padding:10px 12px;margin-bottom:7px">
        <button type="button" class="ec-lg-head" data-ec-link="${esc(g.node_id)}"><span class="ec-pend-meta">${esc(g.date || '')}</span><span class="ec-pend-meta">${g.links.length} 句${open ? ' ▴' : ' ▾'}</span></button>
        <p class="ec-lg-text">${disp(g.content || '')}</p>
        ${open ? `<div class="ec-lg-body">${g.links.map(ecVerseHtml).join('')}</div>` : ''}
      </div>`;
    }).join('')}
  </div>`;
}

function ecRenderTaste(root, data) {
  if (!root) return;
  const poets = data.poets || [];
  const themes = data.themes || [];
  if (!poets.length && !themes.length) { root.innerHTML = ''; return; }
  root.innerHTML = `<div class="ec-sec ec-sub">
    <div class="sec-title"><span>我的兴趣地图</span><em>自己写出的目录</em></div>
    <div class="ec-card" style="padding:11px 12px">
      <div class="ec-map">${poets.map((p) => `<button type="button" class="ec-poet" data-ec-poet="${esc(p.name)}">${disp(p.name)} ${p.count}</button>`).join('')}</div>
      ${themes.length ? `<p class="ec-themes">${themes.map((t) => disp(t.name)).join(' · ')}</p>` : ''}
    </div>
  </div>`;
}

function ecRenderNewbie(root, data) {
  if (!root) return;
  const items = data.items || [];
  if (!items.length) { root.innerHTML = ''; return; }
  const picks = items.filter((p) => /夫妻|心情|劳动/.test(p.question || '')).slice(0, 3);
  const list = picks.length ? picks : items.slice(0, 3);
  if (!echoState.nuPick || !list.some((p) => p.id === echoState.nuPick)) echoState.nuPick = list[0].id;
  const chosen = list.find((p) => p.id === echoState.nuPick) || list[0];

  let result = '';
  if (echoState.nuDone === 'answer' && echoState.nuAnswer) {
    const first = (chosen.answers || [])[0];
    result = `<div class="ec-sec"><div class="ec-card ec-result" style="padding:12px">
      <p class="ec-result-cap">你的回答已接上去</p>
      <p>${disp(echoState.nuAnswer)}</p>
      <p class="ec-pend-meta">和${disp(chosen.asker || '')}的问题「${disp(chosen.short || chosen.question)}」并列在同一条待续下</p>
    </div>
    ${first ? `<div class="ec-card ec-result" style="padding:12px"><p class="ec-result-cap">同时，古人应了你一句</p>${ecVerseHtml(first)}</div>` : ''}
    <div class="ec-lit">你写下的这句，也进入了你自己的<b>「旧句回响」</b>。第二次来，这里会用你自己的话接你。</div>
  </div>`;
  } else if (echoState.nuDone === 'ask' && echoState.nuResult) {
    const r = echoState.nuResult;
    result = `<div class="ec-sec">
      ${r.ancient ? `<div class="ec-card ec-result" style="padding:12px"><p class="ec-result-cap">古人的话</p>${ecVerseHtml(r.ancient)}</div>` : ''}
      ${r.old ? `<div class="ec-card ec-result" style="padding:12px"><p class="ec-result-cap">一个真人也这么写过</p><p>${disp(r.old.text)}</p><p class="ec-pend-meta">${disp(r.old.author || '')} · ${esc(r.old.date)}</p></div>` : `<div class="ec-empty">${disp(r.empty_text || '这里暂时只有一个人在写，你可以看看他都在想什么')}</div>`}
      ${r.old ? `<div class="ec-lit">你写下的这句，已经进入你的<b>「旧句回响」</b>。第二次来，这里会用你自己的话接你。</div>` : ''}
    </div>`;
  }

  echoState.openPend.add(String(chosen.id));
  root.innerHTML = `<div class="ec-sec" id="ec-pend-sec">
    <div class="sec-title"><span>先接一句</span><em>这里已经有人问过</em></div>
    <div class="ec-card ec-main">${list.map((p) => ecPendingHtml(p, p.id, true)).join('')}</div>
  </div>
  <div class="ec-sec ec-sub">
    <div class="sec-title"><span>或者，自己写一句</span><em>没有回响就诚实说空</em></div>
    <div class="ec-card ec-ask" style="padding:11px 12px">
      <textarea id="ec-ask-text" placeholder="今天想说点什么？">${esc(echoState.nuText)}</textarea>
      ${detectBoxHtml()}
      <div class="ec-echo-acts"><button type="button" class="ec-btn primary" data-ec-ask>写下来</button></div>
    </div>
  </div>
  ${result}`;
  ecBindDetects(root);
}

function ecBindDetects(root) {
  echoState.detects = {};
  root.querySelectorAll('.ec-reply-box').forEach((box) => {
    const ta = $('textarea', box);
    const key = ta && ta.dataset.ecReply;
    if (ta && key) echoState.detects[key] = bindDetectBox({ el: box, noteEl: ta });
  });
  const ask = $('#ec-ask-text', root);
  echoState.askDetect = ask ? bindDetectBox({ el: ask.closest('.ec-ask'), noteEl: ask }) : null;
}

async function ecLoad(body, myEpoch, isNew) {
  const root = $('#ec-root', body);
  if (!root) return;
  const [publicData, echoData, linksData, tasteData] = await Promise.all([
    api('/echo/pending').catch(() => ({ items: [] })),
    api('/me/echo').catch(() => ({ pool: [] })),
    api('/me/links').catch(() => ({ items: [] })),
    api('/me/taste').catch(() => ({ poets: [], themes: [] })),
  ]);
  if (epoch !== myEpoch) return;
  echoState.publicData = publicData;
  echoState.linksData = linksData;
  echoState.echoPool = echoData.pool || (echoData.item ? [echoData.item] : []);
  if (isNew) {
    root.innerHTML = '<div id="ec-new"></div>';
    ecRenderNewbie($('#ec-new', root), publicData);
    return;
  }
  const mine = await api('/me/pending').catch(() => ({ items: [], answered: 0 }));
  if (epoch !== myEpoch) return;
  root.innerHTML = '<div id="ec-main"></div><div id="ec-echo"></div><div id="ec-links"></div><div id="ec-taste"></div>';
  if (!echoState.openPend.size && mine.items?.length) echoState.openPend.add(String(mine.items[0].id));
  ecRenderMain($('#ec-main', root), mine);
  ecRenderEcho($('#ec-echo', root), echoData);
  ecRenderLinks($('#ec-links', root), linksData);
  ecRenderTaste($('#ec-taste', root), tasteData);
}

async function ecPostAnswer(questionNodeId, treeId, text, links = []) {
  if (!session.token) { toast('登录后即可接一句'); navigate('/me'); return false; }
  try {
    await api(`/trees/${encodeURIComponent(treeId)}/nodes`, {
      method: 'POST',
      body: {
        parent_id: questionNodeId,
        type: 'note',
        content: text,
        anchor_verse_id: '',
        verse_links: links || [],
        client_token: 'ec-' + questionNodeId + '-' + Date.now(),
      },
    });
    toast('已接上');
    return true;
  } catch (err) {
    toast(err.message || '补一句失败');
    return false;
  }
}

function ecHandleClick(event, body, myEpoch, isNew) {
  if (event.target.closest('[data-verse-id]')) return false;
  if (event.target.closest('[data-ec-topics]')) {
    plazaTab = 'topics';
    navigate('/discover');
    return true;
  }
  const tree = event.target.closest('[data-ec-tree]');
  if (tree) {
    event.preventDefault(); event.stopPropagation();
    navigate(`/tree/${encodeURIComponent(tree.dataset.ecTree)}`);
    return true;
  }
  const pend = event.target.closest('[data-ec-pend]');
  if (pend) {
    const key = String(pend.dataset.ecPend);
    if (echoState.openPend.has(key)) echoState.openPend.delete(key);
    else echoState.openPend.add(key);
    if (isNew) ecRenderNewbie($('#ec-new', body), echoState.publicData);
    else ecRenderMain($('#ec-main', body), echoState.mainData);
    return true;
  }
  const send = event.target.closest('[data-ec-send]');
  if (send) {
    const key = String(send.dataset.ecSend);
    const ta = $(`[data-ec-reply="${CSS.escape(key)}"]`, body);
    const val = ta ? ta.value.trim() : '';
    if (!val) { toast('先写一句'); return true; }
    const list = (isNew ? echoState.publicData?.items : echoState.mainData?.items) || [];
    const p = list.find((x) => String(x.id) === String(key));
    if (!p) return true;
    const links = echoState.detects && echoState.detects[key] ? echoState.detects[key].links() : [];
    if (isNew) {
      ecPostAnswer(p.question_node_id, p.tree_id, val, links).then((ok) => {
        if (!ok) return;
        echoState.nuDone = 'answer';
        echoState.nuAnswer = val;
        echoState.nuItem = p;
        echoState.openPend.add(String(p.id));
        ecRenderNewbie($('#ec-new', body), echoState.publicData);
      });
    } else {
      ecPostAnswer(p.question_node_id, p.tree_id, val, links).then((ok) => {
        if (ok) ecLoad(body, myEpoch, false);
      });
    }
    return true;
  }
  const echoAct = event.target.closest('[data-ec-echo]');
  if (echoAct) {
    if (echoAct.dataset.ecEcho === 'next') echoState.echoIdx++;
    else echoState.echoOpen = !echoState.echoOpen;
    ecRenderEcho($('#ec-echo', body), {});
    return true;
  }
  if (event.target.closest('[data-ec-jump]')) {
    plazaTab = 'topics';
    navigate('/discover');
    return true;
  }
  const link = event.target.closest('[data-ec-link]');
  if (link) {
    echoState.openLink = echoState.openLink === link.dataset.ecLink ? '' : link.dataset.ecLink;
    ecRenderLinks($('#ec-links', body), echoState.linksData || {});
    return true;
  }
  const poet = event.target.closest('[data-ec-poet]');
  if (poet) { toast(`你为「${poet.dataset.ecPoet}」写下过自己的记录`); return true; }
  if (event.target.closest('[data-ec-ask]')) {
    const ta = $('#ec-ask-text', body);
    const val = ta ? ta.value.trim() : '';
    if (!val) { toast('先写一句'); return true; }
    echoState.nuText = val;
    api('/echo/first?q=' + encodeURIComponent(val), { token: '' })
      .then((res) => {
        echoState.nuDone = 'ask';
        echoState.nuResult = res;
        ecRenderNewbie($('#ec-new', body), echoState.publicData);
      })
      .catch(() => toast('稍后再试'));
    return true;
  }
  return false;
}

// 树下待续入口：只在该问题所属树出现，不动诗卡与原有回复排版。
async function ecRenderTreePend(treeId, slot) {
  if (!slot) return;
  try {
    const data = await api('/echo/pending?tree_id=' + encodeURIComponent(treeId));
    const items = (data.items || []).slice(0, 2);
    if (!items.length) return;
    const draw = () => {
      slot.innerHTML = `<div class="ec-card ec-main ec-tree-card">
        <div class="ec-tree-head"><b>待续的话题</b><span class="ec-pend-meta">这条树下有人问过</span></div>
        ${items.map((p, i) => ecPendingHtml(p, 'tree-' + i, true)).join('')}
      </div>`;
    };
    draw();
    slot.onclick = (event) => {
      if (event.target.closest('[data-verse-id]')) return;
      const pend = event.target.closest('[data-ec-pend]');
      if (pend) {
        const key = String(pend.dataset.ecPend);
        if (echoState.openPend.has(key)) echoState.openPend.delete(key);
        else echoState.openPend.add(key);
        draw();
        return;
      }
      const send = event.target.closest('[data-ec-send]');
      if (send) {
        const i = Number(send.dataset.ecSend.replace('tree-', ''));
        const p = items[i];
        const ta = $(`[data-ec-reply="${CSS.escape(send.dataset.ecSend)}"]`, slot);
        const val = ta ? ta.value.trim() : '';
        if (!val) { toast('先写一句'); return; }
        ecPostAnswer(p.question_node_id, p.tree_id, val).then((ok) => {
          if (ok) api(`/trees/${encodeURIComponent(treeId)}`).then((t) => {
            if (activeTree && activeTree.id === t.id) drawTree(t, 'public');
          }).catch(() => {});
        });
      }
    };
  } catch (_) {}
}

initPWA();
syncScript();
syncTheme();
route();
pingActivity();
maybeAutoShowOnboarding();
promptNewVersionOnLaunch();
