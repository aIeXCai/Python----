import { useState, useEffect, useMemo } from 'react'
import { ClipboardList, Plus, Edit2, Trash2, Play, X, ChevronDown, Filter } from 'lucide-react'
import { apiUrl } from '../../../api/config.js'
import { GRADES } from '../../../constants/grades.js'
import { plainQuestionPreview } from '../../../utils/questionText.js'
import {
  CHOICE_POINTS_DEFAULT,
  allocatePoints,
  formatPoints,
} from '../../../utils/points.js'
import { editRates, resolveRates } from '../hexRates.js'
import {
  DIFFICULTIES,
  DIFFICULTY_LABELS,
  ratioTotal,
  splitRatio,
  validateRatio,
} from '../difficultyRatio.js'

const OPERATION_KIND = {
  single_choice: { label: '单选', color: '#8b5cf6' },
  match: { label: '连线', color: '#667eea' },
  choice_match: { label: '匹配', color: '#11998e' },
  order: { label: '排序', color: '#d97706' },
  html_programming: { label: 'HTML', color: '#0f6e56' },
}
const SESSION_CELL_STYLE = { padding: '10px 14px' }
const SESSION_SHORT_CELL_STYLE = { ...SESSION_CELL_STYLE, whiteSpace: 'nowrap' }
const SESSION_TOPIC_STYLE = {
  display: 'inline-block', padding: '2px 8px', borderRadius: 6,
  fontSize: 11, fontWeight: 700, overflowWrap: 'anywhere',
}

