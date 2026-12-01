/**
 * 海克斯四档概率的编辑工具。
 *
 * 背景：旧实现把「金色 %」「紫色 %」两个输入框互相夹断——
 * 金色 33 时紫色框的 max 是 66，学生老师想把紫色拉到 99，
 * 打字过程里 99 会被静默改成 66；先拉金色到 99 再把金色改回 0，
 * 紫色又会一直停在 0，最终存成「金 0 / 紫 0 / 灰 99」，界面上看不出任何异常。
 *
 * 现在的约定：编辑某一档时，**让另一档自动让出余量**，永不夹断你正在输入的数字。
 * 想给紫色 99%，直接把紫色打成 99，金色会自动变 0。
 */

export const RATE_TOTAL = 99 // 彩色固定 1%，剩下三档共享 99%
export const PRISMATIC_RATE = 1
export const DEFAULT_GOLD = 33
export const DEFAULT_PURPLE = 17

export function clampRate(value) {
  const n = Number(value)
  if (!Number.isFinite(n)) return 0
  return Math.max(0, Math.min(RATE_TOTAL, Math.round(n)))
}

/** 解析一档概率：空串按 0（清空输入即 0），缺失/null 回落默认值，非法值也回落默认值。 */
export function parseRate(raw, fallback = 0) {
  if (raw === null || raw === undefined) return fallback
  if (raw === '') return 0
  const n = Number(raw)
  return Number.isFinite(n) ? clampRate(n) : fallback
}

/** 三档实际生效的概率（灰色自动补齐剩下的百分点）。 */
export function resolveRates(sForm) {
  const gold = parseRate(sForm?.hex_gold_rate, DEFAULT_GOLD)
  const purple = parseRate(sForm?.hex_purple_rate, DEFAULT_PURPLE)
  const used = Math.min(RATE_TOTAL, gold + purple)
  return { prismatic: PRISMATIC_RATE, gold, purple, gray: RATE_TOTAL - used }
}

/**
 * 编辑某一档后返回两个概率字段的补丁。
 * 正在编辑的那一格保留用户输入的原文（空串也保留，方便清空重输），
 * 另一格则收缩到不超过「99 − 本次输入」，不会把用户正在打的数字改掉。
 */
export function editRates(sForm, field, raw) {
  const digits = String(raw ?? '').replace(/[^\d]/g, '').slice(0, 2)
  const typed = digits === '' ? 0 : Math.min(RATE_TOTAL, parseInt(digits, 10))
  const gold = parseRate(sForm?.hex_gold_rate, DEFAULT_GOLD)
  const purple = parseRate(sForm?.hex_purple_rate, DEFAULT_PURPLE)

  if (field === 'gold') {
    return {
      hex_gold_rate: digits,
      hex_purple_rate: String(Math.min(purple, RATE_TOTAL - typed)),
    }
  }
  return {
    hex_purple_rate: digits,
    hex_gold_rate: String(Math.min(gold, RATE_TOTAL - typed)),
  }
}
