/* 诗词用字规范化（展示层，唯一事实源）
 *
 * 数据源（chinese-poetry 等）保留原刻本用字，存在两类与通行本的差异：
 *   1) 异体字：字形不同但音义相同，简繁标准字表里都没有，OpenCC t2s 不转换；
 *   2) 异文：同一句在流传中的不同用字。
 * 本表在简繁转换之前应用，简体与繁体两种模式都生效（这些字在繁体中同样写作通行字）。
 * 只修正展示，不改数据库文本，也不影响检索。
 * 发现新的异体字/异文时在此追加，切勿做全局单字替换以免误伤其它语境。
 */

// 异体字 → 通行字（字形层面）
export const VARIANT_CHARS = {
  "邨": "村",   // 暮投石壕邨 → 暮投石壕村
  "帬": "裙",   // 出入无完帬 → 出入无完裙
};

// 词组级异文修正（整词匹配，避免单字误伤）
// 规范化发生在简繁转换之前，数据源多为繁体原文，故繁简两种写法都要列出。
export const VARIANT_PHRASES = [
  ["附書致", "附書至"], // 繁体原文
  ["附书致", "附书至"], // 简体源（如 Werneror）或已转简文本
  ["举头望山月", "举头望明月"], // 静夜思：刻本「山月」→ 通行「明月」（简体源）
  ["舉頭望山月", "舉頭望明月"], // 繁体原文
];

export function normalizeText(value) {
  let s = String(value == null ? '' : value);
  for (const [from, to] of VARIANT_PHRASES) {
    if (s.indexOf(from) !== -1) s = s.split(from).join(to);
  }
  let out = '';
  for (const ch of s) out += (VARIANT_CHARS[ch] || ch);
  return out;
}
