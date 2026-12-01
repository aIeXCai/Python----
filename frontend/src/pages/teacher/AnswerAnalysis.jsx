import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, BarChart3, Download } from 'lucide-react'
import {
  getAnswerAnalysis,
  getAnswerAnalysisFilters,
  getAnswerAnalysisSessions,
} from '../../api/answerAnalysis.js'
import {
  buildClassOptions,
  buildClassOptionsFromMap,
  buildGradeOptions,
  buildSessionGroups,
  buildUnitOptions,
} from './answerAnalysisFilters.js'

const PAGE_PATH = '/teacher/answer-analysis'
const COURSE_OPTIONS = [
  { value: 'info', label: '信息科技' },
  { value: 'ai', label: 'AI 课' },
]
const ATTEMPT_OPTIONS = [
  { value: 'first', label: '首次已结算' },
  { value: 'best', label: '历史最高分那次' },
]
const DIFFICULTY_LABEL = { easy: '容易', medium: '中等', hard: '困难' }
const DIFFICULTY_RANK = { easy: 1, medium: 2, hard: 3 }
const RATE_TONE_STYLE = {
  green: { background: '#e8f7ee', color: '#1b8a4b' },
  yellow: { background: '#fff7e0', color: '#9a6b00' },
  red: { background: '#fdecea', color: '#c0392b' },
  none: { background: '#f5f5f5', color: '#999' },
}

const cardStyle = {
  background: 'white', borderRadius: 14, padding: '20px 24px',
  boxShadow: '0 2px 10px rgba(0,0,0,0.06)', marginBottom: 20,
}
const controlStyle = {
  padding: '6px 10px', borderRadius: 8, border: '1.5px solid #ddd',
  fontSize: 13, minWidth: 0, width: '100%', boxSizing: 'border-box',
}
// 筛选栏固定单行：每项按 flex 比例分宽，靠底部对齐，控件被压缩时文字省略。
const filterFieldStyle = {
  display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13, color: '#555',
  flex: '1 1 0', minWidth: 0,
}
const buttonStyle = {
  padding: '6px 12px', borderRadius: 8, border: '1.5px solid #667eea',
  background: 'white', color: '#667eea', cursor: 'pointer',
  fontWeight: 700, fontSize: 13,
}

function parseQuery(search) {
  const params = new URLSearchParams(search)
  const errors = []
  const rawCourse = params.get('course')
  let course = 'info'
  if (rawCourse) {
    if (COURSE_OPTIONS.some(option => option.value === rawCourse)) course = rawCourse
    else errors.push(`课程参数「${rawCourse}」无效，已切换为信息科技`)
  }
  const rawAttempt = params.get('attempt')
  let attempt = 'first'
  if (rawAttempt) {
    if (ATTEMPT_OPTIONS.some(option => option.value === rawAttempt)) attempt = rawAttempt
    else errors.push(`答卷口径参数「${rawAttempt}」无效，已使用首次已结算`)
  }
  const session = params.get('session') || ''
  const grade = params.get('grade') || ''
  const classNums = [...new Set(params.getAll('class_num').map(value => value.trim()).filter(Boolean))]
  return { course, session, grade, classNums, attempt, errors }
}

function rateValue(item) {
  const drawn = Number(item?.drawn_count) || 0
  return drawn > 0 ? (Number(item?.correct_count) || 0) / drawn : null
}

function formatRate(item) {
  const rate = rateValue(item)
  return rate == null ? '—' : `${Math.round(rate * 100)}%`
}

function formatFraction(item) {
  const drawn = Number(item?.drawn_count) || 0
  const correct = Number(item?.correct_count) || 0
  return `${correct}/${drawn}`
}

function formatKnowledgePoint(item) {
  return String(item?.knowledge_point ?? '').trim() || '—'
}

function rateTone(item) {
  const rate = rateValue(item)
  if (rate == null) return 'none'
  if (rate >= 0.8) return 'green'
  if (rate >= 0.6) return 'yellow'
  return 'red'
}

