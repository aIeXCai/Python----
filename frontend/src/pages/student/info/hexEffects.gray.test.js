/**
 * 2026-12-01 新增灰卡的纯函数：墨点位置、0–99 假题号、脱落目标、假进度。
 * 运行: cd frontend && npx vitest run src/pages/student/info/hexEffects.gray.test.js
 */
import { describe, it, expect } from 'vitest'
import {
  driftProgress,
  fakeQuestionNumbers,
  pickInkSpot,
  pickShedTarget,
  splitChars,
} from './hexEffects.js'

// 固定随机源：0 / 0.5 / 0.999 三种极值，方便断言边界
const seeded = (...values) => {
  let i = 0
  return () => values[Math.min(i++, values.length - 1)]
}

describe('pickInkSpot（墨点遮字）', () => {
  it('宽度不超过题干 25%，且永不出右边界', () => {
    for (const seed of [seeded(0), seeded(0.5), seeded(0.999)]) {
      const spot = pickInkSpot(seed, 0.25)
      expect(spot.width).toBeLessThanOrEqual(25)
      expect(spot.width).toBeGreaterThanOrEqual(10)
      expect(spot.left + spot.width).toBeLessThanOrEqual(100)
      expect(spot.top).toBeGreaterThanOrEqual(0)
      expect(spot.top).toBeLessThanOrEqual(70)
    }
  })

  it('传入更大的上限也压回 25%', () => {
    expect(pickInkSpot(seeded(0.9, 0.5, 0.5), 0.8).width).toBeLessThanOrEqual(25)
  })
})

describe('fakeQuestionNumbers（题号迷雾）', () => {
  it('按题号栏按钮数生成 0–99 的数字', () => {
    const numbers = fakeQuestionNumbers(12, Math.random, 0, 99)
    expect(numbers).toHaveLength(12)
    numbers.forEach(n => {
      expect(Number.isInteger(n)).toBe(true)
      expect(n).toBeGreaterThanOrEqual(0)
      expect(n).toBeLessThanOrEqual(99)
    })
  })

  it('随机源取 0 时全是最小值 0', () => {
    expect(fakeQuestionNumbers(3, seeded(0), 0, 99)).toEqual([0, 0, 0])
  })
})

describe('pickShedTarget（字迹脱落）', () => {
  const page = [
    { id: 'q1', options: { A: '甲', B: '乙', C: '丙', D: '丁' } },
    { id: 'q2', options: { A: '戊', B: '己' } },
  ]

  it('挑出的题与选项都真实存在', () => {
    for (let i = 0; i < 20; i += 1) {
      const target = pickShedTarget(page, Math.random)
      const item = page.find(entry => entry.id === target.itemId)
      expect(item).toBeTruthy()
      expect(Object.keys(item.options)).toContain(target.letter)
    }
  })

  it('没有选项时返回 null（操作题页不该掉字）', () => {
    expect(pickShedTarget([{ id: 'op1', options: {} }])).toBeNull()
    expect(pickShedTarget([])).toBeNull()
  })
})

describe('driftProgress（进度迷雾）', () => {
  it('始终钳在 5–100 之间', () => {
    expect(driftProgress(50, seeded(0.99, 0.99), 10, 25)).toBeLessThanOrEqual(100)
    expect(driftProgress(8, seeded(0.99, 0.1), 10, 25)).toBeGreaterThanOrEqual(5)
    expect(driftProgress(100, seeded(0.99, 0.99), 10, 25)).toBe(100)
  })

  it('能往前走，也能往回退', () => {
    const forward = driftProgress(40, seeded(0.5, 0.9), 20, 20)
    const backward = driftProgress(40, seeded(0.5, 0.1), 20, 20)
    expect(forward).toBeGreaterThan(40)
    expect(backward).toBeLessThan(40)
  })
})

describe('splitChars（逐字脱落）', () => {
  it('按字符拆，不把 emoji 拆成两半', () => {
    expect(splitChars('甲乙')).toEqual(['甲', '乙'])
    expect(splitChars('A😀')).toEqual(['A', '😀'])
    expect(splitChars('')).toEqual([])
    expect(splitChars(null)).toEqual([])
  })
})
