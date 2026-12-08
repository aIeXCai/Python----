import { API_BASE_URL } from './config.js'
import { fetchJsonResilient } from './waf.js'

/**
 * 信息科技课 API — 前端调用层
 * BASE: /api/info/（学生端）、/api/admin/info/（教师端）
 */

// ─── 学生端：小测 ─────────────────────────────────────────────────────────────

/**
 * 获取当前开放的小测列表（含最近一次已完成成绩和下一步动作）
 * GET /api/info/quizzes/
 */
export async function getInfoQuizzes() {
  const res = await fetch(`${API_BASE}/info/quizzes/`, authHeaders())
  handleAuthError(res)
  return res.json()
}

/**
 * 获取某小测的安全元数据（不创建试卷、不返回题目答案）
 * GET /api/info/quizzes/:id/
 */
export async function getInfoQuizDetail(sessionId) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/`, authHeaders())
  handleAuthError(res)
  return res.json()
}

/** Start or idempotently resume the student's fixed paper. */
export async function startInfoQuizAttempt(sessionId) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/attempt/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
  })
  return parseJsonResponse(res)
}

export async function getInfoQuizAttempt(sessionId) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/attempt/`, authHeaders())
  return parseJsonResponse(res)
}

export async function saveInfoQuizAnswers(sessionId, payload, { keepalive = false } = {}) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/attempt/answers/`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify(payload),
    keepalive,
  })
  return parseJsonResponse(res)
}

export async function submitInfoQuizAttempt(sessionId, payload) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/attempt/submit/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

/**
 * 查看我的小测成绩+错题解析
 * GET /api/info/quizzes/:id/result/
 */
export async function getInfoQuizResult(sessionId) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/result/`, authHeaders())
  handleAuthError(res)
  return res.json()
}

// ─── 学生端：海克斯抽卡 ──────────────────────────────────────────────────────

/**
 * 首次作答前选择是否注入海克斯能量（每场只决定一次，重复调用返回原选择）
 * POST /api/info/quizzes/:id/hex/opt-in/
 * @param {boolean} inject true=注入，false=老实答题
 */
export async function optInInfoQuizHex(sessionId, inject) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/hex/opt-in/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify({ inject }),
  })
  return parseJsonResponse(res)
}

/**
 * 抽一张海克斯（服务端抽、幂等；已抽过会原样返回）
 * POST /api/info/quizzes/:id/hex/draw/
 * @param {{ refresh?: boolean }} [payload] refresh 预留给积分刷新，当前未开放
 */
export async function drawInfoQuizHex(sessionId, payload = {}) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/hex/draw/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

/**
 * 「跳过一题」：指定 1 道题不计入总分；传 clear 取消指定
 * POST /api/info/quizzes/:id/hex/skip/
 */
export async function skipInfoQuizHexQuestion(sessionId, position) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/hex/skip/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify({ position }),
  })
  return parseJsonResponse(res)
}

export async function clearInfoQuizHexSkip(sessionId) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/hex/skip/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify({ clear: true }),
  })
  return parseJsonResponse(res)
}

/**
 * 当前作答的海克斯状态（刷新页面后恢复卡面）
 * GET /api/info/quizzes/:id/hex/state/
 */
export async function getInfoQuizHexState(sessionId) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/hex/state/`, authHeaders())
  return parseJsonResponse(res)
}

/**
 * 「错题洗牌」：把当前正在看的题换成一道新题。
 * 自动触发，冷却中/次数用尽/没有备用题都会返回 200 + replaced=false。
 * POST /api/info/quizzes/:id/hex/shuffle/
 */
export async function shuffleInfoQuizHex(sessionId, payload) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/hex/shuffle/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

export async function useInfoQuizHex(sessionId, payload) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/hex/use/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

/**
 * 「时间静止」暂停 / 继续倒计时。
 * POST /api/info/quizzes/:id/hex/time-stop/
 */
export async function toggleInfoQuizHexTimeStop(sessionId, payload) {
  const res = await fetch(`${API_BASE}/info/quizzes/${sessionId}/hex/time-stop/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeadersObj() },
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

// ─── 教师端：海克斯卡池 ──────────────────────────────────────────────────────