function sortItems(items, sort) {
  const list = Array.isArray(items) ? [...items] : []
  const byOrdinal = (a, b) => (Number(a.ordinal) || 0) - (Number(b.ordinal) || 0)
  if (sort === 'default') {
    // 小节顺序以接口给出的顺序为准，组内按题库原序号排列。
    const sectionOrder = new Map()
    list.forEach((item, index) => {
      const section = String(item.section_label || '')
      if (!sectionOrder.has(section)) sectionOrder.set(section, index)
    })
    return list.sort((a, b) =>
      sectionOrder.get(String(a.section_label || '')) - sectionOrder.get(String(b.section_label || '')) ||
      byOrdinal(a, b) ||
      String(a.key || '').localeCompare(String(b.key || ''), 'zh'))
  }
  if (sort.startsWith('difficulty')) {
    const ascending = sort === 'difficulty-asc'
    return list.sort((a, b) => {
      // 无难度信息的题始终置底，避免降序时混到最前。
      const aRank = DIFFICULTY_RANK[a.difficulty] ?? 4
      const bRank = DIFFICULTY_RANK[b.difficulty] ?? 4
      if (aRank === 4 && bRank === 4) return byOrdinal(a, b)
      if (aRank === 4) return 1
      if (bRank === 4) return -1
      return (ascending ? aRank - bRank : bRank - aRank) || byOrdinal(a, b)
    })
  }
  return list.sort((a, b) => {
    const aRate = rateValue(a)
    const bRate = rateValue(b)
    if (aRate == null && bRate == null) return byOrdinal(a, b)
    if (aRate == null) return 1
    if (bRate == null) return -1
    const byRate = sort === 'rate-asc' ? aRate - bRate : bRate - aRate
    return byRate || byOrdinal(a, b)
  })
}

function SortableHeader({ label, field, sort, onSort }) {
  const active = sort.startsWith(field)
  const direction = active ? (sort.endsWith('asc') ? 'ascending' : 'descending') : 'none'
  const indicator = active ? (sort.endsWith('asc') ? '↑' : '↓') : '↕'
  return (
    <th
      aria-label={label}
      aria-sort={direction}
      tabIndex={0}
      title="点击切换升序/降序，第三次点击恢复默认"
      onClick={() => onSort(field)}
      onKeyDown={event => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          onSort(field)
        }
      }}
      style={{
        padding: '10px 14px', textAlign: 'center', borderBottom: '2px solid #e0e0e0',
        whiteSpace: 'nowrap', cursor: 'pointer', userSelect: 'none',
        color: active ? '#667eea' : '#666', outlineOffset: -2,
      }}
    >
      {label}
      <span aria-hidden="true" style={{ marginLeft: 5, color: active ? '#667eea' : '#bbb' }}>{indicator}</span>
    </th>
  )
}

/** 题干等文本按普通字符串写入，避免以 = 开头时被 Excel 当成公式。 */
function safeText(value) {
  const text = String(value ?? '')
  return text.startsWith('=') ? `'${text}` : text
}

function pad(value) {
  return String(value).padStart(2, '0')
}

