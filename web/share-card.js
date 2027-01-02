/* 评论分享卡片：把「诗句全文 + 一条评论」绘成宣纸风长图，供长按保存 / 系统分享。
   纯 Canvas 绘制，不依赖第三方库，也不受跨域图片影响；二维码矩阵内嵌（见 SHARE_QR）。 */

import { T2S } from './t2s.js?v=0.112.6';
import { normalizeText } from './variants.js?v=0.112.6';

// 与站内展示同一套异体字规范化 + 繁简转换，默认简体（可通过 simplified:false 跟随繁体偏好）
function cardText(value, simplified = true) {
  const s = normalizeText(value);
  if (!simplified) return s;
  let out = '';
  for (const ch of String(s == null ? '' : s)) out += (T2S[ch] || ch);
  return out;
}

const API = '/api/v1';
const W = 360;              // 逻辑宽（实际按 DPR=2 输出 720px 高清图）
const DPR = 2;
const PAD = 14;             // 外边距
const INNER = 22;           // 卡片内边距
const MAX_POEM_LINES = 24;  // 排版合并后最多保留行数，超出则「后略」
const MAX_POEM_CHARS = 180; // 诗句最多保留字数，超出则「后略」
const MAX_LINE_CHARS = 14;  // 相邻短句合并成一行的字数上限（不含标点）
const MAX_COMMENT_CHARS = 520;
const QR_SIZE = 62.5;       // 25×25 模块 × 2.5 逻辑像素（DPR=2 → 每模块 5 物理像素，边缘锐利）
const QR_PAD = 3.5;         // 二维码白底内边距
const QR_BOX = QR_SIZE + QR_PAD * 2; // 69.5
const FOOT_H = 136;         // 底部落款区：分隔线 + 文案/印章 + 二维码/扫码小字
const SERIF = '"Songti SC","STSong","Noto Serif CJK SC","Source Han Serif SC",SimSun,serif';
const SANS = '"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif';
const C = {
  paper: '#f7f3ec',
  card: '#fffdf8',
  line: '#e6ded2',
  ink: '#2b2622',
  ink2: '#6b625a',
  ink3: '#9a8f85',
  accent: '#a8503a',
  accentSoft: '#f0e0d8',
  gold: '#b08d4f',
  qrInk: '#1f1a16',
  qrPaper: '#ffffff',
};

// 分享图右下角二维码：内容为站内网址 http://101.34.205.36:8100/app/
// 25×25 模块、ECC M，由 scripts/gen_share_qr.py 生成；更换网址后重跑脚本替换本常量即可。
const SHARE_QR = [
  '1111111001111111001111111',
  '1000001010110011101000001',
  '1011101010111000101011101',
  '1011101011000011101011101',
  '1011101001010000101011101',
  '1000001001001010001000001',
  '1111111010101010101111111',
  '0000000010100110100000000',
  '1000001010000101011001110',
  '0100010110010010001011110',
  '1100011101010000011001011',
  '0110000000101101010001001',
  '1011111001111011110110001',
  '1111110001000100110000010',
  '1010001110010011001011011',
  '1011010011011000000010101',
  '1001111000011001111111100',
  '0000000010101001100010000',
  '1111111001011110101011101',
  '1000001001100010100010101',
  '1011101001110000111110111',
  '1011101001001100100101101',
  '1011101001001001001110101',
  '1000001000100000110111101',
  '1111111010100100001011001',
];

const PUNCT_CLASS = /[，。！？；、,.!?;:：…""''（）()《》「」]/.source;
const PUNCT_RE = new RegExp(PUNCT_CLASS, 'g');
const PUNCT_TEST = new RegExp(PUNCT_CLASS);
const SENTENCE_PUNCT = /^[，。！？；、,.!?;:：]$/;
const SENTENCE_END = /[。！？!?；;]/;
const stripPunct = (s) => String(s || '').replace(PUNCT_RE, '').replace(/\s/g, '');

