/**
 * 概率编辑逻辑：编辑一档时另一档自动让位，不再把用户输入夹断。
 * 运行: cd frontend && npx vitest run src/pages/teacher/hexRates.test.js
 */
import { describe, it, expect } from 'vitest'
import { editRates, parseRate, resolveRates, RATE_TOTAL } from './hexRates.js'

const base = { hex_gold_rate: '33', hex_purple_rate: '17' }

describe('editRates', () => {
  it('把紫色打到 99，金色自动让到 0（不再夹断成 66）', () => {
    const patch = editRates(base, 'purple', '99')
    expect(patch.hex_purple_rate).toBe('99')
    expect(patch.hex_gold_rate).toBe('0')
  })

  it('把金色打到 99，紫色自动让到 0', () => {
    const patch = editRates(base, 'gold', '99')
    expect(patch.hex_gold_rate).toBe('99')
    expect(patch.hex_purple_rate).toBe('0')
  })

  it('让位只压到余量，不会把另一档直接清零', () => {
    const patch = editRates({ hex_gold_rate: '0', hex_purple_rate: '99' }, 'gold', '50')
    expect(patch.hex_gold_rate).toBe('50')
    expect(patch.hex_purple_rate).toBe('49')
  })

  it('逐位输入 9 → 99 时，第一下不会把另一档清零', () => {
    const first = editRates(base, 'purple', '9')
    expect(first.hex_purple_rate).toBe('9')
    expect(first.hex_gold_rate).toBe('33')
    const second = editRates(first, 'purple', '99')
    expect(second.hex_purple_rate).toBe('99')
    expect(second.hex_gold_rate).toBe('0')
  })

  it('清空输入按 0 计，另一档不被牵连', () => {
    const patch = editRates(base, 'purple', '')
    expect(patch.hex_purple_rate).toBe('')
    expect(patch.hex_gold_rate).toBe('33')
    expect(resolveRates(patch).purple).toBe(0)
    expect(resolveRates(patch).gray).toBe(RATE_TOTAL - 33)
  })

  it('超过两位的数字截到两位，不会出现 999', () => {
    const patch = editRates(base, 'purple', '999')
    expect(patch.hex_purple_rate).toBe('99')
    expect(patch.hex_gold_rate).toBe('0')
  })
})

describe('resolveRates', () => {
  it('灰色自动补齐', () => {
    expect(resolveRates({ hex_gold_rate: '0', hex_purple_rate: '99' }))
      .toEqual({ prismatic: 1, gold: 0, purple: 99, gray: 0 })
  })

  it('历史脏数据相加超过 99 时灰色按 0 兜底', () => {
    expect(resolveRates({ hex_gold_rate: 80, hex_purple_rate: 60 }).gray).toBe(0)
  })

  it('缺字段时回落默认值', () => {
    expect(resolveRates({})).toEqual({ prismatic: 1, gold: 33, purple: 17, gray: 49 })
  })
})

describe('parseRate', () => {
  it('字符串与数字都能解析（保存时不再被 Number.isFinite 判成非法）', () => {
    expect(parseRate('99', 33)).toBe(99)
    expect(parseRate(0, 33)).toBe(0)
  })

  it('空串按 0、缺失与非法值回落', () => {
    expect(parseRate('')).toBe(0)
    expect(parseRate(undefined, 33)).toBe(33)
    expect(parseRate('abc', 17)).toBe(17)
  })
})
