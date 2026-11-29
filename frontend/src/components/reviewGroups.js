/**
 * 逐题解析按场景归组。
 *
 * 后端 `result_review.build_question_reviews` 给每题带 `scenario`
 * `{id, name, intro, index, question_count}`，同一场景的题在快照里本来就相邻。
 * 这里只做一件事：把相邻的同场景小题收进一个组，散题各自成组，
 * 让成绩页 / 答卷弹窗能按「一大题」成块渲染，而不是每题重复一遍场景名。
 */

const round2 = value => Math.round((Number(value) || 0) * 100) / 100

function summarize(items) {
  const points = round2(items.reduce((sum, row) => sum + (Number(row.points) || 0), 0))
  const earned = round2(items.reduce((sum, row) => sum + (Number(row.earned) || 0), 0))
  const correctCount = items.filter(row => row.is_correct).length
  return {
    points,
    earned,
    lost: round2(points - earned),
    correctCount,
    wrongCount: items.length - correctCount,
    allCorrect: items.length > 0 && correctCount === items.length,
    allWrong: items.length > 0 && correctCount === 0 && earned === 0,
  }
}

/**
 * @param {Array} reviews 后端 question_reviews（已按 position 排序）
 * @returns {Array<{key, scenario, items, points, earned, lost, correctCount, wrongCount, allCorrect, allWrong}>}
 */
export function groupReviews(reviews = []) {
  const groups = []
  const byScenario = new Map()

  for (const review of reviews) {
    const scenario = review?.scenario
    if (scenario?.id != null) {
      let group = byScenario.get(scenario.id)
      if (!group) {
        group = { key: `scenario-${scenario.id}`, scenario, items: [] }
        byScenario.set(scenario.id, group)
        groups.push(group)
      }
      group.items.push(review)
    } else {
      groups.push({ key: `item-${review.item_id}`, scenario: null, items: [review] })
    }
  }

  return groups.map(group => ({
    ...group,
    items: [...group.items].sort((a, b) => (Number(a.position) || 0) - (Number(b.position) || 0)),
    ...summarize(group.items),
  }))
}

export default groupReviews

/**
 * 场次统计的逐题正确率也按场景归类（教师端右栏用）。
 * 行结构：{position, kind, points, scenario, correct_rate, avg_ratio, avg_earned}
 */
export function groupQuestionStats(rows = []) {
  const groups = []
  const byScenario = new Map()

  for (const row of rows) {
    const scenario = row?.scenario
    if (scenario?.id != null) {
      let group = byScenario.get(scenario.id)
      if (!group) {
        group = { key: `scenario-${scenario.id}`, scenario, rows: [] }
        byScenario.set(scenario.id, group)
        groups.push(group)
      }
      group.rows.push(row)
    } else {
      groups.push({ key: `item-${row.position}`, scenario: null, rows: [row] })
    }
  }

  return groups.map(group => ({
    ...group,
    rows: [...group.rows].sort((a, b) => (Number(a.position) || 0) - (Number(b.position) || 0)),
  }))
}