// 把高亮区间两侧紧邻的句读标点一并纳入，使整句引用连标点一起标红。
function expandPunctuation(ranges, text) {
  return mergeRanges(ranges.map(([s, e]) => {
    let a = s, b = e;
    while (a > 0 && SENTENCE_PUNCT.test(text[a - 1])) a--;
    while (b < text.length && SENTENCE_PUNCT.test(text[b])) b++;
    return [a, b];
  }));
}

// 逐字符归一化映射：在带标点的原文里定位去标点后的短语，返回 [start, end) 区间。
function findPhraseRanges(text, phrases) {
  const map = [];
  let flat = '';
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (PUNCT_TEST.test(ch) || /\s/.test(ch)) continue;
    map.push(i);
    flat += ch;
  }
  const ranges = [];
  for (const phrase of phrases) {
    const q = stripPunct(phrase);
    if (q.length < 2) continue;
    let at = flat.indexOf(q);
    while (at !== -1) {
      const s = map[at];
      const e = map[at + q.length - 1] + 1;
      if (s != null && e != null && e > s) ranges.push([s, e]);
      at = flat.indexOf(q, at + 1);
    }
  }
  return expandPunctuation(mergeRanges(ranges), text);
}

function mergeRanges(ranges) {
  if (!ranges.length) return [];
  const sorted = [...ranges].sort((a, b) => a[0] - b[0]);
  const out = [sorted[0].slice()];
  for (let i = 1; i < sorted.length; i++) {
    const last = out[out.length - 1];
    if (sorted[i][0] <= last[1]) last[1] = Math.max(last[1], sorted[i][1]);
    else out.push(sorted[i].slice());
  }
  return out;
}

// 诗句全文里的引用高亮扩展到所在完整句：评论挂的是半句（如「国破山河在」）时，
// 把同一联/同一句的其余分句一并标红；已含句末标点的整句引用不再向左带出上一句。
function expandRangesToSentence(text, ranges) {
  return mergeRanges(ranges.map(([s, e]) => {
    let a = s, b = e;
    let closed = false;
    for (let i = s; i < e; i++) {
      if (SENTENCE_END.test(text[i])) { closed = true; break; }
    }
    if (!closed) {
      while (a > 0 && !SENTENCE_END.test(text[a - 1])) a--;
    }
    while (b < text.length && !SENTENCE_END.test(text[b])) b++;
    if (b < text.length && SENTENCE_END.test(text[b])) b++;
    return [a, b];
  }));
}

// 按高亮区间把一行拆成「普通 / 朱砂」片段，逐段测量绘制，支持左对齐与居中。
function drawRichLine(ctx, text, x, y, maxWidth, ranges, { align = 'left', font, accentFont = font, color = C.ink, accent = C.accent } = {}) {
  ctx.font = font;
  ctx.textBaseline = 'top';
  const parts = [];
  let cursor = 0;
  for (const [s, e] of ranges) {
    const from = Math.max(cursor, s);
    const to = Math.min(text.length, e);
    if (to <= from) continue;
    if (from > cursor) parts.push({ text: text.slice(cursor, from), hi: false });
    parts.push({ text: text.slice(from, to), hi: true });
    cursor = to;
  }
  if (cursor < text.length) parts.push({ text: text.slice(cursor), hi: false });
  let total = 0;
  for (const p of parts) {
    ctx.font = p.hi ? accentFont : font;
    p.w = ctx.measureText(p.text).width;
    total += p.w;
  }
  let scale = 1;
  if (total > maxWidth && total > 0) scale = maxWidth / total;
  let curX = align === 'center' ? x + (maxWidth - total * scale) / 2 : x;
  ctx.save();
  if (scale !== 1) {
    ctx.translate(curX, y);
    ctx.scale(scale, 1);
    curX = 0;
  } else if (align === 'center') {
    // 居中时已算好起点，无需额外平移
  }
  for (const p of parts) {
    ctx.font = p.hi ? accentFont : font;
    ctx.fillStyle = p.hi ? accent : color;
    ctx.fillText(p.text, curX, scale !== 1 ? 0 : y);
    curX += p.w;
  }
  ctx.restore();
  return total * scale;
}

const NO_LINE_START = /^[，。！？；、,.!?;:：）》」』”’…]/;