export default function Tab2Sessions({
  sessions, sLoading,
  unitGradeFilter,
  openNewSession, openEditSession, deleteSession,
  handleStartSession, handleEndSession,
  // 弹窗状态
  sModal, setSModal, sForm, setSForm, sMsg, setSMsg, handleSaveSession, sSaving,
}) {
  const gradeColor = (g) => ({ '七年级': '#38ef7d', '八年级': '#11999e', '九年级': '#f59e0b' })[g] || '#888'

  // 筛选：空字符串表示“不筛选”。列表接口返回该教师的全部小测，因此在前端过滤即可。
  const [gradeFilter, setGradeFilter] = useState('')
  const [unitFilter, setUnitFilter] = useState('')

  // 年级选项只列出现有小测实际用到的年级，避免下拉里全是空结果
  const gradeOptions = useMemo(() => {
    const used = new Set(sessions.map(s => s.grade).filter(Boolean))
    const ordered = GRADES.filter(g => used.has(g))
    const extra = [...used].filter(g => !GRADES.includes(g)).sort((a, b) => a.localeCompare(b, 'zh'))
    return [...ordered, ...extra]
  }, [sessions])

  // 大单元选项跟随年级联动：选了年级就只列该年级的大单元
  const unitOptions = useMemo(() => {
    const source = gradeFilter ? sessions.filter(s => s.grade === gradeFilter) : sessions
    const names = new Set()
    source.forEach(s => (s.big_unit_names || []).forEach(n => n && names.add(n)))
    return [...names].sort((a, b) => a.localeCompare(b, 'zh'))
  }, [sessions, gradeFilter])

  const filteredSessions = useMemo(() => sessions.filter(s => {
    if (gradeFilter && s.grade !== gradeFilter) return false
    if (unitFilter && !(s.big_unit_names || []).includes(unitFilter)) return false
    return true
  }), [sessions, gradeFilter, unitFilter])

  const hasFilter = Boolean(gradeFilter || unitFilter)
  const clearFilters = () => { setGradeFilter(''); setUnitFilter('') }

  const selectStyle = {
    padding: '7px 10px', borderRadius: 8, border: '1.5px solid #ddd',
    fontSize: 13, background: 'white', color: '#333', cursor: 'pointer',
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>

      {/* 顶部操作栏 */}
      <div style={{
        background: 'white', borderRadius: 14, padding: '16px 20px',
        boxShadow: '0 2px 8px rgba(0,0,0,0.06)',
        display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap'
      }}>
        <ClipboardList size={18} style={{ color: '#667eea' }} />
        <span style={{ fontSize: 15, fontWeight: 700, color: '#333' }}>小测列表</span>
        <span style={{ marginLeft: 4, fontSize: 12, color: '#888' }}>共 {sessions.length} 场小测</span>
        <button onClick={() => openNewSession?.(gradeFilter || undefined)} style={{
          marginLeft: 'auto', padding: '7px 16px', borderRadius: 8, border: 'none', background: '#667eea', color: 'white',
          cursor: 'pointer', fontWeight: 700, fontSize: 13, display: 'flex', alignItems: 'center', gap: 6
        }}>
          <Plus size={14} /> 新建小测
        </button>
      </div>

      {/* 筛选栏 */}
      <div style={{
        background: 'white', borderRadius: 14, padding: '14px 20px',
        boxShadow: '0 2px 8px rgba(0,0,0,0.06)',
        display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap'
      }}>
        <Filter size={15} style={{ color: '#667eea' }} />
        <span style={{ fontSize: 13, fontWeight: 700, color: '#555' }}>筛选</span>

        <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#666' }}>
          年级
          <select
            aria-label="按年级筛选"
            value={gradeFilter}
            onChange={e => { setGradeFilter(e.target.value); setUnitFilter('') }}
            style={selectStyle}
          >
            <option value="">全部年级</option>
            {gradeOptions.map(g => <option key={g} value={g}>{g}</option>)}
          </select>
        </label>

        <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#666' }}>
          大单元
          <select
            aria-label="按大单元筛选"
            title={unitFilter || '全部大单元'}
            value={unitFilter}
            onChange={e => setUnitFilter(e.target.value)}
            disabled={unitOptions.length === 0}
            style={{
              ...selectStyle,
              maxWidth: 320,
              cursor: unitOptions.length ? 'pointer' : 'not-allowed',
              color: unitOptions.length ? '#333' : '#aaa',
            }}
          >
            <option value="">全部大单元</option>
            {unitOptions.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>

        {hasFilter && (
          <>
            <span style={{ fontSize: 12, color: '#667eea', fontWeight: 600 }}>
              筛选出 {filteredSessions.length} / {sessions.length} 场
            </span>
            <button
              onClick={clearFilters}
              style={{
                background: 'none', border: '1px solid #cfd4ff', borderRadius: 6, cursor: 'pointer',
                color: '#667eea', padding: '3px 10px', fontSize: 12, fontWeight: 600,
              }}
            >
              清除筛选
            </button>
          </>
        )}
      </div>

      {/* 列表层提示：开始/结束/删除失败时后端会返回具体原因（如题库不足），
          提示必须显示在这里，否则用户看到的只是“点了没反应”。 */}
      <MsgBanner sMsg={sMsg} onDismiss={() => setSMsg?.({ type: '', text: '' })} />

      {/* 小测表格 */}
      <div style={{ background: 'white', borderRadius: 14, overflow: 'hidden', boxShadow: '0 2px 8px rgba(0,0,0,0.06)' }}>
        {sLoading ? (
          <div style={{ textAlign: 'center', padding: 40, color: '#888' }}>加载中...</div>
        ) : sessions.length === 0 ? (
          <div style={{ textAlign: 'center', padding: 40, color: '#888' }}>
            <ClipboardList size={40} style={{ opacity: 0.3, marginBottom: 12 }} />
            <p>暂无小测</p>
          </div>
        ) : filteredSessions.length === 0 ? (
          <div style={{ textAlign: 'center', padding: 40, color: '#888' }}>
            <Filter size={36} style={{ opacity: 0.3, marginBottom: 12 }} />
            <p style={{ marginBottom: 12 }}>没有符合筛选条件的小测</p>
            <button
              onClick={clearFilters}
              style={{
                background: 'none', border: '1px solid #cfd4ff', borderRadius: 6, cursor: 'pointer',
                color: '#667eea', padding: '4px 12px', fontSize: 12, fontWeight: 600,
              }}
            >
              清除筛选
            </button>
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ background: '#f8f9fa' }}>
                  {['#', '名称', '年级', '可见班级', '大单元', '小节', '时长', '题数', '状态', '操作'].map(h => (
                    <th key={h} style={{ padding: '10px 14px', textAlign: 'left', fontWeight: 700, color: '#666', whiteSpace: 'nowrap' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filteredSessions.map((s, i) => {
                  const status = s.status === 'open'
                    ? { label: '进行中', color: '#38ef7d', bg: '#d4edda' }
                    : s.status === 'closed'
                      ? { label: `已关闭(${s.submission_count})`, color: '#667eea', bg: '#e8eafc' }
                      : { label: '未发布', color: '#888', bg: '#f0f0f0' }
                  return (
                    <tr key={s.id} style={{ borderBottom: '1px solid #f0f0f0' }}
                      onMouseEnter={e => e.currentTarget.style.background = '#f8f9fa'}
                      onMouseLeave={e => e.currentTarget.style.background = 'white'}>
                      <td style={{ padding: '10px 14px', color: '#888' }}>{i + 1}</td>
                      <td style={{ ...SESSION_CELL_STYLE, minWidth: 125, fontWeight: 700, color: '#333', overflowWrap: 'anywhere' }}>{s.title}</td>
                      <td style={SESSION_SHORT_CELL_STYLE}>
                        <span style={{ ...SESSION_TOPIC_STYLE, background: `${gradeColor(s.grade)}22`, color: gradeColor(s.grade) }}>
                          {s.grade}
                        </span>
                      </td>
                      <td style={{ ...SESSION_CELL_STYLE, minWidth: 86, color: '#555', wordBreak: 'keep-all' }}>
                        {s.visible_classes?.length
                          ? s.visible_classes.map(value => `${value}班`).join('、')
                          : '全年级'}
                      </td>
                      <td style={{ ...SESSION_CELL_STYLE, minWidth: 125 }}>
                        <span style={{ ...SESSION_TOPIC_STYLE, background: '#e8d5f5', color: '#7c3aed' }}>
                          {s.big_unit_names?.join('、') || '—'}
                        </span>
                      </td>
                      <td style={{ ...SESSION_CELL_STYLE, minWidth: 150 }}>
                        <span style={{ ...SESSION_TOPIC_STYLE, background: '#d1fae5', color: '#15803d' }}>
                          {s.section_names?.join('、') || '—'}
                        </span>
                      </td>
                      <td style={{ ...SESSION_SHORT_CELL_STYLE, color: '#666' }}>{s.time_limit}分钟</td>
                      <td style={{ ...SESSION_SHORT_CELL_STYLE, color: '#666' }}>
                        <span title={`选择题 ${s.num_questions} 道 · 操作题 ${s.operation_question_count || 0} 道`}>
                          {s.total_question_count ?? s.num_questions}题
                          {(s.operation_question_count || 0) > 0 && (
                            <span style={{ marginLeft: 4, fontSize: 11, color: '#667eea' }}>
                              (操作{s.operation_question_count})
                            </span>
                          )}
                        </span>
                        {Number.isFinite(s.paper_points) && s.paper_points > 0 && (
                          <div
                            style={{ marginTop: 2, fontSize: 11, color: '#8a90a0' }}
                            title={`选择题 ${s.choice_points || 0} 分 + 操作题 ${s.operation_points || 0} 分`}
                          >
                            卷面 {formatPoints(s.paper_points)} 分
                          </div>
                        )}
                      </td>
                      <td style={SESSION_SHORT_CELL_STYLE}>
                        <span style={{ ...SESSION_TOPIC_STYLE, background: status.bg, color: status.color }}>
                          {status.label}
                        </span>
                      </td>
                      <td style={SESSION_SHORT_CELL_STYLE}>
                        {s.status === 'open' ? (
                          <button onClick={() => handleEndSession(s.id)} style={{ background: 'none', border: '1px solid #f59e0b', borderRadius: 6, cursor: 'pointer', color: '#f59e0b', padding: '3px 10px', fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                            结束
                          </button>
                        ) : s.status === 'draft' || s.status === 'closed' ? (
                          <button onClick={() => handleStartSession(s.id)} style={{ background: 'none', border: '1px solid #38ef7d', borderRadius: 6, cursor: 'pointer', color: '#38ef7d', padding: '3px 10px', fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                            <Play size={11} /> {s.status === 'closed' ? '重新开放' : '开始'}
                          </button>
                        ) : null}
                        <button aria-label={`编辑${s.title}`} onClick={() => openEditSession(s)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#17a2b8', padding: '4px', display: 'inline-flex', marginLeft: 6 }}><Edit2 size={14} /></button>
                        <button aria-label={`删除${s.title}`} onClick={() => deleteSession(s)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#dc3545', padding: '4px', display: 'inline-flex', marginLeft: 2 }}><Trash2 size={14} /></button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 新建/编辑小测弹窗 */}
      {sModal.open && (
        <SessionModal
          sModal={sModal} setSModal={setSModal}
          sForm={sForm} setSForm={setSForm}
          sMsg={sMsg} setSMsg={setSMsg} handleSaveSession={handleSaveSession}
          sSaving={sSaving}
          unitGradeFilter={unitGradeFilter}
        />
      )}
    </div>
  )
}

// ── 提示条（列表与弹窗共用） ─────────────────────────────────────────────────
function MsgBanner({ sMsg, onDismiss, style }) {
  if (!sMsg?.text) return null
  const success = sMsg.type === 'success'
  return (
    <div
      role={success ? 'status' : 'alert'}
      data-testid="session-msg"
      style={{
        display: 'flex', alignItems: 'flex-start', gap: 10,
        padding: '10px 14px', borderRadius: 8, fontSize: 13, fontWeight: 600,
        background: success ? '#d4edda' : '#f8d7da',
        color: success ? '#155724' : '#721c24',
        border: `1px solid ${success ? '#c3e6cb' : '#f5c6cb'}`,
        ...style,
      }}
    >
      <span style={{ flex: 1, lineHeight: 1.6, wordBreak: 'break-all' }}>{sMsg.text}</span>
      {onDismiss && (
        <button
          type="button"
          aria-label="关闭提示"
          onClick={onDismiss}
          style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'inherit', padding: 0, display: 'inline-flex', flexShrink: 0, opacity: 0.75 }}
        >
          <X size={15} />
        </button>
      )}
    </div>
  )
}

// ── 小测弹窗 ────────────────────────────────────────────────────────────────
function SessionModal({ sModal, setSModal, sForm, setSForm, sMsg, setSMsg, handleSaveSession, sSaving, unitGradeFilter }) {
  const [modalUnits, setModalUnits] = useState([])  // 自主管理，不依赖父组件
  const [availableClasses, setAvailableClasses] = useState([])
  const [classDropdownOpen, setClassDropdownOpen] = useState(false)
  const [hexOpen, setHexOpen] = useState(false)
  const [hexCatalog, setHexCatalog] = useState([])
  const [opQuestions, setOpQuestions] = useState([])
  const [opLoading, setOpLoading] = useState(false)
  const [opOpen, setOpOpen] = useState(true)

  const selectedOperations = useMemo(
    () => sForm.operation_questions || [],
    [sForm.operation_questions],
  )
  const hasOperations = selectedOperations.length > 0
  const operationScore = useMemo(
    () => opQuestions
      .filter(question => selectedOperations.includes(question.id))
      .reduce((sum, question) => sum + (question.score || 0), 0),
    [opQuestions, selectedOperations],
  )

  // ── 分块卷面分（与后端 quiz_snapshot 同口径）──
  const choiceQuestionCount = Number(sForm.question_count) || 0

  // ── 难度配比 ──
  // 后端严格按配比抽题：某一档填 0 就一道都不抽。所以三档必须显式给值。
  const difficultyRatio = {
    easy: Number(sForm.difficulty_ratio?.easy) || 0,
    medium: Number(sForm.difficulty_ratio?.medium) || 0,
    hard: Number(sForm.difficulty_ratio?.hard) || 0,
  }
  const ratioSum = ratioTotal(difficultyRatio)
  const ratioError = choiceQuestionCount
    ? validateRatio(difficultyRatio, choiceQuestionCount)
    : ''
  // 所选小节里各难度实际有多少题，用来提示「库存不够，抽不满」
  const ratioStock = useMemo(() => {
    const totals = { easy: 0, medium: 0, hard: 0 }
    const chosen = new Set(sForm.units || [])
    modalUnits.forEach(unit => {
      if (unit.is_big || !chosen.has(unit.id)) return
      const counts = unit.difficulty_counts || {}
      DIFFICULTIES.forEach(key => { totals[key] += Number(counts[key]) || 0 })
    })
    return totals
  }, [modalUnits, sForm.units])
  const hasBigUnitSelected = modalUnits.some(u => u.is_big && (sForm.units || []).includes(u.id))
  const ratioShortOfStock = DIFFICULTIES.filter(
    key => difficultyRatio[key] > (ratioStock[key] || 0),
  )

  function handleQuestionCountChange(value) {
    const next = Math.max(0, parseInt(value, 10) || 0)
    setSForm(previous => ({
      ...previous,
      question_count: next,
      // 配比还处于「自动」状态时跟着题数重排；老师手动改过就保留他的设置
      difficulty_ratio: previous.difficulty_auto
        ? splitRatio(next)
        : (previous.difficulty_ratio || {}),
    }))
  }

  function handleDifficultyChange(key, value) {
    const next = Math.max(0, parseInt(value, 10) || 0)
    setSForm(previous => ({
      ...previous,
      difficulty_auto: false,
      difficulty_ratio: {
        easy: 0, medium: 0, hard: 0,
        ...(previous.difficulty_ratio || {}),
        [key]: next,
      },
    }))
  }

  function handleResetRatio() {
    setSForm(previous => ({
      ...previous,
      difficulty_auto: true,
      difficulty_ratio: splitRatio(previous.question_count),
    }))
  }

  const choicePointsSetting = Number(sForm.choice_points) || 0
  const operationPointsSetting = Number(sForm.operation_points) || 0
  const selectedOperationRows = useMemo(
    () => opQuestions.filter(question => selectedOperations.includes(question.id)),
    [opQuestions, selectedOperations],
  )
  const choicePointsValue = choiceQuestionCount
    ? (choicePointsSetting > 0 ? choicePointsSetting : choiceQuestionCount * CHOICE_POINTS_DEFAULT)
    : 0
  const operationPointsValue = hasOperations
    ? (operationPointsSetting > 0 ? operationPointsSetting : operationScore)
    : 0
  const paperPoints = formatPoints(choicePointsValue + operationPointsValue)
  const choicePointEach = choiceQuestionCount
    ? formatPoints(choicePointsValue / choiceQuestionCount)
    : 0
  // 每道操作题的卷面分：设了操作题总分就按题库分值等比缩放，否则用题库原分
  const operationPointsById = useMemo(() => {
    if (!selectedOperationRows.length) return {}
    const weights = selectedOperationRows.map(question => question.score || 0)
    const allocated = operationPointsSetting > 0
      ? allocatePoints(weights, operationPointsSetting)
      : weights.map(weight => formatPoints(weight))
    return Object.fromEntries(
      selectedOperationRows.map((question, index) => [question.id, allocated[index]]),
    )
  }, [selectedOperationRows, operationPointsSetting])

  // 按场景分组：同一场景的小题整包出现在一行，方便一次带进整场考试
  const operationGroups = useMemo(() => {
    const groups = new Map()
    opQuestions.forEach(question => {
      const key = question.scenario ? `s-${question.scenario}` : `u-${question.unit_name || '未分类'}`
      if (!groups.has(key)) {
        groups.set(key, {
          key,
          scenarioId: question.scenario || null,
          name: question.scenario ? (question.scenario_name || '未命名场景') : (question.unit_name || '未分类'),
          isScenario: Boolean(question.scenario),
          questions: [],
        })
      }
      groups.get(key).questions.push(question)
    })
    // 场景排前面，散题垫底
    return [...groups.values()].sort((a, b) => Number(b.isScenario) - Number(a.isScenario))
  }, [opQuestions])

  const toggleOperationGroup = (group) => {
    const ids = group.questions.map(question => question.id)
    const current = sForm.operation_questions || []
    const allSelected = ids.every(id => current.includes(id))
    const next = allSelected
      ? current.filter(id => !ids.includes(id))
      : [...new Set([...current, ...ids])]
    setSForm(prev => ({
      ...prev,
      operation_questions: next,
      hex_enabled: next.length ? false : prev.hex_enabled,
    }))
  }
  const totalCount = (Number(sForm.question_count) || 0) + selectedOperations.length

  const toggleOperation = (id) => {
    const current = sForm.operation_questions || []
    const next = current.includes(id) ? current.filter(value => value !== id) : [...current, id]
    setSForm(prev => ({
      ...prev,
      operation_questions: next,
      // 含操作题的场次强制关海克斯（契约 4.3）
      hex_enabled: next.length ? false : prev.hex_enabled,
    }))
  }

  // 含操作题时必须关掉海克斯（后端也会兜底写成 False）
  const hexEnabled = !hasOperations && sForm.hex_enabled !== false
  const repeatDraw = hexEnabled && sForm.hex_repeat_draw === true
  const rates = resolveRates(sForm)
  const goldRate = rates.gold
  const purpleRate = rates.purple
  const grayRate = rates.gray
  const disabledCards = sForm.hex_disabled_cards || []

  const patchHex = (patch) => setSForm(prev => ({ ...prev, ...patch }))
  const toggleCard = (cardId) => {
    const next = disabledCards.includes(cardId)
      ? disabledCards.filter(id => id !== cardId)
      : [...disabledCards, cardId]
    patchHex({ hex_disabled_cards: next })
  }

  useEffect(() => {
    if (!sModal.open) return
    const token = localStorage.getItem('token') || ''
    fetch(apiUrl('/admin/info/hex/cards/'), { headers: { Authorization: `Token ${token}` } })
      .then(r => r.json())
      .then(data => setHexCatalog(Array.isArray(data?.cards) ? data.cards : []))
      .catch(() => setHexCatalog([]))
  }, [sModal.open])

  // 年级变化时重新加载该年级的操作题（组卷时可勾选）
  useEffect(() => {
    if (!sModal.open) return
    const grade = sForm.grade || unitGradeFilter || '七年级'
    const token = localStorage.getItem('token') || ''
    setOpLoading(true)
    fetch(apiUrl(`/admin/info/operation-questions/?grade=${encodeURIComponent(grade)}`), {
      headers: { 'Authorization': `Token ${token}` },
    })
      .then(r => r.json())
      .then(data => setOpQuestions(Array.isArray(data) ? data : []))
      .catch(() => setOpQuestions([]))
      .finally(() => setOpLoading(false))
  }, [sModal.open, sForm.grade, unitGradeFilter])

  // 年级变化时重新加载该年级的单元
  useEffect(() => {
    if (!sModal.open) return
    const grade = sForm.grade || unitGradeFilter || '七年级'
    // 从 InfoAdmin 的 token/headers 需要通过 props 传入，这里用 localStorage 凑合
    const token = localStorage.getItem('token') || ''
    fetch(apiUrl(`/admin/info/units/?grade=${encodeURIComponent(grade)}`), {
      headers: { 'Authorization': `Token ${token}` }
    })
      .then(r => r.json())
      .then(data => {
        if (Array.isArray(data)) {
          const flat = data.flatMap(b => [
            { ...b, parent: null, is_big: true },
            ...(b.sections || []).map(s => ({ ...s, parent: b, is_big: false }))
          ])
          setModalUnits(flat)
        }
      })
      .catch(() => setModalUnits([]))

    fetch(apiUrl(`/admin/info/classes/?grade=${encodeURIComponent(grade)}`), {
      headers: { 'Authorization': `Token ${token}` }
    })
      .then(r => r.json())
      .then(data => setAvailableClasses(Array.isArray(data?.classes) ? data.classes : []))
      .catch(() => setAvailableClasses([]))
  }, [sModal.open, sForm.grade, unitGradeFilter])

  const selectedUnitNames = sForm.units
    ? modalUnits.filter(u => sForm.units.includes(u.id)).map(u => u.display_name)
    : []

  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.5)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '20px' }} onClick={() => setSModal({ open: false, mode: 'create', data: null })}>
      <div style={{ background: 'white', borderRadius: 16, padding: '28px', maxWidth: 520, width: '100%', maxHeight: 'calc(100vh - 40px)', overflowY: 'auto', boxShadow: '0 20px 60px rgba(0,0,0,0.3)' }} onClick={e => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
          <h2 style={{ fontSize: 17, fontWeight: 700, color: '#333', margin: 0 }}>
            {sModal.mode === 'edit' ? '编辑小测' : '新建小测'}
          </h2>
          <button onClick={() => setSModal({ open: false, mode: 'create', data: null })} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#888' }}><X size={20} /></button>
        </div>

        <MsgBanner sMsg={sMsg} onDismiss={() => setSMsg?.({ type: '', text: '' })} style={{ marginBottom: 16 }} />

        <form onSubmit={handleSaveSession} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div>
            <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }}>小测名称 *</label>
            <input value={sForm.name} onChange={e => setSForm(p => ({ ...p, name: e.target.value }))}
              placeholder="如：第一章 算法基础 小测"
              style={{ width: '100%', padding: '8px 10px', borderRadius: 8, border: '1.5px solid #ddd', fontSize: 13, boxSizing: 'border-box' }} required />
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <div>
              <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }}>年级</label>
              <select value={sForm.grade} onChange={e => {
                setClassDropdownOpen(false)
                setSForm(p => ({ ...p, grade: e.target.value, units: [], visible_classes: [] }))
              }}
                style={{ width: '100%', padding: '8px 10px', borderRadius: 8, border: '1.5px solid #ddd', fontSize: 13 }}>
                {GRADES.map(g => <option key={g} value={g}>{g}</option>)}
              </select>
            </div>
            <div>
              <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }}>时长（分钟）</label>
              <input type="number" value={sForm.duration} onChange={e => setSForm(p => ({ ...p, duration: parseInt(e.target.value) || 10 }))}
                min={5} max={120} style={{ width: '100%', padding: '8px 10px', borderRadius: 8, border: '1.5px solid #ddd', fontSize: 13, boxSizing: 'border-box' }} />
            </div>
          </div>

          <div>
            <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 6 }}>
              可见班级
            </label>
            <div style={{ position: 'relative' }}>
              <button
                type="button"
                aria-label="选择可见班级"
                aria-expanded={classDropdownOpen}
                aria-haspopup="listbox"
                onClick={() => setClassDropdownOpen(open => !open)}
                style={{
                  width: '100%', minHeight: 38, padding: '8px 10px', borderRadius: 8,
                  border: `1.5px solid ${classDropdownOpen ? '#667eea' : '#ddd'}`,
                  background: 'white', cursor: 'pointer', fontSize: 13, color: '#333',
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10,
                  boxSizing: 'border-box', textAlign: 'left'
                }}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {sForm.visible_classes?.length
                    ? sForm.visible_classes.map(value => `${value}班`).join('、')
                    : '全年级（全选）'}
                </span>
                <ChevronDown size={16} style={{ flexShrink: 0, color: '#777', transform: classDropdownOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }} />
              </button>

              {classDropdownOpen && (
                <div
                  role="listbox"
                  aria-label="可见班级列表"
                  aria-multiselectable="true"
                  style={{
                    position: 'absolute', zIndex: 20, left: 0, right: 0, top: 'calc(100% + 4px)',
                    maxHeight: 180, overflowY: 'auto', padding: '8px 10px', border: '1.5px solid #ddd',
                    borderRadius: 8, background: 'white', boxShadow: '0 8px 24px rgba(0,0,0,0.14)',
                    display: 'flex', flexDirection: 'column', gap: 7
                  }}
                >
                  <label style={{ display: 'flex', alignItems: 'center', gap: 7, cursor: 'pointer', fontSize: 13, fontWeight: 700, color: '#667eea' }}>
                    <input
                      type="checkbox"
                      aria-label="全年级"
                      checked={!sForm.visible_classes?.length}
                      onChange={() => setSForm(p => ({ ...p, visible_classes: [] }))}
                      style={{ accentColor: '#667eea' }}
                    />
                    全年级（全选）
                  </label>
                  {availableClasses.map(classNum => {
                    const selected = sForm.visible_classes || []
                    const checked = selected.includes(classNum)
                    return (
                      <label key={classNum} style={{ display: 'flex', alignItems: 'center', gap: 7, cursor: 'pointer', fontSize: 13 }}>
                        <input
                          type="checkbox"
                          aria-label={`${classNum}班`}
                          checked={checked}
                          onChange={() => {
                            setSForm(p => {
                              const current = p.visible_classes || []
                              if (!current.length) return { ...p, visible_classes: [classNum] }
                              if (current.includes(classNum)) {
                                if (current.length === 1) return p
                                return { ...p, visible_classes: current.filter(value => value !== classNum) }
                              }
                              return { ...p, visible_classes: [...current, classNum] }
                            })
                          }}
                          style={{ accentColor: '#667eea' }}
                        />
                        {classNum}班
                      </label>
                    )
                  })}
                  {availableClasses.length === 0 && (
                    <span style={{ color: '#888', fontSize: 12 }}>该年级暂无班级数据，将按全年级开放</span>
                  )}
                </div>
              )}
            </div>
            <div style={{ marginTop: 5, color: '#888', fontSize: 11 }}>
              选择“全年级”会自动包含以后新增的班级；点击具体班级可切换为多班级范围。
            </div>
          </div>

          {/* 关联小节（多选） */}
          <div>
            <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }}>
              关联小节{' '}
              {(Number(sForm.question_count) || 0) > 0
                ? <span style={{ color: '#dc3545' }}>*</span>
                : <span style={{ color: '#999', fontWeight: 400 }}>（抽选择题时必选）</span>}
            </label>
            {modalUnits.length === 0 ? (
              <div style={{ fontSize: 12, color: '#888', padding: '4px 0' }}>加载中...</div>
            ) : (
              <div style={{ maxHeight: 180, overflowY: 'auto', border: '1.5px solid #ddd', borderRadius: 8, padding: '6px 10px', display: 'flex', flexDirection: 'column', gap: 4 }}>
                {modalUnits.map(u => (
                  <label key={u.id} style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 13, padding: '2px 0' }}>
                    <input
                      type="checkbox"
                      checked={sForm.units?.includes(u.id) || false}
                      onChange={e => {
                        const cur = sForm.units || []
                        const updated = e.target.checked
                          ? [...cur, u.id]
                          : cur.filter(id => id !== u.id)
                        setSForm(p => ({ ...p, units: updated }))
                      }}
                      style={{ accentColor: '#667eea' }}
                    />
                    {u.is_big
                      ? <span style={{ color: '#8b5cf6', fontWeight: 600 }}>{u.display_name}</span>
                      : <span style={{ color: '#333' }}>{u.display_name}</span>
                    }
                  </label>
                ))}
              </div>
            )}
            {selectedUnitNames.length > 0 && (
              <div style={{ marginTop: 6, fontSize: 11, color: '#667eea' }}>
                已选：{selectedUnitNames.join('、')}
              </div>
            )}
          </div>

          <div>
            <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }}>抽题数量</label>
            <input type="number" value={sForm.question_count}
              aria-label="抽题数量"
              onChange={e => handleQuestionCountChange(e.target.value)}
              min={0} max={50} style={{ width: '100%', padding: '8px 10px', borderRadius: 8, border: '1.5px solid #ddd', fontSize: 13, boxSizing: 'border-box' }} />
            <div style={{ marginTop: 4, fontSize: 11, color: '#888' }}>
              从所选小节随机抽，0 表示这场只考操作题
            </div>
          </div>

          {choiceQuestionCount > 0 && (
            <div style={{ border: '1.5px solid #e6e8ef', borderRadius: 10, padding: '10px 12px', background: '#fafbff' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
                <span style={{ fontSize: 13, fontWeight: 700, color: '#445' }}>
                  难度配比
                  <span style={{ fontSize: 11, fontWeight: 400, color: '#8a90a0', marginLeft: 8 }}>
                    填 0 的档位一道都不会抽
                  </span>
                </span>
                <span aria-label="难度配比合计" style={{ fontSize: 12, fontWeight: 700, color: ratioError ? '#dc3545' : '#667eea' }}>
                  {ratioSum} / {choiceQuestionCount} 题
                </span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 6 }}>
                <button
                  type="button"
                  onClick={handleResetRatio}
                  style={{
                    border: '1px solid #d6d9e6', background: 'white', color: '#667eea',
                    borderRadius: 6, fontSize: 11, padding: '2px 8px', cursor: 'pointer',
                  }}
                >
                  按 7:2:1 重排
                </button>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
                {DIFFICULTIES.map(key => {
                  const short = difficultyRatio[key] > (ratioStock[key] || 0)
                  return (
                    <div key={key}>
                      <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }}>
                        {DIFFICULTY_LABELS[key]}
                      </label>
                      <input
                        type="number"
                        min={0}
                        max={choiceQuestionCount}
                        aria-label={`${DIFFICULTY_LABELS[key]}题数`}
                        value={difficultyRatio[key]}
                        onChange={e => handleDifficultyChange(key, e.target.value)}
                        style={{
                          width: '100%', padding: '7px 8px', borderRadius: 8, fontSize: 13, boxSizing: 'border-box',
                          border: `1.5px solid ${short ? '#f0b429' : '#ddd'}`,
                          background: 'white', color: '#333',
                        }}
                      />
                      <div style={{ marginTop: 3, fontSize: 11, color: short ? '#b45309' : '#8a90a0' }}>
                        题库 {ratioStock[key]} 题{short ? ' · 不够' : ''}
                      </div>
                    </div>
                  )
                })}
              </div>
              <div style={{ marginTop: 6, fontSize: 11, color: ratioError ? '#dc3545' : '#8a90a0' }}>
                {ratioError || (ratioSum < choiceQuestionCount
                  ? `剩余 ${choiceQuestionCount - ratioSum} 题将从全部难度里随机补足`
                  : '三档合计等于选择题数')}
              </div>
              {ratioShortOfStock.length > 0 && !ratioError && (
                <div style={{ marginTop: 4, fontSize: 11, color: '#b45309' }}>
                  所选小节的中等/困难题库存不足时，后端会自动用其他难度补足，实际抽出可能与配比不一致。
                </div>
              )}
              {hasBigUnitSelected && (
                <div style={{ marginTop: 4, fontSize: 11, color: '#b45309' }}>
                  大单元本身不挂题，请展开勾选下面的小节，否则抽不到题。
                </div>
              )}
            </div>
          )}

          {/* 分块分值：选择题 / 操作题各自设总分，块内按比例分配 */}
          <div style={{ border: '1.5px solid #e6e8ef', borderRadius: 10, padding: '10px 12px', background: '#fafbff' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
              <span style={{ fontSize: 13, fontWeight: 700, color: '#445' }}>
                分值设置
                <span style={{ fontSize: 11, fontWeight: 400, color: '#8a90a0', marginLeft: 8 }}>
                  选择题与操作题分开给分
                </span>
              </span>
              <span style={{ fontSize: 12, fontWeight: 700, color: paperPoints ? '#667eea' : '#9aa0aa' }}>
                卷面 {paperPoints} 分
              </span>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }}>
                  选择题总分
                </label>
                <input
                  type="number" min={0} max={1000} step="0.5"
                  aria-label="选择题总分"
                  value={sForm.choice_points ?? 0}
                  disabled={!choiceQuestionCount}
                  onChange={e => setSForm(p => ({ ...p, choice_points: Math.max(0, Number(e.target.value) || 0) }))}
                  style={{
                    width: '100%', padding: '8px 10px', borderRadius: 8, fontSize: 13, boxSizing: 'border-box',
                    border: '1.5px solid #ddd',
                    background: choiceQuestionCount ? 'white' : '#f4f5f8',
                    color: choiceQuestionCount ? '#333' : '#999',
                  }}
                />
                <div style={{ marginTop: 4, fontSize: 11, color: '#8a90a0' }}>
                  {choiceQuestionCount
                    ? `${choiceQuestionCount} 题，每题 ${choicePointEach} 分`
                    : '本场没有选择题'}
                </div>
              </div>
              <div>
                <label style={{ fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }}>
                  操作题总分
                </label>
                <input
                  type="number" min={0} max={1000} step="0.5"
                  aria-label="操作题总分"
                  value={sForm.operation_points ?? 0}
                  disabled={!hasOperations}
                  onChange={e => setSForm(p => ({ ...p, operation_points: Math.max(0, Number(e.target.value) || 0) }))}
                  style={{
                    width: '100%', padding: '8px 10px', borderRadius: 8, fontSize: 13, boxSizing: 'border-box',
                    border: '1.5px solid #ddd',
                    background: hasOperations ? 'white' : '#f4f5f8',
                    color: hasOperations ? '#333' : '#999',
                  }}
                />
                <div style={{ marginTop: 4, fontSize: 11, color: '#8a90a0' }}>
                  {hasOperations
                    ? `${selectedOperations.length} 道，按题库分值比例分配`
                    : '本场没有操作题'}
                </div>
              </div>
            </div>
            <div style={{ marginTop: 6, fontSize: 11, color: '#8a90a0', lineHeight: 1.6 }}>
              填 0 表示按题库分值直接累加（选择题每题 2 分）。设了总分后，块内按题库分值比例自动分配，
              改总分时小题分数会跟着变；操作题内部再按小项（连线每对、匹配每空、排序每位）给分。
            </div>
          </div>

          {/* 操作题（可多选，与选择题任意组合） */}
          <div style={{ border: '1.5px solid #e6e8ef', borderRadius: 10, padding: '10px 12px', background: '#fafbff' }}>
            <button
              type="button"
              onClick={() => setOpOpen(open => !open)}
              style={{ width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: 'none', border: 'none', padding: 0, cursor: 'pointer', fontSize: 13, fontWeight: 700, color: '#445' }}
            >
              <span>
                操作题
                <span style={{ fontSize: 11, fontWeight: 400, color: '#8a90a0', marginLeft: 8 }}>
                  按场景整包选入，也可单题勾选
                </span>
              </span>
              <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 11, fontWeight: 600, color: hasOperations ? '#667eea' : '#9aa0aa' }}>
                  已选 {selectedOperations.length} 道{hasOperations ? ` · ${formatPoints(operationPointsValue)} 分` : ''}
                </span>
                <ChevronDown size={16} style={{ transform: opOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }} />
              </span>
            </button>

            {opOpen && (
              <div style={{ marginTop: 10 }}>
                {opLoading ? (
                  <div style={{ fontSize: 12, color: '#888' }}>加载中...</div>
                ) : opQuestions.length === 0 ? (
                  <div style={{ fontSize: 12, color: '#888' }}>
                    该年级还没有操作题，可到「操作题库」新建或导入后再来组卷
                  </div>
                ) : (
                  <div style={{ maxHeight: 240, overflowY: 'auto', border: '1.5px solid #ddd', borderRadius: 8, padding: '8px 10px', background: 'white', display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {operationGroups.map(group => {
                      const ids = group.questions.map(question => question.id)
                      const picked = ids.filter(id => selectedOperations.includes(id)).length
                      const allPicked = picked === ids.length
                      const groupScore = group.questions.reduce((sum, question) => sum + (question.score || 0), 0)
                      // 整组选中时显示等比分配后的卷面分，否则显示题库原始分
                      const groupPoints = allPicked
                        ? ids.reduce((sum, id) => sum + (operationPointsById[id] ?? 0), 0)
                        : groupScore
                      return (
                        <div
                          key={group.key}
                          style={group.isScenario
                            ? { border: '1px solid #e3e7f5', borderRadius: 8, padding: '6px 8px', background: '#f7f9ff' }
                            : undefined}
                        >
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                            {group.isScenario && (
                              <span style={{ fontSize: 9, fontWeight: 700, color: '#667eea', background: '#667eea18', borderRadius: 4, padding: '1px 4px' }}>
                                场景
                              </span>
                            )}
                            <span style={{ fontSize: 11, fontWeight: 700, color: '#445' }}>{group.name}</span>
                            <span style={{ fontSize: 10, color: '#8a90a0' }}>{ids.length} 题 · {formatPoints(groupPoints)} 分</span>
                            {picked > 0 && (
                              <span style={{ fontSize: 10, color: '#667eea' }}>已选 {picked}/{ids.length}</span>
                            )}
                            {group.isScenario && (
                              <button
                                type="button"
                                onClick={() => toggleOperationGroup(group)}
                                style={{
                                  marginLeft: 'auto', padding: '2px 8px', borderRadius: 6, cursor: 'pointer',
                                  fontSize: 10, fontWeight: 700,
                                  border: `1px solid ${allPicked ? '#ddd' : '#667eea'}`,
                                  background: allPicked ? 'white' : '#667eea',
                                  color: allPicked ? '#888' : 'white',
                                }}
                              >
                                {allPicked ? '取消整场' : '选入整场'}
                              </button>
                            )}
                          </div>
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                            {group.questions.map(question => {
                              const meta = OPERATION_KIND[question.kind] || { label: '操作', color: '#888' }
                              return (
                                <label key={question.id} style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 12 }}>
                                  <input
                                    type="checkbox"
                                    aria-label={`操作题 ${question.id}`}
                                    checked={selectedOperations.includes(question.id)}
                                    onChange={() => toggleOperation(question.id)}
                                    style={{ accentColor: '#667eea', flexShrink: 0 }}
                                  />
                                  <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: '#333' }} title={plainQuestionPreview(question.text)}>
                                    {plainQuestionPreview(question.text)}
                                  </span>
                                  <span style={{ flexShrink: 0, fontSize: 10, fontWeight: 700, color: meta.color }}>{meta.label}</span>
                                  <span
                                    style={{
                                      flexShrink: 0, fontSize: 11,
                                      color: operationPointsById[question.id] !== undefined ? '#667eea' : '#888',
                                      fontWeight: operationPointsById[question.id] !== undefined ? 700 : 400,
                                    }}
                                    title={operationPointsSetting > 0 ? '按操作题总分等比分配后的卷面分' : '题库分值'}
                                  >
                                    {operationPointsById[question.id] ?? question.score}分
                                  </span>
                                </label>
                              )
                            })}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )}
                {hasOperations && (
                  <div style={{ marginTop: 8, padding: '7px 10px', borderRadius: 8, background: '#fff8e6', color: '#8a5b00', fontSize: 11, lineHeight: 1.6 }}>
                    含操作题的小测会强制关闭海克斯抽卡，且学生作答界面正在开发（M3），现在只能保存为未发布。
                  </div>
                )}
              </div>
            )}
          </div>

          <div style={{ border: '1.5px solid #e6e8ef', borderRadius: 10, padding: '10px 12px', background: '#fafbff' }}>
            <button
              type="button"
              onClick={() => setHexOpen(open => !open)}
              style={{ width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: 'none', border: 'none', padding: 0, cursor: 'pointer', fontSize: 13, fontWeight: 700, color: '#445' }}
            >
              <span>
                海克斯抽卡
                <span style={{ fontSize: 11, fontWeight: 400, color: '#8a90a0', marginLeft: 8 }}>
                  {repeatDraw
                    ? '每次作答（含重做）自动抽 1 张，不询问是否注入'
                    : '首次作答前由学生选择是否注入，抽 1 张全场生效；重做不再出现'}
                </span>
              </span>
              <ChevronDown size={16} style={{ transform: hexOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }} />
            </button>

            {hexOpen && (
              <div style={{ marginTop: 12, display: 'flex', flexDirection: 'column', gap: 12 }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, cursor: hasOperations ? 'not-allowed' : 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={hexEnabled}
                    disabled={hasOperations}
                    onChange={e => patchHex({ hex_enabled: e.target.checked })}
                    style={{ accentColor: '#667eea' }}
                  />
                  启用海克斯
                  {hasOperations && <span style={{ fontSize: 11, color: '#b45309' }}>含操作题，已自动关闭</span>}
                  {!hasOperations && !hexEnabled && <span style={{ fontSize: 11, color: '#999' }}>关闭后学生按普通小测作答</span>}
                </label>

                <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, fontSize: 13, cursor: hexEnabled ? 'pointer' : 'not-allowed', opacity: hexEnabled ? 1 : 0.5 }}>
                  <input
                    type="checkbox"
                    checked={repeatDraw}
                    disabled={!hexEnabled}
                    onChange={e => patchHex({ hex_repeat_draw: e.target.checked })}
                    style={{ accentColor: '#667eea', marginTop: 2 }}
                  />
                  <span>
                    允许重复抽取海克斯
                    <span style={{ display: 'block', fontSize: 11, color: '#8a90a0', marginTop: 2 }}>
                      {repeatDraw
                        ? '每次重做都会重新抽 1 张，学生端不再询问「是否注入」'
                        : '不勾选：只有首次作答抽卡，首答前问一次是否注入，重做不再出现'}
                    </span>
                  </span>
                </label>

                <p style={{ fontSize: 12, color: '#666', margin: 0 }}>
                  彩色固定占 1%，灰/紫/金合计 99%。改一档，另一档会自动让位——想把紫色调成 99%，直接打 99 即可，金色会变成 0。
                </p>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 10, opacity: hexEnabled ? 1 : 0.5 }}>
                  <div>
                    <label style={{ fontSize: 11, color: '#888', display: 'block', marginBottom: 3 }}>金色 %</label>
                    <input
                      type="number" min={0} max={99} inputMode="numeric" aria-label="金色概率"
                      value={sForm.hex_gold_rate ?? String(goldRate)} disabled={!hexEnabled}
                      onChange={e => patchHex(editRates(sForm, 'gold', e.target.value))}
                      style={{ width: '100%', padding: '6px 8px', borderRadius: 7, border: '1.5px solid #ddd', fontSize: 13, boxSizing: 'border-box' }}
                    />
                  </div>
                  <div>
                    <label style={{ fontSize: 11, color: '#888', display: 'block', marginBottom: 3 }}>紫色 %</label>
                    <input
                      type="number" min={0} max={99} inputMode="numeric" aria-label="紫色概率"
                      value={sForm.hex_purple_rate ?? String(purpleRate)} disabled={!hexEnabled}
                      onChange={e => patchHex(editRates(sForm, 'purple', e.target.value))}
                      style={{ width: '100%', padding: '6px 8px', borderRadius: 7, border: '1.5px solid #ddd', fontSize: 13, boxSizing: 'border-box' }}
                    />
                  </div>
                  <div>
                    <label style={{ fontSize: 11, color: '#888', display: 'block', marginBottom: 3 }}>灰色 %（自动）</label>
                    <input
                      type="text" value={grayRate} readOnly disabled aria-label="灰色概率"
                      style={{ width: '100%', padding: '6px 8px', borderRadius: 7, border: '1.5px solid #eee', background: '#f4f5f8', fontSize: 13, boxSizing: 'border-box', color: '#777' }}
                    />
                  </div>
                </div>

                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, fontSize: 11, color: '#555' }}>
                  <span style={{ fontWeight: 700 }}>本场概率</span>
                  <span style={{ padding: '2px 7px', borderRadius: 5, background: '#f3e8ff', color: '#8d39a7', border: '1px solid #e5d0f7' }}>彩色 1%</span>
                  <span style={{ padding: '2px 7px', borderRadius: 5, background: '#eef0ff', color: '#5b52c9', border: '1px solid #d9dcfa' }}>紫色 {purpleRate}%</span>
                  <span style={{ padding: '2px 7px', borderRadius: 5, background: '#fdf3e0', color: '#b07812', border: '1px solid #f0dfbd' }}>金色 {goldRate}%</span>
                  <span style={{ padding: '2px 7px', borderRadius: 5, background: '#f1f2f5', color: '#5c6068', border: '1px solid #e2e4ea' }}>灰色 {grayRate}%</span>
                  {purpleRate === 0 && goldRate === 0 && (
                    <span style={{ color: '#c0392b', fontWeight: 600 }}>紫/金都是 0，学生只会抽到灰色干扰卡</span>
                  )}
                  {purpleRate === 99 && <span style={{ color: '#5b52c9', fontWeight: 600 }}>除 1% 彩色外必抽紫卡</span>}
                </div>
                <p style={{ fontSize: 11, color: '#8a90a0', margin: 0, lineHeight: 1.6 }}>
                  概率与禁用名单保存后立即对<strong>下一次抽卡</strong>生效，不需要结束小测再重开；只有「已经抽到卡」的作答会保留手里那张，不会被换成新概率。
                </p>

                {hexCatalog.length > 0 && (
                  <div>
                    <div style={{ fontSize: 11, color: '#888', marginBottom: 6 }}>
                      禁用指定卡（勾选后本场不会抽到，已禁 {disabledCards.length} 张）
                    </div>
                    <div style={{ maxHeight: 190, overflowY: 'auto', border: '1.5px solid #eee', borderRadius: 8, padding: '8px 10px', background: 'white', display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {['prismatic', 'purple', 'gold', 'gray'].map(rarity => {
                        const group = hexCatalog.filter(c => c.rarity === rarity)
                        if (!group.length) return null
                        const label = group[0].rarity_label
                        const color = { prismatic: '#8d39a7', gold: '#b07812', purple: '#5b52c9', gray: '#6b6f78' }[rarity]
                        // 金色按「很有用 / 有点用 / 完全鸡肋 / 旧卡」再分组，老师一眼看清哪些在池里
                        const sections = rarity === 'gold'
                          ? [
                            { key: 'useful', title: '很有用', cards: group.filter(c => c.tier === 'useful') },
                            { key: 'soso', title: '有点用', cards: group.filter(c => c.tier === 'soso') },
                            { key: 'meh', title: '完全鸡肋', cards: group.filter(c => c.tier === 'meh') },
                            { key: 'legacy', title: '旧卡（已下线）', cards: group.filter(c => !c.tier) },
                          ].filter(section => section.cards.length)
                          : [{ key: rarity, title: label, cards: group }]
                        return (
                          <div key={rarity} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                            <div style={{ fontSize: 11, fontWeight: 700, color }}>{label} {group.length} 张</div>
                            {sections.map(section => (
                              <div key={section.key} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                {rarity === 'gold' && (
                                  <div style={{ fontSize: 10, color: '#9aa0aa', marginLeft: 2 }}>
                                    {section.title} {section.cards.length} 张
                                  </div>
                                )}
                                {section.cards.map(card => (
                                  <label key={card.id} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer', color: card.implemented ? '#333' : '#9aa0aa' }}>
                                    <input
                                      type="checkbox"
                                      checked={disabledCards.includes(card.id)}
                                      onChange={() => toggleCard(card.id)}
                                      style={{ accentColor: '#667eea' }}
                                    />
                                    {card.name}
                                    {card.params?.redo_only && (
                                      <span style={{ fontSize: 10, padding: '1px 5px', borderRadius: 4, background: '#eef0ff', color: '#5b52c9', border: '1px solid #d9dcfa' }}>
                                        重做专属
                                      </span>
                                    )}
                                    {!card.implemented && <span style={{ fontSize: 10, color: '#9aa0aa' }}>（未上线，不会抽到）</span>}
                                  </label>
                                ))}
                              </div>
                            ))}
                          </div>
                        )
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 4 }}>
            <button type="button" onClick={() => setSModal({ open: false, mode: 'create', data: null })} style={{ padding: '9px 18px', borderRadius: 8, border: '1.5px solid #ddd', background: 'white', cursor: 'pointer', fontSize: 13, fontWeight: 600 }}>取消</button>
            <button type="submit" disabled={sSaving || totalCount < 1} style={{ padding: '9px 20px', borderRadius: 8, border: 'none', background: (sSaving || totalCount < 1) ? '#aaa' : '#667eea', color: 'white', cursor: (sSaving || totalCount < 1) ? 'not-allowed' : 'pointer', fontWeight: 700, fontSize: 13 }}>
              {sSaving ? '保存中...' : `保存（${totalCount} 题 · ${paperPoints} 分）`}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
