/* 诗词互联 · 页面原型与手机端交互（无构建、原生 ES 模块） */

const API = '/api/v1';

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const viewEl = $('#view');
const topbarEl = $('#topbar');
const toastEl = $('#toast');

const session = {
  token: localStorage.getItem('shici.token') || '',
  user: readJSON('shici.user'),
};

let epoch = 0;
let toastTimer = 0;

/* ---------- 基础工具 ---------- */

function readJSON(key) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function clearSession() {
  session.token = '';
  session.user = null;
  localStorage.removeItem('shici.token');
  localStorage.removeItem('shici.user');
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

function truncate(value, max) {
  const chars = Array.from(String(value || ''));
  return chars.length > max ? `${chars.slice(0, max).join('')}…` : chars.join('');
}

function initials(name) {
  const chars = Array.from(String(name || '').trim());
  return chars[0] || '诗';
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
  const number = Number(value || 0);
  return number.toLocaleString('zh-CN');
}

function makeToken() {
  if (window.crypto && crypto.randomUUID) {
    return `c_${crypto.randomUUID().replace(/-/g, '').slice(0, 18)}`;
  }
  return `c_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`;
}

const MATCH_LABEL = {
  exact: '精确',
  prefix: '前缀',
  contains: '包含',
  variant: '异文',
  poem: '诗名/作者',
  fallback: '热门推荐',
};

/* ---------- 接口 ---------- */

async function api(path, { method = 'GET', body, token = session.token } = {}) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(`${API}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error('网络连接失败，请确认服务已启动');
  }

  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && token) clearSession();
    const error = new Error(
      (data && data.error && data.error.message) || `请求失败（${response.status}）`,
    );
    error.status = response.status;
    error.code = data && data.error ? data.error.code : undefined;
    error.details = data && data.error ? data.error.details : undefined;
    throw error;
  }
  return data;
}

/* ---------- 通用视图 ---------- */

function loading(label = '载入中…') {
  return `<div class="loading"><span class="spinner"></span>${esc(label)}</div>`;
}

function emptyState({ mark = '诗', title = '暂无内容', text = '', cta = '', href = '' } = {}) {
  return `<div class="empty-state">
    <span class="empty-mark">${esc(mark)}</span>
    <h3>${esc(title)}</h3>
    ${text ? `<p>${esc(text)}</p>` : ''}
    ${cta && href ? `<a class="ghost-primary" href="${href}">${esc(cta)}</a>` : ''}
  </div>`;
}

function errorView(message) {
  return `<div class="empty-state">
    <span class="empty-mark">!</span>
    <h3>没有读到内容</h3>
    <p>${esc(message || '请稍后重试')}</p>
  </div>`;
}

function toast(message) {
  toastEl.textContent = message;
  toastEl.hidden = false;
  requestAnimationFrame(() => toastEl.classList.add('show'));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastEl.classList.remove('show');
    setTimeout(() => {
      toastEl.hidden = true;
    }, 220);
  }, 2200);
}

/* ---------- 路由 ---------- */

function parseHash() {
  const raw = (location.hash || '#/').slice(1) || '/';
  const [path, queryString = ''] = raw.split('?');
  return { path: path || '/', query: new URLSearchParams(queryString) };
}

function navigate(path) {
  const target = path.startsWith('#') ? path : `#${path}`;
  if (location.hash === target) {
    route();
  } else {
    location.hash = target;
  }
}

function setActiveTab(path) {
  const tab = path === '/'
    ? 'home'
    : path.startsWith('/new')
      ? 'new'
      : path.startsWith('/journal')
        ? 'journal'
        : path.startsWith('/me')
          ? 'me'
          : '';
  $$('.tab').forEach((el) => {
    el.classList.toggle('active', el.dataset.tab === tab);
  });
}

function goBack() {
  if (history.length > 1) history.back();
  else navigate('/');
}

function renderTopbar(title, { back = true, right = '' } = {}) {
  topbarEl.innerHTML = `<div class="topbar-inner">
    ${back
      ? `<button class="icon-btn" data-back aria-label="返回"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg></button>`
      : '<span class="topbar-spacer"></span>'}
    <div class="topbar-title">${esc(title)}</div>
    <div class="topbar-right">${right}</div>
  </div>`;
  const backBtn = $('[data-back]', topbarEl);
  if (backBtn) backBtn.onclick = goBack;
}

async function route(options = {}) {
  const myEpoch = ++epoch;
  const { path, query } = parseHash();

  if (!options.keepScroll) window.scrollTo(0, 0);
  topbarEl.innerHTML = '';
  viewEl.onclick = null;
  setActiveTab(path);

  try {
    if (path === '/' || path === '') {
      await renderHome(myEpoch);
    } else if (path.startsWith('/theme/')) {
      await renderTheme(decodeURIComponent(path.slice('/theme/'.length)), myEpoch);
    } else if (path.startsWith('/tree/')) {
      await renderTree(decodeURIComponent(path.slice('/tree/'.length)), query, myEpoch);
    } else if (path === '/journal') {
      await renderJournal(myEpoch);
    } else if (path === '/new') {
      await renderNew(myEpoch);
    } else if (path === '/me') {
      await renderMe(myEpoch);
    } else {
      document.body.dataset.page = 'notfound';
      viewEl.innerHTML = emptyState({
        mark: '迷',
        title: '页面不存在',
        text: '链接可能已经失效，回到主题榜看看吧。',
        cta: '回到主题榜',
        href: '#/',
      });
    }
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = errorView(error.message);
  }
}

async function refreshCurrent() {
  const y = window.scrollY;
  await route({ keepScroll: true });
  requestAnimationFrame(() => window.scrollTo(0, y));
}

/* ---------- 首页 · 今日主题榜 ---------- */

async function renderHome(myEpoch) {
  document.body.dataset.page = 'home';
  topbarEl.innerHTML = '';
  const nickname = session.user ? session.user.nickname : '登录';

  viewEl.innerHTML = `<div class="page-enter">
    <section class="hero">
      <div class="hero-top">
        <span class="brand">诗词互联</span>
        <a class="user-pill" href="#/me">${esc(nickname)}</a>
      </div>
      <h1 class="hero-title">今日主题榜</h1>
      <div class="hero-meta" id="hero-meta">正在读取最近结算…</div>
      <div class="hero-foot">
        <span class="chip">回复 × 0.6</span>
        <span class="chip">参与 × 0.4</span>
        <span class="chip accent">空树不进榜</span>
      </div>
    </section>

    <div class="section-label"><h2>今日主题</h2><small>按热度排序</small></div>
    <div id="rank-area">${loading('读取榜单…')}</div>

    <a class="start-cta" href="#/new">
      <h3>从一句诗开始</h3>
      <p>写下此刻的想法，系统推荐三句诗作为树根，把联想一层层留下来。</p>
    </a>
    <p class="rule-note">主题由诗句意象聚类生成，每日结算一次，仅统计公开可见回复。热度 = 回复数 × 0.6 + 独立参与作者数 × 0.4。</p>
  </div>`;

  try {
    const [rank, themes] = await Promise.all([
      api('/rank/daily?limit=20'),
      api('/themes?limit=100'),
    ]);
    if (epoch !== myEpoch) return;

    const meta = $('#hero-meta');
    meta.textContent = rank.date
      ? `${rank.date}${rank.settled_at ? ` · 结算于 ${fmtTime(rank.settled_at)}` : ''}`
      : '尚未结算';

    const area = $('#rank-area');
    const tagsById = new Map(
      ((themes && themes.items) || []).map((item) => [item.theme_id, item.imagery_tags || []]),
    );

    if (!rank.items || rank.items.length === 0) {
      area.innerHTML = emptyState({
        mark: '榜',
        title: '今日尚无榜单',
        text: '服务端执行 python3 scripts/settle_daily.py 后，主题榜会出现在这里。',
      });
      return;
    }

    area.innerHTML = `<div class="rank-list">${rank.items
      .map((item) => rankCard(item, tagsById.get(item.theme.id) || []))
      .join('')}</div>`;
  } catch (error) {
    if (epoch !== myEpoch) return;
    $('#rank-area').innerHTML = errorView(error.message);
  }
}

function rankCard(item, tags) {
  const theme = item.theme || {};
  return `<a class="rank-card" href="#/theme/${encodeURIComponent(theme.id)}">
    <span class="rank-no">${pad2(item.rank)}</span>
    <div class="rank-body">
      <div class="rank-title">${esc(theme.name)}</div>
      <div class="rank-tags">${(tags || []).map((tag) => `<span class="tag">${esc(tag)}</span>`).join('')}</div>
      <div class="rank-meta">${fmtNumber(item.replies)} 条公开回复 · ${fmtNumber(item.participants)} 位参与者</div>
    </div>
    <div class="rank-score"><b>${Number(item.score).toFixed(1)}</b><span>热度</span></div>
  </a>`;
}

/* ---------- 主题页 ---------- */

async function renderTheme(themeId, myEpoch) {
  document.body.dataset.page = 'theme';
  renderTopbar('主题');
  viewEl.innerHTML = loading('载入主题…');

  try {
    const theme = await api(`/themes/${encodeURIComponent(themeId)}`);
    if (epoch !== myEpoch) return;

    const trees = theme.trees || [];
    viewEl.innerHTML = `<div class="page-enter">
      <section class="theme-hero">
        <div class="theme-kicker">THEME · ${esc(theme.date || '')}</div>
        <h1 class="theme-name">${esc(theme.name)}</h1>
        <div class="theme-tags">${(theme.imagery_tags || [])
          .map((tag) => `<span class="tag">${esc(tag)}</span>`)
          .join('')}</div>
        <div class="theme-date">${trees.length} 棵树参与 · ${theme.status === 'published' ? '已发布' : esc(theme.status)}</div>
      </section>

      <div class="section-label"><h2>参与主题的树</h2><small>按关联度排序</small></div>
      ${trees.length
        ? `<div class="tree-list">${trees.map(treeItem).join('')}</div>`
        : emptyState({
            mark: '树',
            title: '还没有树',
            text: '这个主题下暂时没有公开回复的树，去新起点种下第一棵吧。',
            cta: '去新起点',
            href: '#/new',
          })}
    </div>`;
  } catch (error) {
    if (epoch !== myEpoch) return;
    viewEl.innerHTML = errorView(error.message);
  }
}

function treeItem(tree) {
  const root = tree.root || {};
  const weight = Math.max(0, Math.min(1, Number(tree.weight) || 0));
  return `<a class="tree-item" href="#/tree/${encodeURIComponent(tree.tree_id)}">
    <div class="tree-item-head">
      <span class="tree-item-title">${esc(root.title || '未题')}</span>
      <span class="tree-item-author">${esc(root.author || '佚名')}</span>
    </div>
    <p class="tree-item-quote">「${esc(root.content || '')}」</p>
    <div class="tree-item-meta">
      <span>${fmtNumber(tree.public_nodes)} 条公开回复</span>
      <span>最近 ${fmtTime(tree.last_active_at)}</span>
    </div>
    <div class="weight-meter"><i style="width:${Math.round(weight * 100)}%"></i></div>
  </a>`;
}

/* ---------- 树页（公共 / 树主） ---------- */

async function renderTree(treeId, query, myEpoch) {
  document.body.dataset.page = 'tree';
  const wantOwner = query.get('view') === 'owner';
  renderTopbar('树页');
  viewEl.innerHTML = loading('载入树…');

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
    viewEl.innerHTML = errorView(error.message);
    return;
  }

  if (epoch !== myEpoch) return;
  drawTree(tree, viewMode);
}