/**
 * 卡池定义（含未实现的卡，供老师提前禁用）
 * GET /api/admin/info/hex/cards/
 */
export async function getHexCatalog() {
  const res = await fetch(`${API_BASE}/admin/info/hex/cards/`, adminHeaders())
  handleAuthError(res)
  return res.json()
}

// ─── 教师端：单元 ────────────────────────────────────────────────────────────

/**
 * 获取单元列表
 * GET /api/admin/info/units/
 */
export async function getUnits() {
  const res = await fetch(`${API_BASE}/admin/info/units/`, adminHeaders())
  handleAuthError(res)
  return res.json()
}

/**
 * 创建单元
 * POST /api/admin/info/units/create/
 * @param {{ name: string, display_name: string, order?: number }} data
 */
export async function createUnit(data) {
  const res = await fetch(`${API_BASE}/admin/info/units/create/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify(data),
  })
  handleAuthError(res)
  return res.json()
}

// ─── 教师端：题库 ────────────────────────────────────────────────────────────

/**
 * 获取题库列表（支持 ?unit=xxx & ?difficulty=xxx & ?q=搜索）
 * GET /api/admin/info/questions/
 */
export async function getQuestions(params = {}) {
  const qs = new URLSearchParams(params).toString()
  const res = await fetch(`${API_BASE}/admin/info/questions/${qs ? '?' + qs : ''}`, adminHeaders())
  handleAuthError(res)
  return res.json()
}

/**
 * 新增题目
 * POST /api/admin/info/questions/
 */
export async function createQuestion(data) {
  const res = await fetch(`${API_BASE}/admin/info/questions/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify(data),
  })
  handleAuthError(res)
  return res.json()
}

/**
 * 修改题目
 * PUT /api/admin/info/questions/:id/
 */
export async function updateQuestion(id, data) {
  const res = await fetch(`${API_BASE}/admin/info/questions/${id}/`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify(data),
  })
  handleAuthError(res)
  return res.json()
}

/**
 * 删除题目
 * DELETE /api/admin/info/questions/:id/delete/
 */
export async function deleteQuestion(id) {
  const res = await fetch(`${API_BASE}/admin/info/questions/${id}/delete/`, {
    method: 'DELETE',
    ...adminHeaders(),
  })
  handleAuthError(res)
  return res.json()
}

/**
 * 批量导入题目（JSON）
 * POST /api/admin/info/questions/import/
 * @param {{ questions: Array, unit_name?: string, unit_display_name?: string }} data
 */
export async function importQuestions(data) {
  const res = await fetch(`${API_BASE}/admin/info/questions/import/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify(data),
  })
  handleAuthError(res)
  return res.json()
}

// ─── 教师端：小测管理 ─────────────────────────────────────────────────────────

/**
 * 获取小测列表
 * GET /api/admin/info/sessions/
 */
export async function getSessions() {
  const res = await fetch(`${API_BASE}/admin/info/sessions/`, adminHeaders())
  handleAuthError(res)
  return res.json()
}

/**
 * 创建小测
 * POST /api/admin/info/sessions/create/
 * @param {{ title, units: number[], num_questions, difficulty_ratio: {}, time_limit?: number, is_visible: boolean, visible_grades: string[] }} data
 */
export async function createSession(data) {
  const res = await fetch(`${API_BASE}/admin/info/sessions/create/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify(data),
  })
  handleAuthError(res)
  return res.json()
}

/**
 * 修改小测
 * PUT /api/admin/info/sessions/:id/
 */
export async function updateSession(id, data) {
  const res = await fetch(`${API_BASE}/admin/info/sessions/${id}/`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify(data),
  })
  handleAuthError(res)
  return res.json()
}

/**
 * 删除小测
 * DELETE /api/admin/info/sessions/:id/delete/
 */
export async function deleteSession(id) {
  const res = await fetch(`${API_BASE}/admin/info/sessions/${id}/delete/`, {
    method: 'DELETE',
    ...adminHeaders(),
  })
  handleAuthError(res)
  return res.json()
}