// 按避头标点折行，并返回每行在原文中的起始下标，供高亮区间精确映射（含换行符）。
function wrapText(ctx, text, maxWidth) {
  ctx.textBaseline = 'top';
  const lines = [];
  const source = String(text || '');
  let base = 0;
  for (const raw of source.split('\n')) {
    let line = '';
    let start = base;
    for (const ch of raw) {
      const next = line + ch;
      if (line && ctx.measureText(next).width > maxWidth) {
        if (NO_LINE_START.test(ch)) {
          if (line.length > 1) {
            // 把上一行末字连同标点一起带到下一行，标点不单独占一行
            const carry = line.slice(-1);
            lines.push({ text: line.slice(0, -1), start });
            start += line.length - 1;
            line = carry + ch;
          } else {
            line = next; // 上一行仅 1 字，标点挂在行尾
          }
        } else {
          lines.push({ text: line, start });
          start += line.length;
          line = ch;
        }
      } else {
        line = next;
      }
    }
    if (line) lines.push({ text: line, start });
    base += raw.length + 1; // +1 计入被 split 消耗的换行符
  }
  return lines;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  if (typeof ctx.roundRect === 'function') ctx.roundRect(x, y, w, h, r);
  else {
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }
}

function seal(ctx, x, y, size, char) {
  ctx.save();
  ctx.fillStyle = C.accent;
  roundRect(ctx, x, y, size, size, 4);
  ctx.fill();
  ctx.fillStyle = '#fffdf8';
  ctx.font = `700 ${Math.round(size * 0.58)}px ${SERIF}`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(char, x + size / 2, y + size / 2 + 1);
  ctx.restore();
}

// 分享图二维码：按内嵌矩阵逐格绘制深墨模块（不引入前端第三方库）。
function drawShareQr(ctx, x, y, size) {
  const n = SHARE_QR.length;
  const cell = size / n;
  ctx.save();
  ctx.fillStyle = C.qrInk;
  for (let r = 0; r < n; r++) {
    const row = SHARE_QR[r];
    for (let c = 0; c < n; c++) {
      if (row[c] === '1') ctx.fillRect(x + c * cell, y + r * cell, cell, cell);
    }
  }
  ctx.restore();
}

function fmtDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}.${p(d.getMonth() + 1)}.${p(d.getDate())}`;
}

function parseParagraphs(raw) {
  if (Array.isArray(raw)) return raw.map((s) => String(s || '').trim()).filter(Boolean);
  if (typeof raw === 'string') return raw.split('\n').map((s) => s.trim()).filter(Boolean);
  return [];
}

// 把逐句原文按标点排成诗行：逗号连接的相邻短句合并、句末标点换行。
function composePoemLines(paragraphs) {
  const all = parseParagraphs(paragraphs);
  const composed = [];
  let buf = '';
  for (const raw of all) {
    const line = raw.trim();
    if (!line) continue;
    const candidate = buf ? buf + line : line;
    const bufEnds = /[。！？!?；;]$/.test(buf);
    const tooLong = stripPunct(candidate).length > MAX_LINE_CHARS;
    if (buf && (bufEnds || tooLong)) {
      composed.push(buf);
      buf = line;
    } else {
      buf = candidate;
      if (/[。！？!?；;]$/.test(line)) {
        composed.push(buf);
        buf = '';
      }
    }
  }
  if (buf) composed.push(buf);
  return composed;
}

// 诗句全文：排好行后按行数/字数截断，仅真正超长时才「后略」。
function trimPoemLines(composed, total) {
  const kept = [];
  let chars = 0;
  let truncated = false;
  for (let i = 0; i < composed.length; i++) {
    const line = composed[i];
    if (kept.length >= MAX_POEM_LINES || chars + stripPunct(line).length > MAX_POEM_CHARS) {
      truncated = true;
      break;
    }
    kept.push(line);
    chars += stripPunct(line).length;
  }
  if (!kept.length && composed.length) {
    truncated = composed.length > 1 || stripPunct(composed[0]).length > MAX_POEM_CHARS;
    kept.push(composed[0].slice(0, MAX_POEM_CHARS));
  }
  return { lines: kept, omitted: truncated ? Math.max(0, total - kept.length) : 0, total };
}

function selectPoemLines(paragraphs) {
  const all = parseParagraphs(paragraphs);
  return trimPoemLines(composePoemLines(all), all.length);
}

// 组诗合集（《归园田居五首》这类）在库里是整条 64 句的大文本，直接排版会把五首混成一片。
// 题名带「N 首」时按句号切成各首，只取引用句所在的那一首；题名后补「其一」等序号区分。
const CN_DIGITS = '零一二三四五六七八九';
function cnIndex(n) {
  if (n <= 10) return n === 10 ? '十' : CN_DIGITS[n];
  if (n < 20) return '十' + CN_DIGITS[n - 10];
  if (n < 100) return CN_DIGITS[Math.floor(n / 10)] + '十' + (n % 10 ? CN_DIGITS[n % 10] : '');
  return String(n);
}

function selectSeriesPoem(poem, linkPhrases) {
  const title = String(poem?.title || '');
  if (!/([一二三四五六七八九十两]+|\d+)\s*首/.test(title)) return null;
  const composed = composePoemLines(poem.paragraphs);
  const chunks = [];
  let cur = [];
  for (const line of composed) {
    cur.push(line);
    if (/。$/.test(line)) { chunks.push(cur); cur = []; }
  }
  if (cur.length) chunks.push(cur);
  if (chunks.length < 2) return null;

  const flat = (c) => c.join('');
  const pick = linkPhrases.length
    ? chunks.find((c) => linkPhrases.some((p) => {
      const q = stripPunct(p);
      return q.length >= 2 && stripPunct(flat(c)).includes(q);
    }))
    : null;
  const index = pick ? chunks.indexOf(pick) : 0;
  const lines = chunks[index] || chunks[0];
  const total = lines.reduce((n, l) => n + (l.match(/[，。！？；：]/g) || []).length, 0);
  const sel = trimPoemLines(lines, total);
  const suffix = /其[一二三四五六七八九十]/.test(title) ? '' : `·其${cnIndex(index + 1)}`;
  return { ...sel, label: suffix ? `${title}${suffix}` : title };
}

async function fetchPoem(poemId) {
  if (!poemId) return null;
  try {
    const res = await fetch(`${API}/poems/${encodeURIComponent(poemId)}`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

// 老评论或作者页摘要卡可能只有诗题没有 poem_id，按诗题（优先同作者）补查全文。
async function searchPoemByTitle(title, author) {
  const q = String(title || '').replace(/^《|》$/g, '').trim();
  if (!q) return null;
  try {
    const res = await fetch(`${API}/verses/search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ q, limit: 8, include: 'poem' }),
    });
    if (!res.ok) return null;
    const items = (await res.json()).items || [];
    const exact = items.filter((it) => stripPunct(it.title) === stripPunct(q));
    const pick = (author && exact.find((it) => it.author === author)) || exact[0] || items[0];
    if (!pick) return null;
    const p = typeof pick.poem === 'object' && pick.poem ? pick.poem : null;
    return {
      poem_id: pick.poem_id || '',
      title: pick.title || q,
      author: pick.author || author || '',
      dynasty: pick.dynasty || '',
      paragraphs: p?.paragraphs || [],
    };
  } catch {
    return null;
  }
}