function drawTree(tree, viewMode) {
  const isOwner = Boolean(tree.permissions && tree.permissions.can_set_visibility);
  const otherView = viewMode === 'owner' ? 'public' : 'owner';
  const right = isOwner
    ? `<a class="text-btn" href="#/tree/${encodeURIComponent(tree.id)}${otherView === 'owner' ? '?view=owner' : ''}">${viewMode === 'owner' ? '公共视图' : '树主视图'}</a>`
    : '';
  renderTopbar('树页', { right });

  const root = tree.root || {};
  const stats = tree.stats || {};
  const paragraphs = Array.isArray(root.paragraphs) ? root.paragraphs : [];
  const nodes = Array.isArray(tree.nodes) ? tree.nodes : [];
  const inRank = Boolean(stats.in_rank);

  viewEl.innerHTML = `<div class="page-enter">
    <section class="root-card">
      <div class="root-kicker">诗根 · 树的起点</div>
      <h1 class="root-title">${esc(root.title || '未题')}</h1>
      <div class="root-author">${esc([root.dynasty, root.author].filter(Boolean).join(' · ') || '佚名')}</div>
      <div class="root-lines">${paragraphs.length
        ? paragraphs.map((line) => `<p>${esc(line)}</p>`).join('')
        : '<p>诗库中暂未找到原文。</p>'}</div>
      <div class="root-badges">
        <span class="badge">公开 · 永久</span>
        <span class="badge ${inRank ? 'green' : 'dim'}">${inRank ? '已参与主题榜' : '空树 · 暂不进榜'}</span>
        <span class="badge ${tree.visibility === 'private' ? 'red' : 'dim'}">${tree.visibility === 'private' ? '私密树' : '公开树'}</span>
      </div>
    </section>

    <div class="stats-strip">
      <div class="stat"><b>${fmtNumber(stats.public_nodes)}</b><span>公开回复</span></div>
      <div class="stat"><b>${fmtNumber(stats.participants)}</b><span>参与作者</span></div>
      <div class="stat"><b>${esc(shortTime(stats.last_active_at))}</b><span>最近活跃</span></div>
    </div>

    ${isOwner ? ownerPanel(tree) : ''}

    <section class="nodes-section">
      <div class="nodes-head">
        <h2>${viewMode === 'owner' ? '树主视图' : '公共脉络'}</h2>
        <small>${nodes.length} 条节点${viewMode === 'owner' ? ' · 含已折叠' : ''}</small>
      </div>
      ${nodes.length
        ? `<div class="node-list">${nodes.map((node) => nodeCard(node, tree, viewMode)).join('')}</div>`
        : `<div class="empty-nodes">${tree.permissions && tree.permissions.can_reply ? '还没有人接力，写下第一条吧。' : '这棵树还没有公开回复。'}</div>`}
    </section>
  </div>
  ${replyDock(tree)}`;

  bindTreeActions(tree, viewMode);
}