/**
 * 切换小测可见性
 * PATCH /api/admin/info/sessions/:id/toggle/
 * @param {{ is_visible: boolean, visible_grades?: string[] }} data
 */
export async function toggleSession(id, data) {
  const res = await fetch(`${API_BASE}/admin/info/sessions/${id}/toggle/`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify(data),
  })
  handleAuthError(res)
  return res.json()
}

export async function setSessionStatus(id, data) {
  const res = await fetch(`${API_BASE}/admin/info/sessions/${id}/status/`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify(data),
  })
  return parseJsonResponse(res)
}

export async function resetInfoQuizAttempt(sessionId, studentId, reason) {
  const res = await fetch(`${API_BASE}/admin/info/sessions/${sessionId}/students/${studentId}/reset/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...adminHeadersObj() },
    body: JSON.stringify({ reason }),
  })
  return parseJsonResponse(res)
}

// ─── 教师端：成绩统计 ─────────────────────────────────────────────────────────

/**
 * 全局概览
 * GET /api/admin/info/stats/overview/
 */
export async function getStatsOverview() {
  const res = await fetch(`${API_BASE}/admin/info/stats/overview/`, adminHeaders())
  handleAuthError(res)
  return res.json()
}

/**
 * 按小测统计列表
 * GET /api/admin/info/stats/sessions/
 */
export async function getStatsSessions() {
  const res = await fetch(`${API_BASE}/admin/info/stats/sessions/`, adminHeaders())
  handleAuthError(res)
  return res.json()
}

/**
 * 某小测详细统计（含题目错误率）
 * GET /api/admin/info/stats/sessions/:id/
 */
export async function getStatsSessionDetail(sessionId, params = {}) {
  const query = new URLSearchParams()
  if (params.grade) query.set('grade', params.grade)
  if (params.class_num) query.set('class_num', params.class_num)
  const suffix = query.toString() ? `?${query}` : ''
  const res = await fetch(`${API_BASE}/admin/info/stats/sessions/${sessionId}/${suffix}`, adminHeaders())
  handleAuthError(res)
  return res.json()
}

/**
 * 按年级详细统计
 * GET /api/admin/info/stats/grade/:grade/
 */
export async function getStatsGrade(grade) {
  const res = await fetch(`${API_BASE}/admin/info/stats/grade/${encodeURIComponent(grade)}/`, adminHeaders())
  handleAuthError(res)
  return res.json()
}

/**
 * 教师查看某次作答的逐题解析（与学生成绩页同一套结构）
 * GET /api/admin/info/submissions/:id/review/
 */
export async function getAdminSubmissionReview(attemptId) {
  const res = await fetch(`${API_BASE}/admin/info/submissions/${attemptId}/review/`, adminHeaders())
  return parseJsonResponse(res)
}

// ─── 题干配图上传（AI 课题库编辑共用同一接口） ───────────────────────────────

/**
 * 上传一张题干配图，返回 { url, markdown, alt, size }
 * POST /api/admin/info/images/  multipart: file
 */
export async function uploadQuestionImage(file, { alt = '' } = {}) {
  const body = new FormData()
  body.append('file', file)
  if (alt) body.append('alt', alt)
  const res = await fetch(`${API_BASE}/admin/info/images/`, {
    method: 'POST',
    headers: adminHeadersObj(),
    body,
  })
  return parseJsonResponse(res)
}

/**
 * 上传并直接返回可粘进题干的 Markdown（老师出题时的常用入口）
 */
export async function uploadQuestionImageMarkdown(file, { alt = '' } = {}) {
  if (!file) throw new Error('没有选择图片。')
  if (file.type && !file.type.startsWith('image/')) throw new Error('只能插入图片文件。')
  const data = await uploadQuestionImage(file, { alt })
  return data.markdown || `![题图](${data.url})`
}

// ─── 操作题库（连线 / 匹配 / 排序） ──────────────────────────────────────────

/**
 * 操作题库列表
 * GET /api/admin/info/operation-questions/?grade=&big_unit_name=&unit=&kind=&q=
 */
export async function listOperationQuestions({ grade, bigUnit, unit, kind, difficulty, q } = {}) {
  const params = new URLSearchParams()
  if (grade) params.set('grade', grade)
  if (bigUnit) params.set('big_unit_name', bigUnit)
  if (unit) params.set('unit', unit)
  if (kind) params.set('kind', kind)
  if (difficulty) params.set('difficulty', difficulty)
  if (q) params.set('q', q)
  const query = params.toString()
  const res = await fetch(`${API_BASE}/admin/info/operation-questions/${query ? `?${query}` : ''}`, adminHeaders())
  return parseJsonResponse(res)
}

export async function createOperationQuestion(payload) {
  const res = await fetch(`${API_BASE}/admin/info/operation-questions/create/`, {
    method: 'POST',
    headers: adminHeaders().headers,
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

export async function updateOperationQuestion(id, payload) {
  const res = await fetch(`${API_BASE}/admin/info/operation-questions/${id}/`, {
    method: 'PUT',
    headers: adminHeaders().headers,
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

export async function deleteOperationQuestion(id) {
  const res = await fetch(`${API_BASE}/admin/info/operation-questions/${id}/delete/`, {
    method: 'DELETE',
    headers: adminHeadersObj(),
  })
  return parseJsonResponse(res)
}

/**
 * 批量导入操作题。questions 里可以带 type/leftItems/... 原始写法，服务端会归一；
 * 传 scenario / scenario_intro 时整批题会落进同一个场景包。
 */
export async function importOperationQuestions(body) {
  // 操作题题干/素材里同样可能带 Markdown 行内代码，会被云 WAF 拦成 403 HTML，
  // 这里用同一套兜底：直传被拦就自动编码重发一次
  const { response: res, data } = await fetchJsonResilient(
    `${API_BASE}/admin/info/operation-questions/import/`,
    { method: 'POST', headers: adminHeaders().headers, body: JSON.stringify(body) },
  )
  handleAuthError(res)
  if (!res.ok) {
    const payload = data || {}
    const error = new Error(payload.error || `请求失败（${res.status}）`)
    error.code = payload.code || 'request_failed'
    error.status = res.status
    error.data = payload
    throw error
  }
  return data
}

// ─── 操作题场景（大题包）────────────────────────────────────────────────────

export async function listOperationScenarios({ grade, unit, q } = {}) {
  const params = new URLSearchParams()
  if (grade) params.set('grade', grade)
  if (unit) params.set('unit', unit)
  if (q) params.set('q', q)
  const query = params.toString()
  const res = await fetch(`${API_BASE}/admin/info/operation-scenarios/${query ? `?${query}` : ''}`, adminHeaders())
  return parseJsonResponse(res)
}

export async function createOperationScenario(payload) {
  const res = await fetch(`${API_BASE}/admin/info/operation-scenarios/create/`, {
    method: 'POST',
    headers: adminHeaders().headers,
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

export async function updateOperationScenario(id, payload) {
  const res = await fetch(`${API_BASE}/admin/info/operation-scenarios/${id}/`, {
    method: 'PUT',
    headers: adminHeaders().headers,
    body: JSON.stringify(payload),
  })
  return parseJsonResponse(res)
}

/** withQuestions=true 时连场景内的小题一起删。 */
export async function deleteOperationScenario(id, withQuestions = false) {
  const suffix = withQuestions ? '?with_questions=1' : ''
  const res = await fetch(`${API_BASE}/admin/info/operation-scenarios/${id}/delete/${suffix}`, {
    method: 'DELETE',
    headers: adminHeadersObj(),
  })
  return parseJsonResponse(res)
}

// ─── HTML 编程题（PRD 2026-12-08） ──────────────────────────────────────────

/**
 * 上传模板，识别里面的空位编号。只解析不入库，老师确认后再保存。
 * POST /api/admin/info/operation-questions/html/inspect/
 */
export async function inspectHtmlTemplate(file) {
  if (!file) throw new Error('请先选择 HTML 模板文件')
  const form = new FormData()
  form.append('template', file)
  const res = await fetch(`${API_BASE}/admin/info/operation-questions/html/inspect/`, {
    method: 'POST',
    // 不能手写 Content-Type：multipart 的 boundary 必须由浏览器生成
    headers: adminHeadersObj(),
    body: form,
  })
  return parseJsonResponse(res)
}

/** 新建/修改 HTML 编程题。metadata 走 JSON 字段，模板与备用 ZIP 走文件字段。 */
export async function createHtmlProgrammingQuestion({ metadata, template, assetZip } = {}) {
  const form = new FormData()
  form.append('metadata', JSON.stringify(metadata || {}))
  if (template) form.append('template', template)
  if (assetZip) form.append('asset_zip', assetZip)
  const res = await fetch(`${API_BASE}/admin/info/operation-questions/create/`, {
    method: 'POST',
    headers: adminHeadersObj(),
    body: form,
  })
  return parseJsonResponse(res)
}

export async function updateHtmlProgrammingQuestion(id, { metadata, template, assetZip } = {}) {
  const form = new FormData()
  form.append('metadata', JSON.stringify(metadata || {}))
  // 省略 template 表示沿用当前模板；换模板就必须重传，服务端会重新识别空位
  if (template) form.append('template', template)
  if (assetZip) form.append('asset_zip', assetZip)
  const res = await fetch(`${API_BASE}/admin/info/operation-questions/${id}/`, {
    method: 'PUT',
    headers: adminHeadersObj(),
    body: form,
  })
  return parseJsonResponse(res)
}

/**
 * 学生上传单个 HTML 文件。
 * POST /api/info/quizzes/:id/attempt/html-files/:itemId/
 */
export async function uploadInfoQuizHtmlFile(sessionId, itemId, {
  attemptId, expectedVersion = 0, file,
} = {}) {
  if (!file) throw new Error('请选择要上传的文件')
  const form = new FormData()
  form.append('attempt_id', String(attemptId))
  form.append('expected_file_version', String(expectedVersion))
  form.append('file', file)
  const res = await fetch(
    `${API_BASE}/info/quizzes/${sessionId}/attempt/html-files/${encodeURIComponent(itemId)}/`,
    { method: 'POST', headers: authHeadersObj(), body: form },
  )
  return parseJsonResponse(res)
}

/** 取模板或备用素材包，返回 Blob 供前端触发下载。 */
export async function fetchInfoQuizHtmlMaterial(sessionId, itemId, asset, attemptId) {
  const suffix = attemptId ? `?attempt_id=${encodeURIComponent(attemptId)}` : ''
  const res = await fetch(
    `${API_BASE}/info/quizzes/${sessionId}/attempt/html-files/${encodeURIComponent(itemId)}/materials/${asset}/${suffix}`,
    authHeaders(),
  )
  handleAuthError(res)
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    const error = new Error(data.error || `下载失败（${res.status}）`)
    error.code = data.code || 'request_failed'
    throw error
  }
  return res.blob()
}

/** 教师下载某次作答上传的原件。 */
export async function downloadInfoSubmissionHtmlFile(attemptId, itemId) {
  const res = await fetch(
    `${API_BASE}/admin/info/submissions/${attemptId}/html-files/${encodeURIComponent(itemId)}/`,
    adminHeaders(),
  )
  handleAuthError(res)
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    const error = new Error(data.error || `下载失败（${res.status}）`)
    error.code = data.code || 'request_failed'
    throw error
  }
  return res.blob()
}

// ─── 内部工具 ────────────────────────────────────────────────────────────────

const API_BASE = API_BASE_URL

function getToken() {
  return localStorage.getItem('token')
}

function authHeaders() {
  return {
    headers: {
      'Authorization': `Token ${getToken()}`,
    },
  }
}

function authHeadersObj() {
  return { 'Authorization': `Token ${getToken()}` }
}

function adminHeaders() {
  const token = getToken()
  return {
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Token ${token}`,
    },
  }
}

function adminHeadersObj() {
  return { 'Authorization': `Token ${getToken()}` }
}

function handleAuthError(res) {
  if (res.status === 401) {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    window.location.href = '/login'
    throw new Error('Unauthorized')
  }
}

async function parseJsonResponse(res) {
  handleAuthError(res)
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const error = new Error(data.error || `请求失败（${res.status}）`)
    error.code = data.code || 'request_failed'
    error.status = res.status
    error.data = data
    throw error
  }
  return data
}