// 确定评论对应的主诗：锚点诗 > 正文引用诗 > 挂靠树根诗 > 页面上下文诗；
// 拿不到 poem_id 时按诗题补查，保证分享卡片尽量带上诗句全文。
async function resolvePoem(data) {
  const links = Array.isArray(data.verse_links) ? data.verse_links : [];
  const id = data.anchor?.poem_id
    || links[0]?.poem_id
    || data.root?.poem_id
    || data.poem?.poem_id
    || '';
  const simplified = data.simplified !== false;
  const normalizePoem = (p) => p ? {
    ...p,
    title: cardText(p.title, simplified),
    author: cardText(p.author, simplified),
    dynasty: cardText(p.dynasty, simplified),
    paragraphs: (Array.isArray(p.paragraphs) ? p.paragraphs : []).map((x) => cardText(x, simplified)),
  } : null;
  const fetched = await fetchPoem(id);
  if (fetched) return normalizePoem(fetched);
  const paragraphs = data.root?.paragraphs?.length ? data.root.paragraphs
    : (data.poem?.paragraphs || []);
  const title = data.root?.title || data.anchor?.title || data.poem?.title
    || (Array.isArray(data.poems) && data.poems[0]) || links[0]?.title || '';
  const author = data.root?.author || data.anchor?.author || data.poem?.author || links[0]?.author || '';
  const dynasty = data.root?.dynasty || data.poem?.dynasty || '';
  if (paragraphs.length < 2 && title) {
    const found = await searchPoemByTitle(cardText(title, simplified), cardText(author, simplified));
    if (found && found.paragraphs.length) return normalizePoem(found);
  }
  return normalizePoem({ title, author, dynasty, paragraphs, verses: [] });
}

function normalizeShareData(raw) {
  const d = raw || {};
  const simplified = d.simplified !== false;
  return {
    ...d,
    simplified,
    content: cardText(d.content, simplified),
    author: typeof d.author === 'string' ? cardText(d.author, simplified) : d.author,
    verse_links: (Array.isArray(d.verse_links) ? d.verse_links : []).map((l) => ({
      ...l,
      content: cardText(l.content, simplified),
      text: cardText(l.text, simplified),
    })),
    anchor: d.anchor ? {
      ...d.anchor,
      content: cardText(d.anchor.content, simplified),
      title: cardText(d.anchor.title, simplified),
    } : null,
    clues: (Array.isArray(d.clues) ? d.clues : []).map((c) => ({
      ...c,
      value: cardText(c.value, simplified),
      label: cardText(c.label, simplified),
    })),
  };
}