function ownerPanel(tree) {
  return `<section class="owner-panel">
    <div>
      <b>可见性</b>
      <small>私密仅隐藏你作为树主的节点，他人接力保持公开。</small>
    </div>
    <div class="segmented" data-visibility>
      <button data-vis="public" class="${tree.visibility === 'public' ? 'active' : ''}">公开</button>
      <button data-vis="private" class="${tree.visibility === 'private' ? 'active' : ''}">私密</button>
    </div>
  </section>`;
}

function replyDock(tree) {
  if (tree.permissions && tree.permissions.can_reply) {
    return `<div class="reply-dock">
      <button class="reply-dock-btn" data-act="reply-root">写下此刻的想法…</button>
      <button class="reply-dock-cta" data-act="reply-root">接力</button>
    </div>`;
  }
  if (!session.token) {
    return `<div class="reply-dock">
      <span class="reply-dock-note">登录后即可参与接力</span>
      <a class="reply-dock-cta" href="#/me">去登录</a>
    </div>`;
  }
  return `<div class="reply-dock"><span class="reply-dock-note">私密树不接受外部接力</span></div>`;
}

function nodeCard(node, tree, viewMode) {
  const depth = Math.max(0, Math.min(6, (Number(node.depth) || 1) - 1));
  const folded = Boolean(node.folded);
  const isRef = node.type === 'reference';
  const anchor = node.anchor || {};
  const perms = node.permissions || {};

  const anchorBits = [];
  if (anchor.content) anchorBits.push(`「${esc(anchor.content)}」`);
  if (anchor.author) anchorBits.push(esc(anchor.author));
  if (anchor.title) anchorBits.push(`《${esc(anchor.title)}》`);
  const anchorLine = anchorBits.join(' ');

  const actions = [];
  if (tree.permissions && tree.permissions.can_reply) {
    actions.push(`<button class="ghost-btn" data-act="reply" data-id="${esc(node.id)}">回复</button>`);
  }
  if (viewMode === 'owner' && node.status === 'hidden_by_owner') {
    actions.push(`<button class="ghost-btn" data-act="unhide" data-id="${esc(node.id)}">展开</button>`);
  } else if (perms.can_hide) {
    actions.push(`<button class="ghost-btn" data-act="hide" data-id="${esc(node.id)}">折叠</button>`);
  }
  if (perms.can_delete) {
    actions.push(`<button class="ghost-btn danger" data-act="delete" data-id="${esc(node.id)}">删除</button>`);
  }

  const badges = [];
  if (node.via_hidden) badges.push('<span class="badge red">上浮 · 接自已隐藏内容</span>');
  if (folded) badges.push('<span class="badge dim">已折叠 · 公共视图不可见</span>');
  if (node.has_lifted_descendants) badges.push('<span class="badge">后代已上浮</span>');

  return `<article class="node${folded ? ' folded' : ''}" style="--depth:${depth}" data-node="${esc(node.id)}">
    <div class="node-card">
      <header class="node-head">
        <span class="avatar">${esc(initials(node.author && node.author.nickname))}</span>
        <span class="node-author">${esc(node.author ? node.author.nickname : '匿名')}</span>
        <span class="type-tag ${isRef ? 'reference' : 'note'}">${isRef ? '引诗' : '笔记'}</span>
        <time class="node-time">${fmtTime(node.created_at)}</time>
      </header>
      <p class="node-content${!node.content && isRef ? ' reference-only' : ''}">${node.content
        ? esc(node.content)
        : isRef
          ? '（引诗）'
          : ''}</p>
      ${anchorLine ? `<div class="node-anchor">${anchorLine}</div>` : ''}
      <div class="node-foot">
        ${badges.join('')}
        <div class="node-actions">${actions.join('')}</div>
      </div>
    </div>
  </article>`;
}

