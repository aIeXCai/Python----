import { describe, it, expect } from 'vitest'
import { ratioTotal, splitRatio, scaleRatio, validateRatio } from './difficultyRatio.js'

describe('difficultyRatio · splitRatio', () => {
  it('按 7:2:1 拆分并保证合计等于题数', () => {
    expect(splitRatio(10)).toEqual({ easy: 7, medium: 2, hard: 1 })
    expect(splitRatio(20)).toEqual({ easy: 14, medium: 4, hard: 2 })
    expect(ratioTotal(splitRatio(13))).toBe(13)
  })

  it('题数很少时优先保容易档，合计仍精确', () => {
    expect(splitRatio(1)).toEqual({ easy: 1, medium: 0, hard: 0 })
    expect(splitRatio(2)).toEqual({ easy: 2, medium: 0, hard: 0 })
    const three = splitRatio(3)
    expect(ratioTotal(three)).toBe(3)
    expect(three.easy).toBeGreaterThanOrEqual(three.medium)
    expect(three.medium).toBeGreaterThanOrEqual(three.hard)
  })

  it('0 或非法值返回全 0', () => {
    expect(splitRatio(0)).toEqual({ easy: 0, medium: 0, hard: 0 })
    expect(splitRatio('abc')).toEqual({ easy: 0, medium: 0, hard: 0 })
    expect(splitRatio(-5)).toEqual({ easy: 0, medium: 0, hard: 0 })
  })
})

describe('difficultyRatio · scaleRatio', () => {
  it('保持原有形状等比缩放，合计等于新题数', () => {
    expect(scaleRatio({ easy: 7, medium: 2, hard: 1 }, 20)).toEqual({ easy: 14, medium: 4, hard: 2 })
    expect(ratioTotal(scaleRatio({ easy: 3, medium: 3, hard: 3 }, 10))).toBe(10)
  })

  it('原配比为空时退回 7:2:1', () => {
    expect(scaleRatio({}, 10)).toEqual(splitRatio(10))
    expect(scaleRatio({ easy: 0, medium: 0, hard: 0 }, 10)).toEqual(splitRatio(10))
  })
})

describe('difficultyRatio · validateRatio', () => {
  it('合计不超过题数时通过', () => {
    expect(validateRatio({ easy: 7, medium: 2, hard: 1 }, 10)).toBe('')
    expect(validateRatio({ easy: 3, medium: 0, hard: 0 }, 10)).toBe('')
  })

  it('合计超出时给出人话提示', () => {
    expect(validateRatio({ easy: 7, medium: 2, hard: 1 }, 5)).toContain('超过选择题总数 5 题')
  })

  it('拒绝负数和小数', () => {
    expect(validateRatio({ easy: -1 }, 10)).toContain('非负整数')
    expect(validateRatio({ easy: 1.5 }, 10)).toContain('整数')
  })
})
