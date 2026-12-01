// 组卷难度配比：把「抽 N 道选择题」拆成容易/中等/困难三档。
//
// 后端 quiz_snapshot._select_choice_questions 严格按配比逐档抽题，
// 配比里没有的档位一道都不会抽（例如 {easy: 10} 就永远抽不到中等和困难）。
// 所以表单必须显式给出三档数量，缺省按 7:2:1 分配。

export const DIFFICULTIES = ['easy', 'medium', 'hard']

export const DIFFICULTY_LABELS = { easy: '容易', medium: '中等', hard: '困难' }

// 缺省比例：7 容易 / 2 中等 / 1 困难
const DEFAULT_WEIGHTS = { easy: 7, medium: 2, hard: 1 }

export function ratioTotal(ratio) {
  return DIFFICULTIES.reduce((sum, key) => sum + (Number(ratio?.[key]) || 0), 0)
}

function normalizeCount(value) {
  const num = Number(value)
  if (!Number.isFinite(num) || num <= 0) return 0
  return Math.round(num)
}

/**
 * 按 7:2:1 拆分总题数。总数不足 3 时优先保容易，其次中等，
 * 保证三档合计恰好等于总题数（后端要求合计不超过总题数）。
 */
export function splitRatio(total) {
  const count = normalizeCount(total)
  const result = { easy: 0, medium: 0, hard: 0 }
  if (!count) return result

  const weightSum = DEFAULT_WEIGHTS.easy + DEFAULT_WEIGHTS.medium + DEFAULT_WEIGHTS.hard
  DIFFICULTIES.forEach((key) => {
    result[key] = Math.floor((count * DEFAULT_WEIGHTS[key]) / weightSum)
  })

  // 余数按权重从大到小补齐，保证合计等于 count
  let rest = count - ratioTotal(result)
  const order = [...DIFFICULTIES].sort((a, b) => DEFAULT_WEIGHTS[b] - DEFAULT_WEIGHTS[a])
  let index = 0
  while (rest > 0) {
    result[order[index % order.length]] += 1
    rest -= 1
    index += 1
  }
  return result
}

/**
 * 题数变化时按当前三档比例等比缩放，保持老师已调过的形状；
 * 原配比为空或全 0 时退回 7:2:1。
 */
export function scaleRatio(ratio, total) {
  const count = normalizeCount(total)
  const current = ratioTotal(ratio)
  if (!count) return { easy: 0, medium: 0, hard: 0 }
  if (!current) return splitRatio(count)

  const raw = DIFFICULTIES.map(key => ((Number(ratio?.[key]) || 0) / current) * count)
  const result = {}
  DIFFICULTIES.forEach((key, i) => { result[key] = Math.floor(raw[i]) })

  let rest = count - ratioTotal(result)
  // 余数优先给小数部分大的档位，避免全被容易吃掉
  const remainders = DIFFICULTIES
    .map((key, i) => ({ key, frac: raw[i] - Math.floor(raw[i]) }))
    .sort((a, b) => b.frac - a.frac)
  let index = 0
  while (rest > 0) {
    result[remainders[index % remainders.length].key] += 1
    rest -= 1
    index += 1
  }
  return result
}

/** 配比是否可提交：合计不超过选择题数，且没有负数/非法值。 */
export function validateRatio(ratio, questionCount) {
  const count = normalizeCount(questionCount)
  const values = DIFFICULTIES.map(key => Number(ratio?.[key]) || 0)
  if (values.some(value => !Number.isFinite(value) || value < 0)) {
    return '难度题数必须是非负整数'
  }
  if (values.some(value => !Number.isInteger(value))) {
    return '难度题数必须是整数'
  }
  if (ratioTotal(ratio) > count) {
    return `三档合计 ${ratioTotal(ratio)} 题，超过选择题总数 ${count} 题`
  }
  return ''
}