function bindTreeActions(tree, viewMode) {
  viewEl.onclick = async (event) => {
    const visBtn = event.target.closest('[data-vis]');
    if (visBtn) {
      const target = visBtn.dataset.vis;
      if (target === tree.visibility) return;
      try {
        await api(`/trees/${encodeURIComponent(tree.id)}`, {
          method: 'PATCH',
          body: { visibility: target },
        });
        toast(target === 'private' ? '已转为私密' : '已转为公开');
        refreshCurrent();
      } catch (error) {
        toast(error.message);
      }
      return;
    }

    const btn = event.target.closest('[data-act]');
    if (!btn) return;

    const act = btn.dataset.act;
    const nodeId = btn.dataset.id;
    const node = nodeId ? (tree.nodes || []).find((item) => item.id === nodeId) : null;

    if (act === 'reply-root') {
      openReplySheet({ tree, parent: null, onDone: refreshCurrent });
      return;
    }
    if (act === 'reply' && node) {
      openReplySheet({ tree, parent: node, onDone: refreshCurrent });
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
  };
}

/* ---------- 手账 ---------- */

async function renderJournal(myEpoch) {
  document.body.dataset.page = 'journal';
  renderTopbar('手账', { back: false });

  if (!session.token) {
    viewEl.innerHTML = loginWall('登录后查看手账', '手账聚合你所有的树，按最近活跃排序，可随时切换公开或私密。');
    bindLoginForm(() => route());
    return;
  }

  const nickname = session.user ? session.user.nickname : '';
  viewEl.innerHTML = `<div class="page-enter">
    <div class="journal-head">
      <div>
        <h1>我的手账</h1>
        <p>${esc(nickname)} · 一路聊下来的轨迹</p>
      </div>
      <a class="text-btn" href="#/new">＋ 新起点</a>
    </div>

    <div class="journal-controls">
      <div class="segmented" data-sort>
        <button data-sort-val="active" class="active">最近活跃</button>
        <button data-sort-val="created">最新创建</button>
      </div>
      <div class="segmented" data-filter>
        <button data-filter-val="" class="active">全部</button>
        <button data-filter-val="public">公开</button>
        <button data-filter-val="private">私密</button>
      </div>
    </div>

    <div class="journal-list" id="journal-list"></div>
    <div id="journal-more"></div>
  </div>`;

  const state = { sort: 'active', visibility: '', cursor: null, loading: false, ended: false };

  async function load(reset) {
    if (state.loading) return;
    state.loading = true;
    const list = $('#journal-list');
    const more = $('#journal-more');

    if (reset) {
      state.cursor = null;
      state.ended = false;
      list.innerHTML = loading('载入手账…');
      more.innerHTML = '';
    } else {
      more.innerHTML = '<button class="load-more" disabled>载入中…</button>';
    }

    try {
      const params = new URLSearchParams({ sort: state.sort, limit: '10' });
      if (state.visibility) params.set('visibility', state.visibility);
      if (state.cursor) params.set('cursor', state.cursor);

      const data = await api(`/me/trees?${params.toString()}`);
      if (epoch !== myEpoch) return;

      if (reset) list.innerHTML = '';
      const items = data.items || [];
      if (items.length === 0) {
        state.ended = true;
        more.innerHTML = '';
        if (reset) {
          list.innerHTML = emptyState({
            mark: '账',
            title: '还没有树',
            text: state.visibility
              ? '当前筛选下没有树，换个筛选看看。'
              : '去新起点，从一句诗开始记录吧。',
            cta: '去新起点',
            href: '#/new',
          });
        }
        return;
      }

      const html = items.map(journalCard).join('');
      if (reset) list.innerHTML = html;
      else list.insertAdjacentHTML('beforeend', html);

      state.cursor = data.next_cursor;
      state.ended = !data.next_cursor;
      more.innerHTML = state.ended ? '' : '<button class="load-more" data-load-more>加载更多</button>';
    } catch (error) {
      if (epoch !== myEpoch) return;
      if (reset) list.innerHTML = errorView(error.message);
      else more.innerHTML = '<button class="load-more" data-load-more>重试</button>';
    } finally {
      state.loading = false;
    }
  }

  viewEl.onclick = async (event) => {
    const sortBtn = event.target.closest('[data-sort-val]');
    if (sortBtn) {
      state.sort = sortBtn.dataset.sortVal;
      $$('[data-sort-val]', viewEl).forEach((el) => {
        el.classList.toggle('active', el === sortBtn);
      });
      load(true);
      return;
    }

    const filterBtn = event.target.closest('[data-filter-val]');
    if (filterBtn) {
      state.visibility = filterBtn.dataset.filterVal;
      $$('[data-filter-val]', viewEl).forEach((el) => {
        el.classList.toggle('active', el === filterBtn);
      });
      load(true);
      return;
    }

    const moreBtn = event.target.closest('[data-load-more]');
    if (moreBtn) {
      load(false);
      return;
    }

    const visWrap = event.target.closest('[data-journal-vis]');
    if (visWrap) {
      const visBtn = event.target.closest('[data-vis-val]');
      if (!visBtn) return;
      const target = visBtn.dataset.visVal;
      const treeId = visWrap.dataset.journalVis;
      try {
        await api(`/trees/${encodeURIComponent(treeId)}`, {
          method: 'PATCH',
          body: { visibility: target },
        });
        toast(target === 'private' ? '已转为私密' : '已转为公开');
        load(true);
      } catch (error) {
        toast(error.message);
      }
      return;
    }

    const openBtn = event.target.closest('[data-open-tree]');
    if (openBtn) {
      navigate(`/tree/${encodeURIComponent(openBtn.dataset.openTree)}?view=owner`);
    }
  };

  await load(true);
}

function journalCard(tree) {
  const root = tree.root || {};
  const stats = tree.stats || {};
  const lines = Array.isArray(root.paragraphs) ? root.paragraphs : [];
  const canSwitch = Boolean(tree.permissions && tree.permissions.can_set_visibility);
  const privateTree = tree.visibility === 'private';
  const disabled = canSwitch ? '' : 'disabled';

  return `<article class="journal-card">
    <div class="journal-card-top" data-open-tree="${esc(tree.id)}">
      <div>
        <div class="journal-title">${esc(root.title || '未题')}</div>
        <div class="journal-author">${esc(root.author || '佚名')}${root.dynasty ? ` · ${esc(root.dynasty)}` : ''}</div>
      </div>
      <span class="badge ${privateTree ? 'red' : 'green'}">${privateTree ? '私密' : '公开'}</span>
    </div>
    <p class="journal-excerpt" data-open-tree="${esc(tree.id)}">「${esc(lines[0] || '')}」</p>
    <div class="journal-meta">
      <span>${fmtNumber(stats.public_nodes)} 条公开回复</span>
      <span>${fmtNumber(stats.participants)} 人参与</span>
      <span>${stats.in_rank ? '已进榜' : '空树'}</span>
      <span>最近 ${fmtTime(stats.last_active_at)}</span>
    </div>
    <div class="journal-foot">
      <div class="segmented" data-journal-vis="${esc(tree.id)}">
        <button data-vis-val="public" class="${privateTree ? '' : 'active'}" ${disabled}>公开</button>
        <button data-vis-val="private" class="${privateTree ? 'active' : ''}" ${disabled}>私密</button>
      </div>
      <span class="journal-open" data-open-tree="${esc(tree.id)}">进入树页 →</span>
    </div>
  </article>`;
}

/* ---------- 新起点 ---------- */

async function renderNew(myEpoch) {
  document.body.dataset.page = 'new';
  renderTopbar('新起点');

  if (!session.token) {
    viewEl.innerHTML = loginWall('登录后开始一棵新树', '从一句诗开始，把你的想法留在树下。');
    bindLoginForm(() => route());
    return;
  }

  viewEl.innerHTML = `<div class="page-enter">
    <section class="form-card">
      <h2>此刻想到什么？</h2>
      <p class="hint">写下任意一段文字，系统会从诗库推荐三句候选。必须选定一句诗，才能种下这棵树。</p>
      <textarea class="input" id="seed-text" maxlength="200" placeholder="例如：今晚月亮很亮，想起家里"></textarea>
      <button class="primary-btn" id="ask-suggestions">推荐诗句</button>
      <div id="suggest-area"></div>
    </section>
    <div id="create-area"></div>
    <p class="rule-note">根永远是这首诗：公开、不可变、不可删。之后所有回应都从这里长出来。</p>
  </div>`;

  const state = { selected: null, results: [], visibility: 'public' };

  viewEl.onclick = async (event) => {
    if (event.target.closest('#ask-suggestions')) {
      const button = $('#ask-suggestions');
      const text = $('#seed-text').value.trim();
      if (!text) {
        toast('先写点什么');
        $('#seed-text').focus();
        return;
      }
      button.disabled = true;
      button.textContent = '召回中…';
      try {
        const data = await api('/trees/suggestions', {
          method: 'POST',
          body: { text, limit: 3 },
        });
        if (epoch !== myEpoch) return;
        state.selected = null;
        state.results = data.items || [];
        renderSuggestions(data, state, myEpoch);
      } catch (error) {
        toast(error.message);
      } finally {
        if (epoch === myEpoch) {
          button.disabled = false;
          button.textContent = '推荐诗句';
        }
      }
      return;
    }

    const resultBtn = event.target.closest('[data-result]');
    if (resultBtn) {
      const index = Number(resultBtn.dataset.result);
      state.selected = state.results[index] || null;
      $$('[data-result]', viewEl).forEach((el) => {
        el.classList.toggle('selected', el === resultBtn);
      });
      const createBtn = $('#create-tree');
      if (createBtn) createBtn.disabled = !state.selected;
      return;
    }

    const visBtn = event.target.closest('[data-new-vis] [data-vis-val]');
    if (visBtn) {
      state.visibility = visBtn.dataset.visVal;
      $$('[data-new-vis] [data-vis-val]', viewEl).forEach((el) => {
        el.classList.toggle('active', el === visBtn);
      });
      return;
    }

    if (event.target.closest('#create-tree')) {
      if (!state.selected) {
        toast('请先选定一句诗');
        return;
      }
      const button = $('#create-tree');
      button.disabled = true;
      button.textContent = '种树中…';
      try {
        const tree = await api('/trees', {
          method: 'POST',
          body: { root_verse_id: state.selected.verse_id, visibility: state.visibility },
        });
        toast('树已种下');
        navigate(`/tree/${encodeURIComponent(tree.id)}?view=owner`);
      } catch (error) {
        toast(error.message);
        button.disabled = false;
        button.textContent = '以此建树';
      }
    }
  };
}

function renderSuggestions(data, state, myEpoch) {
  const area = $('#suggest-area');
  const createArea = $('#create-area');
  if (!area || epoch !== myEpoch) return;

  const terms = data.terms || [];
  const items = state.results;

  area.innerHTML = `<div class="results">
    ${terms.length ? `<div class="terms">${terms.map((term) => `<span class="chip">${esc(term)}</span>`).join('')}</div>` : ''}
    ${items.map((item, index) => resultCard(item, index)).join('')}
  </div>`;

  createArea.innerHTML = `<section class="form-card" style="margin-top:16px">
    <div class="field-row">
      <span>初始可见性</span>
      <div class="segmented" data-new-vis>
        <button data-vis-val="public" class="${state.visibility === 'public' ? 'active' : ''}">公开</button>
        <button data-vis-val="private" class="${state.visibility === 'private' ? 'active' : ''}">私密</button>
      </div>
    </div>
    <button class="primary-btn" id="create-tree" disabled>以此建树</button>
    <p class="login-note">选定上方任意一句后即可建树。私密树只隐藏你自己的节点，他人接力仍公开。</p>
  </section>`;
}

function resultCard(item, index) {
  const label = MATCH_LABEL[item.match] || item.match || '推荐';
  return `<button class="result-card" data-result="${index}">
    <span class="result-mark">✓</span>
    <span class="result-body">
      <span class="result-verse">${esc(item.content)}</span>
      <span class="result-meta">
        <span>${esc(item.author)}《${esc(item.title)}》</span>
        <span class="match-tag ${item.match === 'fallback' ? 'fallback' : ''}">${esc(label)}</span>
      </span>
    </span>
  </button>`;
}

/* ---------- 我的 ---------- */

async function renderMe(myEpoch) {
  document.body.dataset.page = 'me';
  renderTopbar('我的');

  if (!session.user) {
    viewEl.innerHTML = `<div class="page-enter">
      ${loginWall('登录', '开发态登录：输入昵称即可进入。正式版本会替换为 OAuth。')}
      <div class="health-card" id="health-card"><h3>服务状态</h3><div class="health-grid"><div>读取中…</div></div></div>
    </div>`;
    bindLoginForm(() => route());
    fillHealth(myEpoch);
    return;
  }

  viewEl.innerHTML = `<div class="page-enter">
    <section class="profile-card">
      <div class="profile-avatar">${esc(initials(session.user.nickname))}</div>
      <div>
        <div class="profile-name">${esc(session.user.nickname)}</div>
        <div class="profile-id">${esc(session.user.id)}</div>
      </div>
    </section>

    <div class="menu-list">
      <a class="menu-item" href="#/journal"><span>我的手账</span><small>所有树 · 聚合视图 →</small></a>
      <a class="menu-item" href="#/new"><span>新起点</span><small>从一句诗开始 →</small></a>
      <a class="menu-item" href="#/"><span>今日主题榜</span><small>看看别人在聊什么 →</small></a>
    </div>

    <div class="health-card" id="health-card"><h3>服务状态</h3><div class="health-grid"><div>读取中…</div></div></div>
    <button class="ghost-primary" id="logout">退出登录</button>
    <p class="login-note">开发态凭证只保存在本机浏览器，不写入仓库。</p>
  </div>`;

  $('#logout').onclick = () => {
    clearSession();
    toast('已退出');
    navigate('/');
  };

  fillHealth(myEpoch);
}

async function fillHealth(myEpoch) {
  try {
    const health = await api('/health', { token: '' });
    if (epoch !== myEpoch) return;
    const card = $('#health-card');
    if (!card) return;
    card.innerHTML = `<h3>服务状态</h3>
      <div class="health-grid">
        <div><b>${esc(health.version)}</b>版本</div>
        <div><b>${fmtNumber(health.db && health.db.poems)}</b>首诗</div>
        <div><b>${fmtNumber(health.db && health.db.verses)}</b>句诗</div>
        <div><b>${health.settled_date ? esc(health.settled_date) : '未结算'}</b>最近结算</div>
      </div>`;
  } catch (error) {
    const card = $('#health-card');
    if (card && epoch === myEpoch) {
      card.innerHTML = `<h3>服务状态</h3><div class="health-grid"><div>${esc(error.message)}</div></div>`;
    }
  }
}

/* ---------- 登录 ---------- */

function loginWall(title, text) {
  return `<div class="login-card page-enter">
    <h2>${esc(title)}</h2>
    <p>${esc(text)}</p>
    <input class="input" id="login-nickname" maxlength="64" placeholder="给自己起个昵称">
    <button class="primary-btn" id="login-submit">进入</button>
    <div class="form-error" id="login-error"></div>
    <p class="login-note">开发态登录需服务端以 DEV_AUTH=1 启动；正式版本将替换为 OAuth。</p>
  </div>`;
}

function bindLoginForm(onSuccess) {
  const input = $('#login-nickname');
  const submit = $('#login-submit');
  const errorBox = $('#login-error');
  if (!input || !submit) return;

  const run = async () => {
    const nickname = input.value.trim();
    if (!nickname) {
      errorBox.textContent = '请输入昵称';
      return;
    }
    submit.disabled = true;
    submit.textContent = '进入中…';
    errorBox.textContent = '';
    try {
      const data = await api('/auth/login', {
        method: 'POST',
        body: { nickname },
        token: '',
      });
      session.token = data.token;
      session.user = data.user;
      localStorage.setItem('shici.token', data.token);
      localStorage.setItem('shici.user', JSON.stringify(data.user));
      toast(`你好，${data.user.nickname}`);
      if (onSuccess) onSuccess();
      else route();
    } catch (error) {
      errorBox.textContent = error.status === 403
        ? '开发态登录未开启。请用 DEV_AUTH=1 启动服务后重试。'
        : error.message;
      submit.disabled = false;
      submit.textContent = '进入';
    }
  };

  submit.onclick = run;
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') run();
  });
}