function dateStamp(now) {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

export default function AnswerAnalysis() {
  const initialQuery = useMemo(() => parseQuery(window.location.search), [])
  const [course, setCourse] = useState(initialQuery.course)
  const [sessionId, setSessionId] = useState(initialQuery.session)
  const [grade, setGrade] = useState(initialQuery.grade)
  const [unitId, setUnitId] = useState('')
  const [classNums, setClassNums] = useState(initialQuery.classNums)
  const [attempt, setAttempt] = useState(initialQuery.attempt)
  const [sessions, setSessions] = useState([])
  const [gradeClasses, setGradeClasses] = useState({})
  const [grades, setGrades] = useState([])
  const [filtersSession, setFiltersSession] = useState('')
  const [sessionsLoading, setSessionsLoading] = useState(true)
  const [filtersLoading, setFiltersLoading] = useState(false)
  const [dataLoading, setDataLoading] = useState(false)
  const [data, setData] = useState(null)
  const [queryError, setQueryError] = useState(initialQuery.errors.join('；'))
  const [validationError, setValidationError] = useState('')
  const [error, setError] = useState('')
  const [sort, setSort] = useState('default')
  const [classOpen, setClassOpen] = useState(false)
  const [exporting, setExporting] = useState(false)
  const classDropdownRef = useRef(null)
  // 三条请求链各自计数：同类型旧响应不得覆盖新结果，也不互相误伤。
  const sessionsSeq = useRef(0)
  const filtersSeq = useRef(0)
  const dataSeq = useRef(0)
  // 深链接中的年级/班级要等 filters 返回后按实际范围校验，先暂存原始值。
  const pendingDeepLink = useRef({
    course: initialQuery.course,
    session: initialQuery.session,
    grade: initialQuery.grade,
    classNums: initialQuery.classNums,
  })

  const classKey = classNums.join('|')
  // 班级可能在小测之前选好；用 ref 给 filters 回调读取当前值，避免把它塞进依赖触发重复请求。
  const classNumsRef = useRef(classNums)
  useEffect(() => { classNumsRef.current = classNums }, [classNums])
  const gradeRef = useRef(grade)
  useEffect(() => { gradeRef.current = grade }, [grade])

  // 班级下拉展开时，点空白处收起。
  useEffect(() => {
    if (!classOpen) return undefined
    function handleOutside(event) {
      if (classDropdownRef.current && !classDropdownRef.current.contains(event.target)) {
        setClassOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [classOpen])

  // 地址只保留业务标识和筛选项，排序不写回地址。
  useEffect(() => {
    const params = new URLSearchParams()
    params.set('course', course)
    if (sessionId) params.set('session', sessionId)
    if (grade) params.set('grade', grade)
    classNums.forEach(num => params.append('class_num', num))
    params.set('attempt', attempt)
    window.history.replaceState(null, '', `${PAGE_PATH}?${params.toString()}`)
  }, [course, sessionId, grade, classNums, attempt])

  // 课程切换（含首次进入）重新取该课程的小测列表，并带回年级/大单元/班级元数据。
  useEffect(() => {
    const token = ++sessionsSeq.current
    setSessionsLoading(true)
    setSessions([])
    setGradeClasses({})
    setFiltersSession('')
    setError('')
    getAnswerAnalysisSessions(course)
      .then(result => {
        if (token !== sessionsSeq.current) return
        const safeList = Array.isArray(result?.sessions) ? result.sessions : []
        const classMap = result?.gradeClasses && typeof result.gradeClasses === 'object'
          ? result.gradeClasses
          : {}
        setSessions(safeList)
        setGradeClasses(classMap)
        setSessionsLoading(false)

        const pending = pendingDeepLink.current
        const gradeOptions = buildGradeOptions(safeList, classMap)
        let nextGrade = ''
        if (pending.grade) {
          if (gradeOptions.some(item => item.value === pending.grade)) nextGrade = pending.grade
          else {
            setValidationError(previous => {
              const message = `年级「${pending.grade}」不在可选范围，已清空`
              return previous ? `${previous}；${message}` : message
            })
          }
        }

        let nextSession = ''
        if (pending.session) {
          const target = safeList.find(item => String(item.id) === String(pending.session))
          const targetGrades = Array.isArray(target?.grades) ? target.grades : []
          if (!target) {
            setValidationError(previous => {
              const message = `小测「${pending.session}」无效或无权查看，已清空选择`
              return previous ? `${previous}；${message}` : message
            })
          } else {
            nextSession = String(target.id)
            if (targetGrades.includes(pending.grade)) nextGrade = pending.grade
            else if (!nextGrade && targetGrades.length) nextGrade = targetGrades[0]
          }
        }
        if (!nextGrade && gradeOptions.length === 1) nextGrade = gradeOptions[0].value
        setGrade(nextGrade)
        setSessionId(nextSession)
        setUnitId('')
        if (!nextSession) setClassNums([])
        pendingDeepLink.current = { ...pending, session: '', grade: '' }
      })
      .catch(reason => {
        if (token !== sessionsSeq.current) return
        setSessionsLoading(false)
        setError(reason?.message || '小测列表加载失败')
        pendingDeepLink.current = { ...pendingDeepLink.current, session: '', grade: '' }
      })
  }, [course])

  // 小测确定后加载年级/班级范围，并校验已选年级与班级是否还在本场范围内。
  useEffect(() => {
    if (!sessionId) {
      setGrades([])
      // 班级排在年级那一层，清空小测（下游）不该反手把班级也清掉。
      setFiltersSession('')
      return undefined
    }
    const token = ++filtersSeq.current
    setFiltersLoading(true)
    setFiltersSession('')
    setData(null)
    setError('')
    getAnswerAnalysisFilters(course, sessionId)
      .then(payload => {
        if (token !== filtersSeq.current) return
        const list = Array.isArray(payload?.grades) ? payload.grades : []
        setGrades(list)
        setFiltersLoading(false)
        setFiltersSession(sessionId)

        const pending = pendingDeepLink.current
        const allowedGrades = list.map(item => String(item.value))
        let nextGrade = gradeRef.current
        if (nextGrade && !allowedGrades.includes(nextGrade)) {
          setValidationError(previous => {
            const message = `年级「${nextGrade}」不在本场可选范围，已清空`
            return previous ? `${previous}；${message}` : message
          })
          nextGrade = ''
        }
        if (!nextGrade && list.length) nextGrade = String(list[0].value)
        setGrade(nextGrade)

        const allowed = (list.find(item => String(item.value) === nextGrade)?.classes || [])
          .map(item => String(item.value))
        const wanted = pending.course === course && pending.classNums.length
          ? pending.classNums
          : classNumsRef.current
        const valid = wanted.filter(num => allowed.includes(String(num))).map(String)
        const invalid = wanted.filter(num => !allowed.includes(String(num)))
        setClassNums(valid)
        if (invalid.length) {
          setValidationError(previous => {
            const message = `班级「${invalid.join('、')}」不在本场范围，已忽略`
            return previous ? `${previous}；${message}` : message
          })
        }
        pendingDeepLink.current = { ...pending, grade: '', classNums: [] }
      })
      .catch(reason => {
        if (token !== filtersSeq.current) return
        setFiltersLoading(false)
        setError(reason?.message || '筛选范围加载失败')
        pendingDeepLink.current = { ...pendingDeepLink.current, grade: '', classNums: [] }
      })
    return undefined
  }, [course, sessionId])

  // 年级/班级/口径变化后取统计；token 保证旧响应不会覆盖新筛选的结果。
  useEffect(() => {
    if (!sessionId || !grade || filtersSession !== sessionId) {
      setData(null)
      setDataLoading(false)
      return undefined
    }
    const token = ++dataSeq.current
    setDataLoading(true)
    setData(null)
    setError('')
    const requestClasses = classKey ? classKey.split('|') : []
    getAnswerAnalysis(course, sessionId, { grade, classNums: requestClasses, attempt })
      .then(payload => {
        if (token !== dataSeq.current) return
        setData(payload || null)
        setDataLoading(false)
      })
      .catch(reason => {
        if (token !== dataSeq.current) return
        setData(null)
        setError(reason?.message || '统计加载失败')
        setDataLoading(false)
      })
    return undefined
  }, [course, sessionId, grade, classKey, attempt, filtersSession])

  const classOptions = useMemo(() => {
    // 选定小测后用该场真实范围；还没选小测时先用年级→班级映射顶上。
    const fromSession = buildClassOptions(grades, grade)
    return fromSession.length ? fromSession : buildClassOptionsFromMap(gradeClasses, grade)
  }, [grades, grade, gradeClasses])

  const gradeOptions = useMemo(
    () => buildGradeOptions(sessions, gradeClasses),
    [sessions, gradeClasses],
  )
  const unitOptions = useMemo(() => buildUnitOptions(sessions, grade), [sessions, grade])
  const sessionGroups = useMemo(
    () => buildSessionGroups(sessions, { grade, unitId }),
    [sessions, grade, unitId],
  )
  const sessionCount = sessionGroups.reduce((total, group) => total + group.sessions.length, 0)
  const unitLabel = unitOptions.find(option => option.value === unitId)?.label || ''

  const orderedItems = useMemo(() => sortItems(data?.items, sort), [data, sort])
  const sessionTitle = data?.session_title || sessions.find(item => String(item.id) === String(sessionId))?.title || (sessionId ? `小测 ${sessionId}` : '')
  const canExport = Boolean(data) && !sessionsLoading && !filtersLoading && !dataLoading
  const combinedError = [queryError, validationError, error].filter(Boolean).join('；')

  function handleCourseChange(event) {
    const nextCourse = event.target.value
    setCourse(nextCourse)
    setSessionId('')
    setGrade('')
    setUnitId('')
    setClassNums([])
    setClassOpen(false)
    setData(null)
    setSort('default')
    setError('')
    setQueryError('')
    setValidationError('')
    pendingDeepLink.current = { course: nextCourse, session: '', grade: '', classNums: [] }
  }

  function handleGradeChange(event) {
    setGrade(event.target.value)
    setUnitId('')
    setSessionId('')
    setClassNums([])
    setClassOpen(false)
    setData(null)
    setSort('default')
    setValidationError('')
  }

  function handleUnitChange(event) {
    const nextUnit = event.target.value
    setUnitId(nextUnit)
    setData(null)
    setSort('default')
    setValidationError('')
    // 当前小测若不属于新选的大单元，退回「未选小测」，避免筛选栏与内容不一致。
    if (sessionId) {
      const groups = buildSessionGroups(sessions, { grade, unitId: nextUnit })
      const stillListed = groups.some(group => group.sessions.some(row => String(row.id) === String(sessionId)))
      if (!stillListed) setSessionId('')
    }
  }

  function handleSessionChange(event) {
    // 班级在小测之后选择，切换小测时保留已选班级；越界班级由 filters 回调按本场范围剔除。
    setSessionId(event.target.value)
    setClassOpen(false)
    setData(null)
    setSort('default')
    setValidationError('')
  }

  function toggleClass(value) {
    setClassNums(previous => previous.includes(value)
      ? previous.filter(num => num !== value)
      : [...previous, value])
  }

  function handleAllClasses() {
    setClassNums([])
  }

  function cycleSort(field) {
    setSort(previous => {
      if (!previous.startsWith(field)) return `${field}-asc`
      if (previous.endsWith('asc')) return `${field}-desc`
      return 'default'
    })
  }

  async function handleExport() {
    if (!canExport) return
    setExporting(true)
    try {
      const XLSX = await import('xlsx')
      const courseLabel = COURSE_OPTIONS.find(option => option.value === course)?.label || course
      const attemptLabel = ATTEMPT_OPTIONS.find(option => option.value === attempt)?.label || attempt
      const now = new Date()
      const rows = [['序号', '题干摘要', '知识点', '难易程度', '全对率', '详细数据']]
      orderedItems.forEach((item, index) => {
        const difficulty = DIFFICULTY_LABEL[item.difficulty] || '—'
        const rate = rateValue(item)
        rows.push([
          Number(item.ordinal) || index + 1,
          safeText(item.summary),
          formatKnowledgePoint(item),
          difficulty,
          rate == null ? '—' : rate,
          formatFraction(item),
        ])
      })

      const sheet = XLSX.utils.aoa_to_sheet(rows)
      orderedItems.forEach((item, index) => {
        // 全对率位于第 5 列（索引 4）。无人抽到写字符串「—」，不套百分比格式。
        if ((Number(item?.drawn_count) || 0) <= 0) return
        const address = XLSX.utils.encode_cell({ r: index + 1, c: 4 })
        if (!sheet[address]) return
        // 括号内的「n/d」用双引号包住，Excel 才会把它当固定文本，
        // 否则 0/10 会被解析成分数格式，显示成 0%（0/10）之外的怪值。
        // 数值 0 仍然保留，格式显示为 0% (0/10)。
        sheet[address].z = `0% "(${formatFraction(item)})"`
      })
      const infoSheet = XLSX.utils.aoa_to_sheet([
        ['筛选项', '值'],
        ['课程', courseLabel],
        ['小测', sessionTitle],
        ['年级', data.filters?.grade_label || grade || '—'],
        ['班级', (data.filters?.class_labels || []).join('、') || '全年级'],
        ['答卷口径', attemptLabel],
        ['实际样本数', data.sample_count ?? 0],
        ['导出时间', now.toLocaleString('zh-CN')],
      ])
      const workbook = XLSX.utils.book_new()
      XLSX.utils.book_append_sheet(workbook, sheet, '题目分析')
      XLSX.utils.book_append_sheet(workbook, infoSheet, '筛选信息')
      const safeSession = sessionTitle.replace(/[\\/:*?"<>|]/g, '_')
      XLSX.writeFile(workbook, `${courseLabel}-${safeSession}-${dateStamp(now)}.xlsx`)
    } catch (reason) {
      setError(`导出失败：${reason?.message || reason}`)
    } finally {
      setExporting(false)
    }
  }

  return (
    <div style={{ minHeight: '100vh', background: '#f5f7fa', fontFamily: '"Microsoft JhengHei", Arial, sans-serif' }}>
      <header style={{
        background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
        color: 'white', padding: '20px 0', boxShadow: '0 2px 10px rgba(0,0,0,0.15)',
      }}>
        <div style={{ maxWidth: 1200, margin: '0 auto', padding: '0 24px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <BarChart3 size={28} />
            <h1 style={{ fontSize: 24, fontWeight: 700 }}>答题分析</h1>
          </div>
          <a href="/teacher/dashboard" style={{
            color: 'white', fontSize: 13, fontWeight: 600, textDecoration: 'none',
            display: 'inline-flex', alignItems: 'center', gap: 6,
          }}>
            <ArrowLeft size={14} /> 返回教师首页
          </a>
        </div>
      </header>

      <div style={{ maxWidth: 1200, margin: '30px auto', padding: '0 24px' }}>
        {/* 筛选区：课程 → 年级 → 大单元 → 小测 → 班级 → 答卷口径，固定单行 */}
        <div style={cardStyle}>
          <div
            data-testid="answer-analysis-filters"
            style={{ display: 'flex', flexWrap: 'nowrap', gap: 14, alignItems: 'flex-end' }}
          >
            <label style={{ ...filterFieldStyle, flex: '0 0 104px' }}>
              课程
              <select aria-label="课程" value={course} onChange={handleCourseChange} style={controlStyle}>
                {COURSE_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
            </label>
            <label style={{ ...filterFieldStyle, flex: '0 0 118px' }}>
              年级
              <select aria-label="年级" value={grade} onChange={handleGradeChange}
                style={controlStyle} disabled={sessionsLoading || gradeOptions.length === 0}>
                <option value="">{gradeOptions.length > 1 ? '请选择年级' : '全部年级'}</option>
                {gradeOptions.map(item => <option key={item.value} value={item.value}>{item.label || item.value}</option>)}
              </select>
            </label>
            <label style={filterFieldStyle}>
              大单元
              <select aria-label="大单元" value={unitId} onChange={handleUnitChange}
                style={controlStyle} disabled={!grade || unitOptions.length === 0}>
                <option value="">全部大单元</option>
                {unitOptions.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
            </label>
            <label style={{ ...filterFieldStyle, flex: '1.5 1 0' }}>
              小测
              <select aria-label="小测" value={sessionId} onChange={handleSessionChange}
                style={controlStyle} disabled={sessionsLoading || !grade}>
                <option value="">{grade ? '请选择小测' : '请先选择年级'}</option>
                {sessionGroups.map(group => (
                  <optgroup key={group.label} label={group.label}>
                    {group.sessions.map(item => (
                      <option key={item.id} value={String(item.id)}>{item.title || `小测#${item.id}`}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
            <div ref={classDropdownRef} style={{ ...filterFieldStyle, position: 'relative' }}>
              <span>班级</span>
              <button
                type="button"
                aria-label="班级下拉"
                aria-expanded={classOpen}
                disabled={!grade || classOptions.length === 0}
                onClick={() => setClassOpen(open => !open)}
                style={{ ...controlStyle, textAlign: 'left', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {classNums.length === 0
                    ? '全年级'
                    : classOptions.filter(option => classNums.includes(option.value)).map(option => option.label).join('、') || `${classNums.length} 个班`}
                </span>
                <span aria-hidden="true" style={{ color: '#999', flexShrink: 0 }}>▾</span>
              </button>
              {classOpen && (
                <div role="group" aria-label="班级" style={{
                  position: 'absolute', top: '100%', left: 0, zIndex: 20,
                  minWidth: 150, maxWidth: 240, marginTop: 4, padding: '8px 10px',
                  background: 'white', border: '1px solid #e0e0e0', borderRadius: 8,
                  boxShadow: '0 6px 18px rgba(0,0,0,0.12)',
                  display: 'flex', flexDirection: 'column', gap: 8,
                }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <input type="checkbox" checked={classNums.length === 0} onChange={handleAllClasses} />
                    全年级
                  </label>
                  {classOptions.map(item => (
                    <label key={item.value} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      <input
                        type="checkbox"
                        checked={classNums.includes(item.value)}
                        onChange={() => toggleClass(item.value)}
                      />
                      {item.label}
                    </label>
                  ))}
                </div>
              )}
            </div>
            <label style={{ ...filterFieldStyle, flex: '0 0 146px' }}>
              答卷口径
              <select aria-label="答卷口径" value={attempt} onChange={event => setAttempt(event.target.value)} style={controlStyle}>
                {ATTEMPT_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
            </label>
          </div>
        </div>

        {/* 统计区 */}
        <div style={cardStyle}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: 14 }}>
            <div>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#333', margin: 0 }}>题目分析</h2>
              {data && (
                <div style={{ fontSize: 12, color: '#888', marginTop: 6 }}>
                  {sessionTitle} · 题库范围：{data.question_scope?.label || '—'} · 实际样本 {data.sample_count ?? 0} 份
                </div>
              )}
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
              <span style={{ fontSize: 12, color: '#999' }}>点击「难易程度」「全对率」表头排序，第三次点击恢复默认</span>
              <button type="button" aria-label="导出 Excel" disabled={!canExport || exporting} onClick={handleExport}
                style={{ ...buttonStyle, display: 'inline-flex', alignItems: 'center', gap: 6, opacity: canExport ? 1 : 0.5 }}>
                <Download size={14} /> {exporting ? '导出中...' : '导出 Excel'}
              </button>
            </div>
          </div>

          {combinedError && (
            <div role="alert" style={{ padding: '10px 14px', borderRadius: 8, background: '#fff2f0', color: '#c0392b', fontSize: 13, marginBottom: 12 }}>
              {combinedError}
            </div>
          )}

          {!sessionId ? (
            <div style={{ textAlign: 'center', padding: 40, color: '#888', fontSize: 14 }}>
              {!grade
                ? '请先选择年级'
                : unitLabel
                  ? `请选择小测（当前大单元：${unitLabel}，可选 ${sessionCount} 场）`
                  : `请选择小测（${sessionCount} 场可选）`}
            </div>
          ) : sessionsLoading || filtersLoading ? (
            <div style={{ textAlign: 'center', padding: 40, color: '#888', fontSize: 14 }}>加载中...</div>
          ) : dataLoading ? (
            <div style={{ textAlign: 'center', padding: 40, color: '#888', fontSize: 14 }}>统计加载中...</div>
          ) : !data ? (
            <div style={{ textAlign: 'center', padding: 40, color: '#888', fontSize: 14 }}>
              {grade ? '暂无统计结果，请调整筛选条件后重试' : '请选择年级'}
            </div>
          ) : orderedItems.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 40, color: '#888', fontSize: 14 }}>本场暂无题目</div>
          ) : (
            <>
              {Number(data.missing_snapshot_count) > 0 && (
                <div role="status" style={{ padding: '10px 14px', borderRadius: 8, background: '#fff8e6', color: '#8a6d00', fontSize: 13, marginBottom: 12 }}>
                  有 {data.missing_snapshot_count} 份答卷缺少快照，未计入逐题统计；实际可统计样本 {data.sample_count ?? 0} 份。
                </div>
              )}
              {Number(data.sample_count) === 0 && (
                <div role="status" style={{ padding: '10px 14px', borderRadius: 8, background: '#f0f4ff', color: '#5566aa', fontSize: 13, marginBottom: 12 }}>
                  有题但暂无有效答卷，所有题目的全对率暂不可计算。
                </div>
              )}
              <table aria-label="答题分析表" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                <thead>
                  <tr style={{ background: '#f8f9fa' }}>
                    <th style={{ padding: '10px 14px', textAlign: 'center', color: '#666', borderBottom: '2px solid #e0e0e0', whiteSpace: 'nowrap' }}>序号</th>
                    <th style={{ padding: '10px 14px', textAlign: 'left', color: '#666', borderBottom: '2px solid #e0e0e0', whiteSpace: 'nowrap' }}>题干摘要</th>
                    <th style={{ padding: '10px 14px', textAlign: 'center', color: '#666', borderBottom: '2px solid #e0e0e0', whiteSpace: 'nowrap' }}>知识点</th>
                    <SortableHeader label="难易程度" field="difficulty" sort={sort} onSort={cycleSort} />
                    <SortableHeader label="全对率" field="rate" sort={sort} onSort={cycleSort} />
                    <th style={{ padding: '10px 14px', textAlign: 'center', color: '#666', borderBottom: '2px solid #e0e0e0', whiteSpace: 'nowrap' }}>详细数据</th>
                  </tr>
                </thead>
                <tbody>
                  {orderedItems.map((item, index) => {
                    const tone = rateTone(item)
                    return (
                      <tr data-testid="analysis-row" key={item.key ?? `${item.ordinal}-${index}`}>
                        <td style={{ padding: '10px 14px', borderBottom: '1px solid #f0f0f0', color: '#555', textAlign: 'center' }}>{item.ordinal}</td>
                        <td style={{ padding: '10px 14px', borderBottom: '1px solid #f0f0f0', color: '#333', textAlign: 'left' }}>
                          <div style={{ color: '#999', fontSize: 11, marginBottom: 2 }}>
                            {item.section_label || '未分组'}{item.scenario_label ? ` / ${item.scenario_label}` : ''}
                          </div>
                          <span data-testid="summary-text">{item.summary}</span>
                        </td>
                        <td data-testid="knowledge-cell" style={{ padding: '10px 14px', borderBottom: '1px solid #f0f0f0', color: '#555', textAlign: 'center' }}>
                          {formatKnowledgePoint(item)}
                        </td>
                        <td style={{ padding: '10px 14px', borderBottom: '1px solid #f0f0f0', color: '#555', textAlign: 'center' }}>
                          {DIFFICULTY_LABEL[item.difficulty] || '—'}
                        </td>
                        <td style={{ padding: '10px 14px', borderBottom: '1px solid #f0f0f0', whiteSpace: 'nowrap', textAlign: 'center' }}>
                          <span
                            data-testid="rate-text"
                            data-tone={tone}
                            style={{ ...RATE_TONE_STYLE[tone], padding: '2px 8px', borderRadius: 10, fontWeight: 700, display: 'inline-block' }}
                          >
                            {formatRate(item)}
                          </span>
                        </td>
                        <td data-testid="fraction-cell" style={{ padding: '10px 14px', borderBottom: '1px solid #f0f0f0', color: '#555', whiteSpace: 'nowrap', textAlign: 'center' }}>
                          {formatFraction(item)}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
