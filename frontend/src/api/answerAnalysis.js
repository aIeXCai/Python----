import { request } from './index.js'

const PREFIXES = {
  info: '/admin/info/answer-analysis',
  ai: '/ai/admin/answer-analysis',
}

/** 课程白名单校验，避免把任意字符串拼进接口地址。 */
function analysisPrefix(course) {
  if (!Object.prototype.hasOwnProperty.call(PREFIXES, course)) {
    throw new Error(`不支持的课程：${course}`)
  }
  return PREFIXES[course]
}

export async function getAnswerAnalysisSessions(course) {
  const payload = await request(`${analysisPrefix(course)}/sessions/`)
  // 后端返回 { sessions, grade_classes }；保留对裸数组的兼容，方便复用旧测试桩。
  if (Array.isArray(payload)) return { sessions: payload, gradeClasses: {} }
  return {
    sessions: Array.isArray(payload?.sessions) ? payload.sessions : [],
    gradeClasses: payload?.grade_classes && typeof payload.grade_classes === 'object'
      ? payload.grade_classes
      : {},
  }
}

export function getAnswerAnalysisFilters(course, sessionId) {
  return request(`${analysisPrefix(course)}/sessions/${encodeURIComponent(sessionId)}/filters/`)
}

export function getAnswerAnalysis(course, sessionId, { grade = '', classNums = [], attempt = 'first' } = {}) {
  const params = new URLSearchParams()
  if (grade) params.set('grade', grade)
  for (const classNum of classNums || []) {
    if (classNum !== '' && classNum != null) params.append('class_num', String(classNum))
  }
  if (attempt) params.set('attempt', attempt)
  const query = params.toString()
  const path = `${analysisPrefix(course)}/sessions/${encodeURIComponent(sessionId)}/${query ? `?${query}` : ''}`
  return request(path)
}