/* ---------- 弹层 ---------- */

function openSheet(html, { onClose } = {}) {
  const overlay = document.createElement('div');
  overlay.className = 'sheet-overlay';
  overlay.innerHTML = `<div class="sheet" role="dialog" aria-modal="true">
    <div class="sheet-grabber"></div>
    ${html}
  </div>`;
  document.body.appendChild(overlay);

  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    overlay.classList.add('closing');
    setTimeout(() => {
      overlay.remove();
      if (onClose) onClose();
    }, 220);
  };

  overlay.addEventListener('click', (event) => {
    if (event.target === overlay) close();
  });
  $$('[data-close]', overlay).forEach((btn) => btn.addEventListener('click', close));

  requestAnimationFrame(() => overlay.classList.add('open'));
  return { el: overlay, close, isClosed: () => closed };
}

function confirmSheet(message, okText = '确定') {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      resolve(value);
    };
    const { el, close } = openSheet(`<div class="sheet-head">
        <h2 class="sheet-title">请确认</h2>
        <button class="icon-btn" data-close aria-label="关闭"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
      </div>
      <p class="confirm-body">${esc(message)}</p>
      <div class="confirm-actions">
        <button class="confirm-cancel" data-close>取消</button>
        <button class="confirm-ok" data-ok>${esc(okText)}</button>
      </div>`, { onClose: () => finish(false) });

    $('[data-ok]', el).onclick = () => {
      finish(true);
      close();
    };
  });
}

