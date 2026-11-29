import { describe, expect, it } from 'vitest'
import groupReviews, { groupQuestionStats } from './reviewGroups.js'

const review = (overrides) => ({
  item_id: `q${overrides.position}`,
  position: 1,
  kind: 'match',
  points: 4,
  earned: 4,
  ratio: 1,
  is_correct: true,
  rows: [],
  ...overrides,
})

const scenario = (id, name, index, count) => ({ id, name, index, question_count: count })

describe('groupReviews', () => {
  it('把同一场景的小题收进一张卡，散题各自成卡', () => {
    const groups = groupReviews([
      review({ position: 1, scenario: scenario(7, '网络安全', 1, 2), earned: 2, ratio: 0.5, is_correct: false }),
      review({ position: 2, scenario: scenario(7, '网络安全', 2, 2), earned: 0, ratio: 0, is_correct: false }),
      review({ position: 3, scenario: null, kind: 'choice', points: 10, earned: 0, is_correct: false }),
      review({ position: 4, scenario: scenario(9, '智慧校园', 1, 3) }),
    ])

    expect(groups.map(g => g.key)).toEqual(['scenario-7', 'item-q3', 'scenario-9'])
    expect(groups[0].items.map(i => i.position)).toEqual([1, 2])
    expect(groups[1].scenario).toBeNull()
    expect(groups[1].items).toHaveLength(1)
  })

  it('组内按题号排序，并汇总得分与失分', () => {
    const groups = groupReviews([
      review({ position: 5, points: 2, earned: 0, ratio: 0, is_correct: false, scenario: scenario(3, '智慧校园', 3, 3) }),
      review({ position: 4, points: 3, earned: 3, scenario: scenario(3, '智慧校园', 2, 3) }),
    ])
    expect(groups).toHaveLength(1)
    expect(groups[0].items.map(i => i.position)).toEqual([4, 5])
    expect(groups[0].points).toBe(5)
    expect(groups[0].earned).toBe(3)
    expect(groups[0].lost).toBe(2)
    expect(groups[0].correctCount).toBe(1)
    expect(groups[0].wrongCount).toBe(1)
    expect(groups[0].allCorrect).toBe(false)
    expect(groups[0].allWrong).toBe(false)
  })

  it('全对 / 全错分别标记出来', () => {
    const allRight = groupReviews([review({ position: 1, scenario: scenario(1, 'A', 1, 1) })])
    expect(allRight[0].allCorrect).toBe(true)

    const allWrong = groupReviews([
      review({ position: 1, points: 4, earned: 0, ratio: 0, is_correct: false, scenario: scenario(1, 'A', 1, 1) }),
    ])
    expect(allWrong[0].allWrong).toBe(true)
  })

  it('空输入返回空数组', () => {
    expect(groupReviews()).toEqual([])
    expect(groupReviews([])).toEqual([])
  })
})

describe('groupQuestionStats', () => {
  it('按场景归类逐题正确率，散题单独成组', () => {
    const groups = groupQuestionStats([
      { question_id: 11, position: 1, scenario: scenario(5, '智慧校园', 1, 2) },
      { question_id: 12, position: 2, scenario: scenario(5, '智慧校园', 2, 2) },
      { question_id: 99, position: 3, scenario: null },
    ])
    expect(groups.map(g => g.key)).toEqual(['scenario-5', 'item-3'])
    expect(groups[0].rows.map(r => r.position)).toEqual([1, 2])
    expect(groups[1].scenario).toBeNull()
  })
})
