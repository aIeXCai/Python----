// 操作题作答的公共口径：判断"是否已答"必须和判分的小项口径一致，
// 否则进度点会显示已答、判分却按未答算 0 分。
export const KIND_LABEL = {
  choice: '单选题',
  single_choice: '单选题',
  match: '连线题',
  choice_match: '匹配题',
  order: '排序题',
  html_programming: 'HTML 编程题',
}

/** HTML 题不靠选项作答，只认服务器确认保存过的那份文件。 */
export function isHtmlKind(item) {
  return item?.kind === 'html_programming'
}

export function isChoiceKind(item) {
  const kind = item?.kind || 'choice'
  return kind === 'choice' || kind === 'single_choice'
}

export function isAnswered(item, answer) {
  if (!item) return false
  const kind = item.kind || 'choice'
  if (kind === 'choice' || kind === 'single_choice') return Boolean(answer)
  if (kind === 'html_programming') {
    // 只有服务器确认保存后才算已答，本地选了文件但没传成功不算
    return Boolean(answer && answer.filename)
  }
  if (kind === 'match') {
    const total = item.left?.length || 0
    return total > 0 && answer && typeof answer === 'object'
      && Object.keys(answer).length === total
  }
  if (kind === 'choice_match') {
    const total = item.groups?.length || 0
    return total > 0 && answer && typeof answer === 'object'
      && Object.keys(answer).length === total
  }
  if (kind === 'order') {
    const total = item.steps?.length || 0
    return total > 0 && Array.isArray(answer) && answer.length === total
  }
  return Boolean(answer)
}

export function answeredCount(questions, answers) {
  return questions.filter(item => isAnswered(item, answers[item?.id])).length
}

/** 连线题已连对数，用于"已连 2/4"提示。 */
export function pairCount(item, answer) {
  if (!answer || typeof answer !== 'object') return 0
  const valid = new Set((item?.right || []).map(row => row.id))
  return Object.values(answer).filter(value => valid.has(value)).length
}

/**
 * 把题目按「页」切开：同一场景的连续小题算一页，其余一题一页。
 *
 * 快照保证场景组内相邻，所以只要和上一题场景相同就并进同页；
 * 场景 id 为空（普通选择题、散装操作题）时各自单独成页。
 */
export function buildPages(questions) {
  const pages = []
  ;(questions || []).forEach((item) => {
    const scenarioId = item?.scenario?.id ?? null
    const last = pages[pages.length - 1]
    if (scenarioId !== null && last?.scenarioId === scenarioId) {
      last.items.push(item)
      return
    }
    pages.push({ scenarioId, items: [item] })
  })
  return pages
}

/** 某道题落在第几页（0 起），找不到时回落到第一页。 */
export function pageIndexOf(pages, itemId) {
  const index = (pages || []).findIndex(page => page.items.some(item => item?.id === itemId))
  return index < 0 ? 0 : index
}