function openReplySheet({ tree, parent, onDone }) {
  const root = tree.root || {};
  const rootAnchor = {
    verse_id: root.verse_id,
    content: (Array.isArray(root.paragraphs) && root.paragraphs[0]) || '',
    author: root.author || '',
    title: root.title || '',
  };
  const parentLabel = parent
    ? `${parent.author ? parent.author.nickname : '匿名'}「${truncate(parent.content || '引诗', 16)}」`
    : `诗根《${root.title || '未题'}》`;

  const st = {
    type: 'note',
    parentId: parent ? parent.id : null,
    parentLabel,
    anchor: parent ? parent.anchor : rootAnchor,
    explicit: null,
    token: makeToken(),
    busy: false,
    results: [],
  };

  const { el, close } = openSheet(`<div class="sheet-head">
      <h2 class="sheet-title">接力</h2>
      <button class="icon-btn" data-close aria-label="关闭"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
    </div>

    <div class="reply-target">
      <span data-target-label></span>
      <button data-clear-parent hidden>改为挂在诗根</button>
    </div>

    <div class="segmented" data-mode>
      <button data-mode-val="note" class="active">写笔记</button>
      <button data-mode-val="reference">引诗</button>
    </div>

    <textarea class="input" data-content maxlength="2000" placeholder="写下此刻的想法…"></textarea>

    <div class="anchor-box">
      <div class="anchor-box-top">
        <span>挂载诗句</span>
        <button class="text-btn" data-pick-anchor>换一句</button>
      </div>
      <div class="anchor-line" data-anchor-line></div>
    </div>

    <div class="verse-picker" data-picker hidden>
      <input class="input" data-verse-q maxlength="60" placeholder="搜诗句、诗名或作者">
      <div class="verse-results" data-verse-results></div>
      <button class="reset-anchor" data-reset-anchor>恢复继承默认锚点</button>
    </div>

    <div class="sheet-actions">
      <span class="hint" data-hint></span>
      <button class="primary-btn" data-submit>发布</button>
    </div>`);

  const targetLabel = $('[data-target-label]', el);
  const clearParentBtn = $('[data-clear-parent]', el);
  const contentEl = $('[data-content]', el);
  const anchorLineEl = $('[data-anchor-line]', el);
  const pickerEl = $('[data-picker]', el);
  const hintEl = $('[data-hint]', el);
  const resultsEl = $('[data-verse-results]', el);

  function currentAnchor() {
    return st.explicit || st.anchor || rootAnchor;
  }

  // 诗根对象只有整诗段落，没有根句正文；补一次单句详情，避免锚点展示错行。
  if (!parent && root.verse_id) {
    api(`/verses/${encodeURIComponent(root.verse_id)}`, { token: '' })
      .then((verse) => {
        if (!verse) return;
        rootAnchor.content = verse.content;
        rootAnchor.author = verse.author || rootAnchor.author;
        rootAnchor.title = verse.title || rootAnchor.title;
        if (!st.parentId && !st.explicit) {
          st.anchor = rootAnchor;
          renderAnchor();
        }
      })
      .catch(() => {});
  }

  function renderAnchor() {
    const anchor = currentAnchor();
    const quote = anchor.content ? `「${esc(anchor.content)}」` : esc(anchor.title || '');
    const meta = anchor.author || anchor.title
      ? ` — ${esc(anchor.author || '')}${anchor.title ? `《${esc(anchor.title)}》` : ''}`
      : '';
    anchorLineEl.innerHTML = `${quote}${meta}<em>${st.explicit ? '已指定' : '继承'}</em>`;
  }

  function renderTarget() {
    targetLabel.textContent = st.parentId ? `回复：${st.parentLabel}` : `挂在：诗根《${root.title || '未题'}》`;
    clearParentBtn.hidden = !st.parentId;
    if (!st.parentId && !st.explicit) st.anchor = rootAnchor;
    renderAnchor();
  }

  function setType(type) {
    st.type = type;
    $$('[data-mode-val]', el).forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.modeVal === type);
    });
    contentEl.placeholder = type === 'note'
      ? '写下此刻的想法…'
      : '可以补一句为什么引它（可选）';
  }

  clearParentBtn.onclick = () => {
    st.parentId = null;
    renderTarget();
  };

  $$('[data-mode-val]', el).forEach((btn) => {
    btn.onclick = () => setType(btn.dataset.modeVal);
  });

  $('[data-pick-anchor]', el).onclick = () => {
    pickerEl.hidden = !pickerEl.hidden;
    if (!pickerEl.hidden) $('[data-verse-q]', el).focus();
  };

  let searchTimer = 0;
  $('[data-verse-q]', el).addEventListener('input', (event) => {
    clearTimeout(searchTimer);
    const q = event.target.value.trim();
    if (!q) {
      resultsEl.innerHTML = '';
      return;
    }
    searchTimer = setTimeout(() => searchVerses(q), 320);
  });

  async function searchVerses(q) {
    resultsEl.innerHTML = '<div class="picker-empty">检索中…</div>';
    try {
      const data = await api(`/verses/search?q=${encodeURIComponent(q)}&limit=8`);
      st.results = data.items || [];
      if (!st.results.length) {
        resultsEl.innerHTML = '<div class="picker-empty">没有找到相关诗句</div>';
        return;
      }
      resultsEl.innerHTML = st.results
        .map((item, index) => `<button class="verse-hit" data-verse-idx="${index}">
          <b>${esc(item.content)}</b>
          <small>${esc(item.author)}《${esc(item.title)}》</small>
        </button>`)
        .join('');
    } catch (error) {
      resultsEl.innerHTML = `<div class="picker-empty">${esc(error.message)}</div>`;
    }
  }

  resultsEl.onclick = (event) => {
    const hit = event.target.closest('[data-verse-idx]');
    if (!hit) return;
    const item = st.results[Number(hit.dataset.verseIdx)];
    if (!item) return;
    st.explicit = {
      verse_id: item.verse_id,
      content: item.content,
      author: item.author,
      title: item.title,
    };
    renderAnchor();
    pickerEl.hidden = true;
    toast('已换挂这句诗');
  };

  $('[data-reset-anchor]', el).onclick = () => {
    st.explicit = null;
    renderAnchor();
    pickerEl.hidden = true;
  };

  $('[data-submit]', el).onclick = async () => {
    if (st.busy) return;
    const text = contentEl.value.trim();
    if (st.type === 'note' && !text) {
      hintEl.textContent = '笔记不能为空';
      contentEl.focus();
      return;
    }
    if (text.length > 2000) {
      hintEl.textContent = '最多 2000 字';
      return;
    }

    const button = $('[data-submit]', el);
    st.busy = true;
    button.disabled = true;
    button.textContent = '发布中…';
    hintEl.textContent = '';

    try {
      await api(`/trees/${encodeURIComponent(tree.id)}/nodes`, {
        method: 'POST',
        body: {
          parent_id: st.parentId,
          type: st.type,
          content: text,
          anchor_verse_id: st.explicit ? st.explicit.verse_id : null,
          client_token: st.token,
        },
      });
      close();
      toast(st.type === 'reference' ? '已引诗接力' : '已发布');
      if (onDone) onDone();
    } catch (error) {
      hintEl.textContent = error.message;
      st.busy = false;
      button.disabled = false;
      button.textContent = '发布';
    }
  };

  renderTarget();
  setType('note');
}

/* ---------- 启动 ---------- */

window.addEventListener('hashchange', () => route());
route();
