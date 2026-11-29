import { describe, expect, it } from 'vitest'
import { buildPages, pageIndexOf } from './answers.js'

const choice = (id, position) => ({ id, position, kind: 'choice' })
const op = (id, position, scenarioId) => ({
  id,
  position,
  kind: 'match',
  scenario: { id: scenarioId, name: '智慧校园', question_count: 3, index: position },
})

describe('buildPages', () => {
  it('普通选择题一题一页', () => {
    const pages = buildPages([choice('a', 1), choice('b', 2)])
    expect(pages).toHaveLength(2)
    expect(pages[0].items.map(item => item.id)).toEqual(['a'])
  })

  it('同场景连续小题合并成一页', () => {
    const pages = buildPages([op('a', 2, 5), op('b', 3, 5), op('c', 4, 5)])
    expect(pages).toHaveLength(1)
    expect(pages[0].items.map(item => item.id)).toEqual(['a', 'b', 'c'])
    expect(pages[0].scenarioId).toBe(5)
  })

  it('选择题在前、场景在后时分成两页', () => {
    const pages = buildPages([choice('q1', 1), op('a', 2, 5), op('b', 3, 5)])
    expect(pages).toHaveLength(2)
    expect(pages[0].scenarioId).toBeNull()
    expect(pages[1].items.map(item => item.id)).toEqual(['a', 'b'])
  })

  it('同一场景不相邻时不合并（快照异常也不串页）', () => {
    const pages = buildPages([op('a', 1, 5), choice('q2', 2), op('b', 3, 5)])
    expect(pages).toHaveLength(3)
  })

  it('空试卷返回空数组', () => {
    expect(buildPages([])).toEqual([])
    expect(buildPages(undefined)).toEqual([])
  })
})

describe('pageIndexOf', () => {
  it('找到题目所在页，找不到回落到 0', () => {
    const pages = buildPages([choice('q1', 1), op('a', 2, 5), op('b', 3, 5)])
    expect(pageIndexOf(pages, 'b')).toBe(1)
    expect(pageIndexOf(pages, 'missing')).toBe(0)
  })
})
