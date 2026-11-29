import { describe, it, expect } from 'vitest'

import { allocatePoints, formatPoints } from './points.js'

describe('allocatePoints', () => {
  it('分配结果之和恰好等于总分', () => {
    const cases = [
      [[2, 4, 3, 2], 20, [3.6, 7.3, 5.5, 3.6]],
      [[1, 1, 1], 100, [33.3, 33.3, 33.4]],
      [[1, 1, 1], 10, [3.3, 3.3, 3.4]],
      [[3, 1], 20, [15, 5]],
      [[1, 1, 1, 1], 10, [2.5, 2.5, 2.5, 2.5]],
    ]
    for (const [weights, total, expected] of cases) {
      expect(allocatePoints(weights, total)).toEqual(expected)
      expect(formatPoints(allocatePoints(weights, total).reduce((a, b) => a + b, 0))).toBe(total)
    }
  })

  it('等权时就是平均分', () => {
    expect(allocatePoints([1, 1, 1, 1, 1, 1, 1, 1, 1, 1], 80)).toEqual(new Array(10).fill(8))
  })

  it('权重全为 0 时退化为等权', () => {
    expect(allocatePoints([0, 0], 10)).toEqual([5, 5])
  })

  it('空数组返回空结果', () => {
    expect(allocatePoints([], 20)).toEqual([])
  })
})