function renderCanvas(data, poem) {
  const canvas = document.createElement('canvas');
  canvas.width = W * DPR;
  const ctx = canvas.getContext('2d');
  ctx.scale(DPR, DPR);

  const linkPhrases = [];
  for (const l of (Array.isArray(data.verse_links) ? data.verse_links : [])) {
    if (!l) continue;
    if (l.content) linkPhrases.push(l.content);
    if (l.text && l.text !== l.content) linkPhrases.push(l.text);
  }
  if (data.anchor?.content) linkPhrases.push(data.anchor.content);

  const seriesSel = selectSeriesPoem(poem, linkPhrases);
  const poemSel = seriesSel || selectPoemLines(poem.paragraphs);
  const comment = String(data.content || '').trim();
  const commentShown = comment.length > MAX_COMMENT_CHARS
    ? comment.slice(0, MAX_COMMENT_CHARS) + '……'
    : comment;
  const clueList = Array.isArray(data.clues) ? data.clues.slice(0, 5) : [];

  // 先量后画：精确计算长图高度，不留白边也不裁切。
  const cardX = PAD, cardY = PAD, cardW = W - PAD * 2;
  const contentX = cardX + INNER, contentW = cardW - INNER * 2;
  let y = cardY + 26;

  const headFont = `700 11px ${SANS}`;
  const titleFont = `700 20px ${SERIF}`;
  const metaFont = `11px ${SANS}`;
  const poemFont = `15.5px ${SERIF}`;
  const poemBoldFont = `700 15.5px ${SERIF}`;
  const bodyFont = `14.5px ${SANS}`;
  const smallFont = `10.5px ${SANS}`;

  ctx.font = titleFont;
  const cleanTitle = String(seriesSel ? seriesSel.title : (poem.title || '')).replace(/^《|》$/g, '');
  const titleLines = cleanTitle ? wrapText(ctx, `《${cleanTitle}》`, contentW) : [];
  const authorLine = [poem.dynasty ? `〔${poem.dynasty}〕` : '', poem.author || ''].filter(Boolean).join(' ');
  const poemLineHeight = 28;
  const poemBlockH = poemSel.lines.length * poemLineHeight
    + (poemSel.omitted ? 22 : 0)
    + (poemSel.total > 0 ? 8 : 0);

  ctx.font = bodyFont;
  const commentLines = wrapText(ctx, commentShown, contentW);
  const commentLineHeight = 24;

  const totalH = Math.ceil(
    y + 20
    + (titleLines.length ? titleLines.length * 28 + 6 : 0)
    + (authorLine ? 18 : 0)
    + (poemBlockH ? poemBlockH + 14 : 0)
    + 24                                       // 朱砂分隔线
    + 34                                       // 头像 + 昵称行
    + 10
    + (commentLines.length ? commentLines.length * commentLineHeight : 18)
    + (clueList.length ? 34 : 0)
    + FOOT_H                                   // 底部落款（两行文案 + 印章 + 二维码）
    + cardY
  );
  canvas.height = totalH * DPR;
  ctx.scale(DPR, DPR); // 重设高度会清空画布与变换

  // 宣纸底 + 细点纹理
  ctx.fillStyle = C.paper;
  ctx.fillRect(0, 0, W, totalH);
  ctx.fillStyle = 'rgba(168,80,58,.035)';
  for (let gx = 7; gx < W; gx += 14) {
    for (let gy = 7; gy < totalH; gy += 14) {
      ctx.fillRect(gx, gy, 1, 1);
    }
  }

  // 卡片主体
  ctx.save();
  ctx.shadowColor = 'rgba(80,60,40,.09)';
  ctx.shadowBlur = 18;
  ctx.shadowOffsetY = 4;
  ctx.fillStyle = C.card;
  roundRect(ctx, cardX, cardY, cardW, totalH - cardY * 2, 12);
  ctx.fill();
  ctx.restore();
  ctx.strokeStyle = C.line;
  ctx.lineWidth = 1;
  roundRect(ctx, cardX + .5, cardY + .5, cardW - 1, totalH - cardY * 2 - 1, 12);
  ctx.stroke();
  // 内细框
  ctx.strokeStyle = 'rgba(176,141,79,.32)';
  roundRect(ctx, cardX + 6.5, cardY + 6.5, cardW - 13, totalH - cardY * 2 - 13, 8);
  ctx.stroke();

  // 顶栏
  ctx.fillStyle = C.accent;
  ctx.font = headFont;
  ctx.textBaseline = 'top';
  ctx.fillText('一句一世界', contentX, y);
  y += 24;
  ctx.strokeStyle = C.line;
  ctx.beginPath();
  ctx.moveTo(contentX, y + .5);
  ctx.lineTo(cardX + cardW - INNER, y + .5);
  ctx.stroke();
  y += 16;

  // 诗题与作者
  ctx.font = titleFont;
  for (const { text: line } of titleLines) {
    drawRichLine(ctx, line, contentX, y, contentW, [], { align: 'center', font: titleFont, color: C.ink });
    y += 28;
  }
  if (authorLine) {
    ctx.fillStyle = C.ink3;
    ctx.font = metaFont;
    ctx.textAlign = 'center';
    ctx.fillText(authorLine, contentX + contentW / 2, y + 2);
    ctx.textAlign = 'left';
    y += 22;
  }

  // 诗句全文（引用句朱砂标红；半句引用扩展到所在完整句）
  for (const line of poemSel.lines) {
    const ranges = expandRangesToSentence(line, findPhraseRanges(line, linkPhrases));
    drawRichLine(ctx, line, contentX, y, contentW, ranges, {
      align: 'center', font: poemFont, accentFont: poemBoldFont, color: C.ink,
    });
    y += poemLineHeight;
  }
  if (poemSel.omitted) {
    ctx.font = smallFont;
    ctx.fillStyle = C.ink3;
    ctx.textAlign = 'center';
    ctx.fillText(
      seriesSel ? `…… 后略（这一首共 ${poemSel.total} 句）` : `…… 后略（全诗共 ${poemSel.total} 句）`,
      contentX + contentW / 2, y + 4,
    );
    ctx.textAlign = 'left';
    y += 22;
  }
  y += 6;

  // 朱砂分隔线
  const mid = contentX + contentW / 2;
  ctx.strokeStyle = 'rgba(168,80,58,.28)';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(contentX, y + 6.5);
  ctx.lineTo(mid - 12, y + 6.5);
  ctx.moveTo(mid + 12, y + 6.5);
  ctx.lineTo(contentX + contentW, y + 6.5);
  ctx.stroke();
  ctx.fillStyle = C.accent;
  ctx.beginPath();
  ctx.moveTo(mid, y + 2);
  ctx.lineTo(mid + 4.5, y + 6.5);
  ctx.lineTo(mid, y + 11);
  ctx.lineTo(mid - 4.5, y + 6.5);
  ctx.closePath();
  ctx.fill();
  y += 24;

  // 评论者
  const nickname = cardText((data.author && (data.author.nickname || data.author)) || '匿名', data.simplified !== false);
  ctx.fillStyle = C.accentSoft;
  ctx.beginPath();
  ctx.arc(contentX + 15, y + 15, 15, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = C.accent;
  ctx.font = `700 13px ${SERIF}`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(String(nickname).trim().slice(0, 1) || '匿', contentX + 15, y + 15.5);
  ctx.textAlign = 'left';
  ctx.textBaseline = 'top';
  ctx.fillStyle = C.ink;
  ctx.font = `700 13.5px ${SANS}`;
  ctx.fillText(String(nickname), contentX + 38, y + 2);
  const dateStr = fmtDate(data.created_at);
  if (dateStr) {
    ctx.fillStyle = C.ink3;
    ctx.font = smallFont;
    ctx.textAlign = 'right';
    ctx.fillText(dateStr, contentX + contentW, y + 4);
    ctx.textAlign = 'left';
  }
  y += 38;

  // 评论正文（引用诗句同样朱砂标红）：优先按诗句内容匹配，避免旧数据位置偏移标错；
  // 匹配不到时再回落到 verse_links 里记录的字符位置。
  const directRanges = findPhraseRanges(commentShown, linkPhrases);
  const bodyRanges = Array.isArray(data.verse_links)
    ? mergeRanges(data.verse_links.flatMap((l) => {
      if (Number.isInteger(l.start) && Number.isInteger(l.end) && l.end > l.start) return [[l.start, l.end]];
      return [];
    }))
    : [];
  const allRanges = directRanges.length ? directRanges : bodyRanges;
  ctx.font = bodyFont;
  for (const { text: line, start } of commentLines) {
    const shifted = allRanges
      .map(([s, e]) => [s - start, e - start])
      .filter(([s, e]) => e > 0 && s < line.length)
      .map(([s, e]) => [Math.max(0, s), Math.min(line.length, e)]);
    drawRichLine(ctx, line, contentX, y, contentW, shifted, {
      font: bodyFont,
      color: C.ink,
      lineHeight: commentLineHeight,
    });
    y += commentLineHeight;
  }

  // 线索小标签
  if (clueList.length) {
    y += 8;
    let cx = contentX;
    ctx.font = smallFont;
    for (const clue of clueList) {
      const label = `#${clue.label || clue.value || ''}`;
      const tw = ctx.measureText(label).width + 14;
      if (cx + tw > contentX + contentW) break;
      ctx.fillStyle = C.accentSoft;
      roundRect(ctx, cx, y, tw, 20, 10);
      ctx.fill();
      ctx.fillStyle = C.accent;
      ctx.fillText(label, cx + 7, y + 4);
      cx += tw + 6;
    }
    y += 30;
  }

  // 底部落款：左侧两行品牌文案 + 印章，右侧站点二维码（扫码进站）
  const footBase = totalH - cardY;
  const footLineY = footBase - 116;
  ctx.strokeStyle = C.line;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(contentX, footLineY + .5);
  ctx.lineTo(contentX + contentW, footLineY + .5);
  ctx.stroke();

  const qrBoxX = contentX + contentW - QR_BOX;
  const qrBoxY = footLineY + 14;
  ctx.fillStyle = C.qrPaper;
  roundRect(ctx, qrBoxX, qrBoxY, QR_BOX, QR_BOX, 6);
  ctx.fill();
  ctx.strokeStyle = C.line;
  roundRect(ctx, qrBoxX + .5, qrBoxY + .5, QR_BOX - 1, QR_BOX - 1, 6);
  ctx.stroke();
  drawShareQr(ctx, qrBoxX + QR_PAD, qrBoxY + QR_PAD, QR_SIZE);
  ctx.fillStyle = C.ink2;
  ctx.font = `700 10px ${SANS}`;
  ctx.textAlign = 'center';
  ctx.fillText('扫码进站', qrBoxX + QR_BOX / 2, qrBoxY + QR_BOX + 6);
  ctx.textAlign = 'left';

  const textTop = qrBoxY + 18;
  ctx.fillStyle = C.ink2;
  ctx.font = `13px ${SERIF}`;
  ctx.fillText('以诗达意，以文会友', contentX, textTop);
  const brandW = ctx.measureText('以诗达意，以文会友').width;
  ctx.fillStyle = C.ink3;
  ctx.font = smallFont;
  ctx.fillText('93万首诗词，随便查', contentX, textTop + 22);
  seal(ctx, contentX + brandW + 14, textTop + 4, 26, '诗');

  return canvas;
}

function dataUrlToBlob(dataUrl) {
  const [head, b64] = dataUrl.split(',');
  const mime = (head.match(/:(.*?);/) || [])[1] || 'image/png';
  const bytes = atob(b64);
  const arr = new Uint8Array(bytes.length);
  for (let i = 0; i < bytes.length; i++) arr[i] = bytes.charCodeAt(i);
  return new Blob([arr], { type: mime });
}

function showPreview(dataUrl, title, blob) {
  document.querySelectorAll('.share-overlay').forEach((el) => el.remove());
  document.body.style.overflow = 'hidden';
  const overlay = document.createElement('div');
  overlay.className = 'share-overlay';
  overlay.innerHTML = `<div class="share-panel" role="dialog" aria-modal="true" aria-label="分享评论图片">
    <div class="share-hint">长按图片保存，或分享给朋友</div>
    <img class="share-img" alt="评论分享卡片" src="${dataUrl}">
    <div class="share-acts">
      <button type="button" class="primary" data-share-download>保存图片</button>
      <button type="button" data-share-native hidden>系统分享</button>
      <button type="button" data-share-close>关闭</button>
    </div>
  </div>`;
  const close = () => {
    overlay.remove();
    document.body.style.overflow = '';
  };
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay || e.target.closest('[data-share-close]')) close();
    if (e.target.closest('[data-share-download]')) {
      const a = document.createElement('a');
      a.href = dataUrl;
      a.download = `诗词互联-评论-${String(title || '卡片').replace(/[\\/:*?"<>|]/g, '')}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
    if (e.target.closest('[data-share-native]')) {
      const file = new File([blob], 'comment.png', { type: 'image/png' });
      if (navigator.share) {
        navigator.share({ files: [file], title: '一句一世界' }).catch(() => {});
      }
    }
  });
  const nativeBtn = overlay.querySelector('[data-share-native]');
  if (navigator.canShare) {
    try {
      if (navigator.canShare({ files: [new File([blob], 'comment.png', { type: 'image/png' })] })) {
        nativeBtn.hidden = false;
      }
    } catch {
      // 不支持文件分享时只保留保存按钮
    }
  }
  document.body.appendChild(overlay);
}

export async function openShareCard(raw) {
  const toast = (msg) => {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(el._shareTimer);
    el._shareTimer = setTimeout(() => { el.hidden = true; }, 2200);
  };
  toast('正在生成分享图片…');
  try {
    const data = normalizeShareData(raw);
    const poem = await resolvePoem(data);
    const canvas = renderCanvas(data, poem);
    const url = canvas.toDataURL('image/png');
    const blob = dataUrlToBlob(url);
    const toastEl = document.getElementById('toast');
    if (toastEl) toastEl.hidden = true;
    showPreview(url, poem.title || '评论', blob);
  } catch (err) {
    console.error('share card failed', err);
    toast('图片生成失败，请重试');
  }
}
