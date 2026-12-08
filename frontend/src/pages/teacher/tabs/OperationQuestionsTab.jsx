import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeftRight, Check, ChevronDown, ChevronUp, CircleDot, Code2, Edit2, FileText,
  Layers, ListOrdered, Loader, Plus, Trash2, Upload, X,
} from 'lucide-react'
import { GRADES } from '../../../constants/grades.js'
import { plainQuestionPreview } from '../../../utils/questionText.js'
import RichQuestionText from '../../../components/RichQuestionText.jsx'
import QuestionImageButton from '../../../components/QuestionImageButton.jsx'
import {
  listOperationQuestions, createOperationQuestion, updateOperationQuestion,
  deleteOperationQuestion, importOperationQuestions, uploadQuestionImageMarkdown,
  listOperationScenarios, createOperationScenario, updateOperationScenario,
  deleteOperationScenario, inspectHtmlTemplate,
  createHtmlProgrammingQuestion, updateHtmlProgrammingQuestion,
} from '../../../api/info.js'

const KIND_META = {
  single_choice: { label: '单选题', short: '单选', color: '#8b5cf6', score: 2, Icon: CircleDot },
  match: { label: '连线题', short: '连线', color: '#667eea', score: 4, Icon: ArrowLeftRight },
  choice_match: { label: '匹配题', short: '匹配', color: '#11998e', score: 3, Icon: Check },
  order: { label: '排序题', short: '排序', color: '#d97706', score: 2, Icon: ListOrdered },
  // HTML 题独立于场景包：它有模板文件和逐空规则，只能从单题入口维护
  html_programming: { label: 'HTML 编程题', short: 'HTML', color: '#0f6e56', score: 6, Icon: Code2 },
}
// 场景里通常就是这个顺序：先热身单选，再动手操作
const KIND_ORDER = ['single_choice', 'match', 'choice_match', 'order']
// 题库列表的题型筛选，含只能单题维护的 HTML 编程题
const KIND_FILTERS = [...KIND_ORDER, 'html_programming']
const HTML_CHECK_LABEL = {
  text: '元素文字',
  attribute: '属性值',
  relative_path: '相对路径',
  css: '样式值',
}
const DIFFICULTY_LABEL = { easy: '容易', medium: '中等', hard: '困难' }
const DIFFICULTY_COLOR = { easy: '#38a169', medium: '#d97706', hard: '#e53e3e' }

/** 完全没填过的小题卡：保存时直接丢掉，不用老师手动删空卡。 */
function isBlankQuestion(form) {
  return !form.text.trim()
    && form.options.every(value => !value.trim())
    && form.left.every(value => !value.trim())
    && form.right.every(value => !value.trim())
    && form.steps.every(value => !value.trim())
    && form.groups.every(group => !group.stem.trim() && group.options.every(value => !value.trim()))
}

const labelStyle = { fontSize: 12, fontWeight: 600, color: '#666', display: 'block', marginBottom: 4 }
const inputStyle = {
  width: '100%', padding: '7px 10px', borderRadius: 8, border: '1.5px solid #ddd',
  fontSize: 13, boxSizing: 'border-box', fontFamily: 'inherit',
}
const smallBtn = {
  border: '1.5px solid #ddd', background: 'white', borderRadius: 6,
  cursor: 'pointer', padding: '2px 7px', fontSize: 12, color: '#666',
}

let questionSeed = 0
function nextKey() {
  questionSeed += 1
  return `q-${Date.now().toString(36)}-${questionSeed}`
}

function emptyQuestion(kind = 'single_choice') {
  return {
    key: nextKey(),
    id: null,
    kind,
    difficulty: 'medium',
    score: KIND_META[kind].score,
    text: '',
    explanation: '',
    category: '',
    left: ['', ''],
    right: ['', ''],
    answer: [0, 1],
    groups: [{ stem: '', options: ['', ''], correct: 0 }],
    steps: ['', '', ''],
    options: ['', '', '', ''],
    correct: 0,
  }
}

function questionFromApi(item) {
  const payload = item.payload_json || {}
  const answer = item.answer_json || {}
  const base = emptyQuestion(item.kind)
  const form = {
    ...base,
    key: item.id ? `q-${item.id}` : base.key,
    id: item.id,
    kind: item.kind,
    difficulty: item.difficulty || 'medium',
    score: item.score ?? base.score,
    text: item.text || '',
    explanation: item.explanation || '',
    category: item.category || '',
  }
  if (item.kind === 'match') {
    form.left = [...(payload.left || [])]
    form.right = [...(payload.right || [])]
    form.answer = [...(answer.right_for_left || [])]
  } else if (item.kind === 'choice_match') {
    form.groups = (payload.groups || []).map((group, index) => ({
      stem: group.stem || '',
      options: [...(group.options || [])],
      correct: (answer.correct || [])[index] ?? 0,
    }))
  } else if (item.kind === 'order') {
    const steps = [...(payload.steps || [])]
    const order = answer.order || []
    // 编辑器按「正确顺序」展示，学生端由快照打乱
    form.steps = order.length === steps.length ? order.map(index => steps[index]) : steps
  } else if (item.kind === 'single_choice') {
    form.options = [...(payload.options || ['', '', '', ''])]
    form.correct = Number(answer.correct ?? 0)
  }
  return form
}

function buildQuestionPayload(form) {
  if (form.kind === 'single_choice') {
    return {
      payload: { options: form.options.map(value => value.trim()) },
      answer: { correct: Number(form.correct) },
    }
  }
  if (form.kind === 'match') {
    return {
      payload: { left: form.left.map(value => value.trim()), right: form.right.map(value => value.trim()) },
      answer: { right_for_left: form.answer.map(Number) },
    }
  }
  if (form.kind === 'choice_match') {
    return {
      payload: {
        groups: form.groups.map(group => ({
          stem: group.stem.trim(),
          options: group.options.map(value => value.trim()),
        })),
      },
      answer: { correct: form.groups.map(group => Number(group.correct)) },
    }
  }
  return {
    payload: { steps: form.steps.map(value => value.trim()) },
    answer: { order: form.steps.map((_, index) => index) },
  }
}

function validateQuestion(form) {
  if (!form.text.trim()) return '题干不能为空'
  if (form.kind === 'single_choice') {
    const options = form.options.map(value => value.trim())
    if (options.length < 2) return '单选题至少需要两个选项'
    if (options.some(value => !value)) return '选项不能留空'
    if (new Set(options).size !== options.length) return '选项不能重复'
    if (form.correct < 0 || form.correct >= options.length) return '还没标记正确答案'
  }
  if (form.kind === 'match') {
    if (form.left.length < 2) return '连线题至少需要两组'
    if (form.left.some(value => !value.trim()) || form.right.some(value => !value.trim())) return '左项和右项都不能留空'
    if (form.answer.length !== form.left.length) return '连线答案数量不对'
    if (new Set(form.answer.map(Number)).size !== form.answer.length) return '同一个右项只能被连一次'
  }
  if (form.kind === 'choice_match') {
    for (const [index, group] of form.groups.entries()) {
      if (!group.stem.trim()) return `第 ${index + 1} 个空还没写题干`
      const options = group.options.map(value => value.trim())
      if (options.length < 2) return `第 ${index + 1} 个空至少需要两个选项`
      if (options.some(value => !value)) return `第 ${index + 1} 个空有选项没填`
      if (new Set(options).size !== options.length) return `第 ${index + 1} 个空的选项有重复`
    }
  }
  if (form.kind === 'order') {
    if (form.steps.length < 2) return '排序题至少需要两个步骤'
    if (form.steps.some(value => !value.trim())) return '步骤不能留空'
    if (new Set(form.steps.map(value => value.trim())).size !== form.steps.length) return '步骤不能重复'
  }
  return ''
}

function subitemCount(form) {
  if (form.kind === 'single_choice') return 1
  if (form.kind === 'match') return form.left.length
  if (form.kind === 'choice_match') return form.groups.length
  return form.steps.length
}

// ─── HTML 编程题表单 ─────────────────────────────────────────────────────────

function emptyHtmlForm(unit = '') {
  return {
    key: nextKey(),
    id: null,
    kind: 'html_programming',
    unit,
    difficulty: 'medium',
    score: KIND_META.html_programming.score,
    text: '',
    explanation: '',
    category: '',
    // 新选的模板文件；为 null 表示沿用服务端当前版本
    templateFile: null,
    templateName: '',
    assetZipFile: null,
    removeZip: false,
    hasZip: false,
    zipName: '',
    desktopFolder: '',
    openHint: '',
    // 素材清单按行填，保存时拆成数组
    assets: '',
    blanks: [],
    revisionVersion: null,
  }
}

function htmlFormFromApi(item) {
  const detail = item.html_detail || {}
  return {
    ...emptyHtmlForm(item.unit_code || ''),
    id: item.id,
    score: item.score || KIND_META.html_programming.score,
    text: item.text || '',
    explanation: item.explanation || '',
    category: item.category || '',
    difficulty: item.difficulty || 'medium',
    templateName: detail.template_name || '',
    hasZip: Boolean(detail.has_zip),
    zipName: detail.asset_zip_name || '',
    desktopFolder: detail.desktop_folder || '',
    openHint: detail.open_hint || '',
    assets: (detail.assets || []).join('\n'),
    blanks: (detail.rules || []).map(rule => ({
      marker: rule.marker || '',
      label: rule.label || '',
      kind: rule.kind || 'text',
      attribute: rule.attribute || '',
      expected: rule.expected || '',
      tag: rule.tag || '',
      preview: '',
    })),
    revisionVersion: detail.version || null,
  }
}

function validateHtmlForm(form) {
  if (!form.unit) return '请选择小节'
  if (!form.text.trim()) return '题干不能为空'
  if (!form.blanks.length) return '请先上传模板并识别空位'
  if (!form.id && !form.templateFile) return '请上传 HTML 模板文件'
  const seen = new Set()
  for (const [index, blank] of form.blanks.entries()) {
    if (!blank.marker) return `第 ${index + 1} 空缺少编号`
    if (seen.has(blank.marker)) return `编号 ${blank.marker} 重复了`
    seen.add(blank.marker)
    if (blank.kind !== 'text' && !String(blank.attribute || '').trim()) {
      return `第 ${index + 1} 空（${blank.marker}）还没填属性名`
    }
    if (!String(blank.expected || '').trim()) {
      return `第 ${index + 1} 空（${blank.marker}）还没填参考答案`
    }
  }
  return ''
}

function htmlFormMetadata(form, grade) {
  return {
    unit: form.unit,
    grade,
    text: form.text,
    score: Number(form.score) || KIND_META.html_programming.score,
    difficulty: form.difficulty,
    category: form.category,
    explanation: form.explanation,
    desktop_folder: form.desktopFolder,
    open_hint: form.openHint,
    assets: String(form.assets || '')
      .split('\n')
      .map(row => row.trim())
      .filter(Boolean),
    remove_asset_zip: form.removeZip ? '1' : '',
    answers: form.blanks.map(blank => ({
      marker: blank.marker,
      label: blank.label,
      kind: blank.kind,
      attribute: blank.attribute,
      expected: blank.expected,
    })),
  }
}


function scenarioToForm(item) {
  return {
    id: item.id,
    unit: item.unit_code,
    name: item.name,
    intro: item.intro || '',
    order: item.order ?? 0,
    questions: (item.questions || []).map(questionFromApi),
  }
}

function newScenarioForm(unit) {
  // 正式考试一个场景通常就是「1 单选 + 1 连线 + 1 匹配 + 1 排序」，
  // 新建时先摆好四张卡，用不上直接删，比一道道点新建快得多。
  return {
    id: null,
    unit: unit || '',
    name: '',
    intro: '',
    order: 0,
    questions: KIND_ORDER.map(kind => emptyQuestion(kind)),
  }
}

function firstError(data, fallback) {
  if (data && typeof data === 'object') {
    const value = Object.values(data).flat().find(Boolean)
    if (value) return String(Array.isArray(value) ? value[0] : value)
  }
  return fallback
}

export default function OperationQuestionsTab({ API, headers, initialGrade = '七年级' }) {
  const [grade, setGrade] = useState(initialGrade)
  const [unitName, setUnitName] = useState('')
  const [keyword, setKeyword] = useState('')
  const [scenarios, setScenarios] = useState([])
  const [questions, setQuestions] = useState([])
  const [units, setUnits] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const [editor, setEditor] = useState({ open: false, form: null })
  const [editorError, setEditorError] = useState('')
  const [saving, setSaving] = useState(false)

  const [single, setSingle] = useState({ open: false, form: null })
  // HTML 编程题走独立弹窗：它有模板文件和逐空规则，塞不进场景里的小题卡
  const [htmlModal, setHtmlModal] = useState({ open: false, form: null })
  const [kindFilter, setKindFilter] = useState('')
  const [importOpen, setImportOpen] = useState(false)

  // 只保留「有场景或有操作题」的大单元下的小节，避免把全年级空小节塞进下拉
  const sections = useMemo(() => {
    const used = units.filter(
      unit => (unit.operation_question_count || 0) + (unit.operation_scenario_count || 0) > 0,
    )
    const pool = used.length ? used : units
    const seen = new Set()
    const flat = []
    pool.forEach(unit => {
      (unit.sections || []).forEach(section => {
        if (seen.has(section.name)) return
        seen.add(section.name)
        flat.push({ ...section, bigUnitName: unit.display_name || unit.name })
      })
    })
    return flat
  }, [units])

  const multiContainer = useMemo(
    () => new Set(sections.map(section => section.bigUnitName)).size > 1,
    [sections],
  )
  const sectionLabel = useCallback(
    (section) => (multiContainer
      ? `${section.bigUnitName} / ${section.display_name || section.name}`
      : (section.display_name || section.name)),
    [multiContainer],
  )

  const loadUnits = useCallback(async () => {
    try {
      const res = await fetch(`${API}/admin/info/units/?grade=${encodeURIComponent(grade)}`, { headers })
      const data = await res.json()
      setUnits(Array.isArray(data) ? data : [])
    } catch {
      setUnits([])
    }
  }, [API, headers, grade])

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [scenarioRows, questionRows] = await Promise.all([
        listOperationScenarios({ grade, unit: unitName, q: keyword }),
        listOperationQuestions({ grade, unit: unitName, q: keyword }),
      ])
      setScenarios(Array.isArray(scenarioRows) ? scenarioRows : [])
      setQuestions(Array.isArray(questionRows) ? questionRows : [])
    } catch (err) {
      setError(err?.message || '加载失败')
    } finally {
      setLoading(false)
    }
  }, [grade, unitName, keyword])

  useEffect(() => { loadUnits() }, [loadUnits])
  useEffect(() => { loadData() }, [loadData])

  // 题型筛选只作用于题目列表：场景包是混合题型的，按题型筛时整块隐藏
  const visibleQuestions = useMemo(
    () => (kindFilter ? questions.filter(item => item.kind === kindFilter) : questions),
    [questions, kindFilter],
  )
  // 散题 = 还没归入任何场景的历史题目
  const looseItems = useMemo(
    () => visibleQuestions.filter(item => !item.scenario), [visibleQuestions],
  )
  const totalQuestions = useMemo(
    () => scenarios.reduce((sum, item) => sum + (item.question_count || 0), 0) + looseItems.length,
    [scenarios, looseItems],
  )

  const openNewScenario = () => {
    setEditor({ open: true, form: newScenarioForm(unitName || sections[0]?.name || '') })
    setEditorError('')
  }

  const openEditScenario = (item) => {
    setEditor({ open: true, form: scenarioToForm(item) })
    setEditorError('')
  }

  const patchScenario = (changes) => {
    setEditor(prev => ({ ...prev, form: { ...prev.form, ...changes } }))
  }

  const saveScenario = async () => {
    const form = editor.form
    if (!form) return
    if (!form.unit) { setEditorError('请选择小节'); return }
    if (!form.name.trim()) { setEditorError('场景名称不能为空'); return }
    // 新建时预置的 4 张卡只填了 2 张也允许保存：空卡直接丢弃
    const filled = form.questions.filter(question => !isBlankQuestion(question))
    if (!filled.length) { setEditorError('至少要填一道小题'); return }
    for (const [index, question] of filled.entries()) {
      const message = validateQuestion(question)
      if (message) { setEditorError(`第 ${index + 1} 题：${message}`); return }
    }
    const body = {
      unit: form.unit,
      grade,
      name: form.name.trim(),
      intro: form.intro,
      order: Number(form.order) || 0,
      questions: filled.map(question => ({
        ...(question.id ? { id: question.id } : {}),
        kind: question.kind,
        text: question.text,
        ...buildQuestionPayload(question),
        score: Number(question.score) || KIND_META[question.kind].score,
        difficulty: question.difficulty,
        category: question.category,
        explanation: question.explanation,
      })),
    }
    setSaving(true)
    setEditorError('')
    try {
      if (form.id) await updateOperationScenario(form.id, body)
      else await createOperationScenario(body)
      setEditor({ open: false, form: null })
      await loadData()
    } catch (err) {
      setEditorError(firstError(err?.data, err?.message || '保存失败'))
    } finally {
      setSaving(false)
    }
  }

  const removeScenario = async (item) => {
    if (!window.confirm(`确定删除场景「${item.name}」？`)) return
    const withQuestions = window.confirm(
      `是否连同场景内的 ${item.question_count} 道小题一起删除？\n\n确定 = 一起删除\n取消 = 只删场景，小题保留为散题`,
    )
    try {
      await deleteOperationScenario(item.id, withQuestions)
      await loadData()
    } catch (err) {
      setError(err?.message || '删除失败')
    }
  }

  const openNewSingle = () => {
    const form = emptyQuestion('match')
    setSingle({ open: true, form: { ...form, unit: unitName || sections[0]?.name || '' } })
  }

  const openEditSingle = (item) => {
    if (item.kind === 'html_programming') {
      openEditHtml(item)
      return
    }
    setSingle({ open: true, form: { ...questionFromApi(item), unit: item.unit_code || '' } })
  }

  const openNewHtml = () => {
    setHtmlModal({
      open: true,
      form: emptyHtmlForm(unitName || sections[0]?.name || ''),
    })
    setEditorError('')
  }

  const openEditHtml = (item) => {
    setHtmlModal({ open: true, form: htmlFormFromApi(item) })
    setEditorError('')
  }

  const saveHtml = async () => {
    const form = htmlModal.form
    if (!form) return
    const message = validateHtmlForm(form)
    if (message) { setEditorError(message); return }
    setSaving(true)
    setEditorError('')
    try {
      const payload = {
        metadata: htmlFormMetadata(form, grade),
        template: form.templateFile || undefined,
        assetZip: form.removeZip ? undefined : (form.assetZipFile || undefined),
      }
      if (form.id) await updateHtmlProgrammingQuestion(form.id, payload)
      else await createHtmlProgrammingQuestion(payload)
      setHtmlModal({ open: false, form: null })
      await loadData()
    } catch (err) {
      setEditorError(firstError(err?.data, err?.message || '保存失败'))
    } finally {
      setSaving(false)
    }
  }

  const saveSingle = async () => {
    const form = single.form
    if (!form.unit) { setEditorError('请选择小节'); return }
    const message = validateQuestion(form)
    if (message) { setEditorError(message); return }
    const body = {
      unit: form.unit,
      grade,
      kind: form.kind,
      text: form.text,
      ...buildQuestionPayload(form),
      score: Number(form.score) || KIND_META[form.kind].score,
      difficulty: form.difficulty,
      category: form.category,
      explanation: form.explanation,
    }
    setSaving(true)
    setEditorError('')
    try {
      if (form.id) await updateOperationQuestion(form.id, body)
      else await createOperationQuestion(body)
      setSingle({ open: false, form: null })
      await loadData()
    } catch (err) {
      setEditorError(firstError(err?.data, err?.message || '保存失败'))
    } finally {
      setSaving(false)
    }
  }

  const removeSingle = async (item) => {
    if (!window.confirm(`确定删除这道${KIND_META[item.kind]?.label || '操作题'}？`)) return
    try {
      await deleteOperationQuestion(item.id)
      await loadData()
    } catch (err) {
      setError(err?.message || '删除失败')
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div style={{ background: 'white', borderRadius: 14, boxShadow: '0 2px 8px rgba(0,0,0,0.06)' }}>
        <div style={{ padding: '12px 20px', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <Layers size={18} style={{ color: '#667eea', flexShrink: 0 }} />
          <span style={{ fontSize: 15, fontWeight: 700, color: '#333' }}>操作题库</span>
          <span style={{ fontSize: 12, color: '#888', marginRight: 8 }}>
            共 {scenarios.length} 个场景 · {totalQuestions} 道题
          </span>

          <select value={grade} onChange={event => { setGrade(event.target.value); setUnitName('') }} style={filterStyle}>
            {GRADES.map(item => <option key={item} value={item}>{item}</option>)}
          </select>
          <select value={unitName} onChange={event => setUnitName(event.target.value)} style={filterStyle}>
            <option value="">全部小节</option>
            {sections.map(section => (
              <option key={section.id} value={section.name}>{sectionLabel(section)}</option>
            ))}
          </select>
          <input
            value={keyword}
            onChange={event => setKeyword(event.target.value)}
            placeholder="搜索场景名或题干"
            style={{ ...filterStyle, width: 150 }}
          />
          <select
            value={kindFilter}
            onChange={event => setKindFilter(event.target.value)}
            style={filterStyle}
          >
            <option value="">全部题型</option>
            {KIND_FILTERS.map(kind => (
              <option key={kind} value={kind}>{KIND_META[kind].label}</option>
            ))}
          </select>

          <div style={{ marginLeft: 'auto', display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
            <button onClick={() => setImportOpen(true)} style={{ ...primaryBtn, background: 'white', color: '#667eea', border: '1.5px solid #667eea', whiteSpace: 'nowrap' }}>
              <FileText size={12} /> 导入操作题
            </button>
            <button onClick={openNewHtml} style={{ ...primaryBtn, background: 'white', color: '#0f6e56', border: '1.5px solid #0f6e56', whiteSpace: 'nowrap' }}>
              <Code2 size={12} /> 导入 HTML 编程题
            </button>
            <button onClick={openNewSingle} style={{ ...primaryBtn, background: 'white', color: '#666', border: '1.5px solid #ddd', whiteSpace: 'nowrap' }}>
              <Plus size={12} /> 单题
            </button>
            <button onClick={openNewScenario} style={{ ...primaryBtn, whiteSpace: 'nowrap' }}>
              <Plus size={12} /> 新建场景
            </button>
          </div>
        </div>

        {error && (
          <div role="alert" style={{ margin: '0 20px 12px', padding: '8px 12px', borderRadius: 8, background: '#fdecec', color: '#a12c2c', fontSize: 12 }}>
            {error}
          </div>
        )}

        {loading ? (
          <div style={{ textAlign: 'center', padding: 40, color: '#888' }}>加载中...</div>
        ) : (
          <div style={{ padding: '0 20px 20px', display: 'flex', flexDirection: 'column', gap: 14 }}>
            {!kindFilter && scenarios.length === 0 && looseItems.length === 0 && (
              <div style={{ textAlign: 'center', padding: 40, color: '#888' }}>
                <Layers size={40} style={{ opacity: 0.3, marginBottom: 12 }} />
                <p>这个范围里还没有操作题</p>
                <p style={{ fontSize: 12 }}>点右上角「新建场景」，一个场景可以一次出 1 单选 + 1 连线 + 1 匹配 + 1 排序</p>
              </div>
            )}
            {kindFilter && looseItems.length === 0 && (
              <div style={{ textAlign: 'center', padding: 40, color: '#888' }}>
                <p>这个范围里还没有{KIND_META[kindFilter]?.label || '该类题'}</p>
                <p style={{ fontSize: 12 }}>
                  {kindFilter === 'html_programming'
                    ? '点右上角「导入 HTML 编程题」，上传挖空模板后逐空填答案'
                    : '换一个题型或清除筛选再看看'}
                </p>
              </div>
            )}

            {!kindFilter && scenarios.map(item => (
              <ScenarioCard
                key={item.id}
                scenario={item}
                onEdit={() => openEditScenario(item)}
                onDelete={() => removeScenario(item)}
              />
            ))}

            {looseItems.length > 0 && (
              <div style={{ border: '1px dashed #ddd', borderRadius: 12, padding: 12, background: '#fcfcfd' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                  <span style={{ fontSize: 13, fontWeight: 700, color: '#666' }}>未归入场景的散题</span>
                  <span style={{ fontSize: 11, color: '#999' }}>{looseItems.length} 道</span>
                </div>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ background: '#f8f9fa' }}>
                      {['#', '题型', '小节', '难度', '题干摘要', '分值', '操作'].map(text => (
                        <th key={text} style={thStyle}>{text}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {looseItems.map((item, index) => {
                      const meta = KIND_META[item.kind] || KIND_META.match
                      return (
                        <tr key={item.id} style={{ borderBottom: '1px solid #f0f0f0' }}>
                          <td style={{ ...tdStyle, color: '#888' }}>{index + 1}</td>
                          <td style={tdStyle}>
                            <KindBadge kind={item.kind} />
                            {item.kind === 'html_programming' && item.subitem_count ? (
                              <span style={{ marginLeft: 6, fontSize: 11, color: '#7a828a' }}>
                                {item.subitem_count} 空
                              </span>
                            ) : null}
                          </td>
                          <td style={{ ...tdStyle, color: '#555' }}>{item.unit_name}</td>
                          <td style={tdStyle}>
                            <span style={{ fontSize: 11, fontWeight: 700, color: DIFFICULTY_COLOR[item.difficulty] || '#888' }}>
                              {DIFFICULTY_LABEL[item.difficulty] || item.difficulty}
                            </span>
                          </td>
                          <td style={{ ...tdStyle, textAlign: 'left', maxWidth: 340, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={plainQuestionPreview(item.text)}>
                            {plainQuestionPreview(item.text)}
                          </td>
                          <td style={{ ...tdStyle, fontWeight: 700, color: meta.color }}>{item.score}</td>
                          <td style={{ ...tdStyle, whiteSpace: 'nowrap' }}>
                            <button onClick={() => openEditSingle(item)} title="编辑" style={iconBtn}><Edit2 size={14} /></button>
                            <button onClick={() => removeSingle(item)} title="删除" style={{ ...iconBtn, color: '#dc3545', marginLeft: 6 }}><Trash2 size={14} /></button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>

      {editor.open && editor.form && (
        <ScenarioEditor
          form={editor.form}
          sections={sections}
          sectionLabel={sectionLabel}
          onChange={patchScenario}
          onClose={() => setEditor({ open: false, form: null })}
          onSave={saveScenario}
          saving={saving}
          error={editorError}
        />
      )}

      {single.open && single.form && (
        <SingleQuestionModal
          form={single.form}
          grade={grade}
          sections={sections}
          sectionLabel={sectionLabel}
          onChange={next => setSingle({ open: true, form: next })}
          onClose={() => setSingle({ open: false, form: null })}
          onSave={saveSingle}
          saving={saving}
          error={editorError}
        />
      )}

      {htmlModal.open && htmlModal.form && (
        <HtmlQuestionModal
          form={htmlModal.form}
          grade={grade}
          sections={sections}
          sectionLabel={sectionLabel}
          onChange={next => setHtmlModal({ open: true, form: next })}
          onClose={() => setHtmlModal({ open: false, form: null })}
          onSave={saveHtml}
          saving={saving}
          error={editorError}
        />
      )}

      {importOpen && (
        <ImportScenarioModal
          grade={grade}
          sections={sections}
          sectionLabel={sectionLabel}
          defaultUnit={unitName || sections[0]?.name || ''}
          onClose={() => setImportOpen(false)}
          onDone={async () => { setImportOpen(false); await loadData() }}
        />
      )}
    </div>
  )
}

function KindBadge({ kind }) {
  const meta = KIND_META[kind] || KIND_META.match
  return (
    <span style={{ padding: '2px 8px', borderRadius: 6, fontSize: 11, fontWeight: 700, background: `${meta.color}18`, color: meta.color, whiteSpace: 'nowrap' }}>
      {meta.label}
    </span>
  )
}

function ScenarioCard({ scenario, onEdit, onDelete }) {
  const summary = scenario.kind_summary || {}
  return (
    <div style={{ border: '1.5px solid #e6e8ef', borderRadius: 12, overflow: 'hidden' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '10px 14px', background: '#fafbff', flexWrap: 'wrap' }}>
        <Layers size={16} style={{ color: '#667eea', flexShrink: 0 }} />
        <span style={{ fontSize: 14, fontWeight: 700, color: '#333' }}>{scenario.name}</span>
        <span style={{ fontSize: 11, color: '#888' }}>{scenario.unit_name}</span>
        <div style={{ display: 'flex', gap: 4 }}>
          {KIND_ORDER.filter(kind => summary[kind]).map(kind => (
            <span key={kind} style={{ fontSize: 11, color: KIND_META[kind].color, background: `${KIND_META[kind].color}14`, borderRadius: 6, padding: '1px 6px', fontWeight: 700 }}>
              {KIND_META[kind].short} {summary[kind]}
            </span>
          ))}
        </div>
        <span style={{ fontSize: 11, color: '#888' }}>{scenario.question_count} 题 · {scenario.total_score} 分</span>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
          <button onClick={onEdit} style={{ ...smallBtn, color: '#667eea' }}><Edit2 size={12} /> 编辑场景</button>
          <button onClick={onDelete} style={{ ...smallBtn, color: '#dc3545' }}><Trash2 size={12} /></button>
        </div>
      </div>
      {scenario.intro && (
        <div style={{ padding: '8px 14px', borderBottom: '1px solid #f2f2f2', background: '#fffdf7' }}>
          <RichQuestionText value={scenario.intro} inline />
        </div>
      )}
      <div style={{ padding: '6px 14px 10px' }}>
        {(scenario.questions || []).map((item, index) => (
          <div key={item.id} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '5px 0', borderBottom: index === scenario.questions.length - 1 ? 'none' : '1px dashed #f0f0f0' }}>
            <span style={{ fontSize: 11, color: '#bbb', width: 18, flexShrink: 0 }}>{index + 1}</span>
            <KindBadge kind={item.kind} />
            <span style={{ fontSize: 12, color: '#555', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {plainQuestionPreview(item.text)}
            </span>
            <span style={{ marginLeft: 'auto', fontSize: 11, color: '#999', flexShrink: 0 }}>{item.score} 分</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function ScenarioEditor({ form, sections, sectionLabel, onChange, onClose, onSave, saving, error }) {
  const introRef = useRef(null)
  const filledCount = form.questions.filter(question => !isBlankQuestion(question)).length

  const patch = (changes) => onChange({ ...form, ...changes })

  const setQuestion = (index, next) => {
    onChange({ ...form, questions: form.questions.map((item, position) => position === index ? next : item) })
  }

  const addQuestion = (kind) => {
    onChange({ ...form, questions: [...form.questions, emptyQuestion(kind)] })
  }

  const removeQuestion = (index) => {
    if (form.questions.length <= 1) return
    onChange({ ...form, questions: form.questions.filter((_, position) => position !== index) })
  }

  const insertIntro = (snippet) => {
    const element = introRef.current
    const current = form.intro || ''
    const start = element?.selectionStart ?? current.length
    const end = element?.selectionEnd ?? current.length
    patch({ intro: `${current.slice(0, start)}${snippet}${current.slice(end)}` })
    requestAnimationFrame(() => {
      if (!element) return
      element.focus()
      const position = start + snippet.length
      element.setSelectionRange(position, position)
    })
  }

  const handleIntroPaste = async (event) => {
    const file = Array.from(event.clipboardData?.files || []).find(item => item.type.startsWith('image/'))
    if (!file) return
    event.preventDefault()
    try {
      insertIntro(await uploadQuestionImageMarkdown(file))
    } catch {
      // 粘贴图片失败不阻断录入，用户可改用「插图」按钮
    }
  }

  return (
    <div style={overlayStyle}>
      <div style={{ background: 'white', borderRadius: 14, width: 960, maxWidth: '96vw', maxHeight: '92vh', overflowY: 'auto', padding: 22 }}>
        <div style={{ display: 'flex', alignItems: 'center', marginBottom: 14 }}>
          <span style={{ fontSize: 16, fontWeight: 700, color: '#333' }}>
            {form.id ? '编辑场景' : '新建场景'}
          </span>
          <span style={{ marginLeft: 10, fontSize: 12, color: '#999' }}>
            一个场景 = 一场考试里的一个大题，下面可以挂多道小题
          </span>
          <button onClick={onClose} style={{ marginLeft: 'auto', background: 'none', border: 'none', cursor: 'pointer', color: '#888' }}>
            <X size={18} />
          </button>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr 100px', gap: 10, marginBottom: 12 }}>
          <div>
            <label style={labelStyle}>场景名称 *</label>
            <input
              value={form.name}
              onChange={event => patch({ name: event.target.value })}
              placeholder="例如：智慧校园"
              style={inputStyle}
            />
          </div>
          <div>
            <label style={labelStyle}>所属小节 *</label>
            <select value={form.unit} onChange={event => patch({ unit: event.target.value })} style={inputStyle}>
              <option value="">请选择</option>
              {sections.map(section => (
                <option key={section.id} value={section.name}>{sectionLabel(section)}</option>
              ))}
            </select>
          </div>
          <div>
            <label style={labelStyle}>排序</label>
            <input
              type="number"
              value={form.order}
              onChange={event => patch({ order: event.target.value })}
              style={inputStyle}
            />
          </div>
        </div>

        <div style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', marginBottom: 4 }}>
            <label style={{ ...labelStyle, marginBottom: 0 }}>场景说明（整包共享，学生只看到一次）</label>
            <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
              <QuestionImageButton onInsert={insertIntro} />
              <span style={{ fontSize: 11, color: '#999' }}>可粘贴截图</span>
            </div>
          </div>
          <textarea
            ref={introRef}
            value={form.intro}
            onChange={event => patch({ intro: event.target.value })}
            onPaste={handleIntroPaste}
            rows={3}
            placeholder="例如：某校要建设智慧校园，请围绕门禁、照明、环境监测完成下列任务。"
            style={{ ...inputStyle, resize: 'vertical' }}
          />
          {form.intro.trim() && (
            <div style={{ marginTop: 6, padding: 10, border: '1px dashed #ddd', borderRadius: 8, background: '#fafafa' }}>
              <RichQuestionText value={form.intro} inline />
            </div>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <span style={{ fontSize: 13, fontWeight: 700, color: '#333' }}>小题</span>
          <span style={{ fontSize: 12, color: '#888' }}>{form.questions.length} 道</span>
          <div style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
            {KIND_ORDER.map(kind => (
              <button key={kind} type="button" onClick={() => addQuestion(kind)} style={{ ...smallBtn, color: KIND_META[kind].color }}>
                <Plus size={12} /> {KIND_META[kind].short}
              </button>
            ))}
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {form.questions.map((question, index) => (
            <QuestionCard
              key={question.key}
              form={question}
              index={index}
              onChange={next => setQuestion(index, next)}
              onRemove={form.questions.length > 1 ? () => removeQuestion(index) : null}
            />
          ))}
        </div>

        {error && (
          <div role="alert" style={{ marginTop: 12, padding: '8px 12px', borderRadius: 8, background: '#fdecec', color: '#a12c2c', fontSize: 12 }}>
            {error}
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 14 }}>
          <button onClick={onClose} style={{ ...primaryBtn, background: '#f2f2f2', color: '#555' }}>取消</button>
          <button onClick={onSave} disabled={saving} style={{ ...primaryBtn, opacity: saving ? 0.7 : 1 }}>
            {saving ? <Loader size={13} /> : null} 保存场景（{filledCount}/{form.questions.length} 题）
          </button>
        </div>
      </div>
    </div>
  )
}

function QuestionCard({ form, index, onChange, onRemove }) {
  const textRef = useRef(null)
  const [collapsed, setCollapsed] = useState(false)
  const meta = KIND_META[form.kind] || KIND_META.match

  const patch = (changes) => onChange({ ...form, ...changes })

  const changeKind = (kind) => {
    // 题库里已有的题改题型等于换一道题，分值跟着默认值；新建卡则直接切
    onChange({ ...form, kind, score: form.id ? form.score : KIND_META[kind].score })
  }

  const insertAtCursor = (snippet) => {
    const element = textRef.current
    const current = form.text || ''
    const start = element?.selectionStart ?? current.length
    const end = element?.selectionEnd ?? current.length
    patch({ text: `${current.slice(0, start)}${snippet}${current.slice(end)}` })
    requestAnimationFrame(() => {
      if (!element) return
      element.focus()
      const position = start + snippet.length
      element.setSelectionRange(position, position)
    })
  }

  const handlePaste = async (event) => {
    const file = Array.from(event.clipboardData?.files || []).find(item => item.type.startsWith('image/'))
    if (!file) return
    event.preventDefault()
    try {
      insertAtCursor(await uploadQuestionImageMarkdown(file))
    } catch {
      // 粘贴失败时用户仍可用「插图」按钮
    }
  }

  return (
    <div style={{ border: `1.5px solid ${meta.color}33`, borderRadius: 10, background: 'white' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 10px', background: `${meta.color}0d`, borderTopLeftRadius: 9, borderTopRightRadius: 9 }}>
        <span style={{ fontSize: 12, fontWeight: 700, color: meta.color }}>第 {index + 1} 题</span>
        <div style={{ display: 'flex', gap: 4 }}>
          {KIND_ORDER.map(kind => {
            const item = KIND_META[kind]
            const active = form.kind === kind
            return (
              <button
                key={kind}
                type="button"
                onClick={() => changeKind(kind)}
                style={{
                  display: 'flex', alignItems: 'center', gap: 4, padding: '3px 8px', borderRadius: 6,
                  cursor: 'pointer', fontSize: 11, fontWeight: 700,
                  border: `1.5px solid ${active ? item.color : 'transparent'}`,
                  background: active ? `${item.color}18` : 'transparent',
                  color: active ? item.color : '#888',
                }}
              >
                <item.Icon size={12} /> {item.short}
              </button>
            )
          })}
        </div>
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: 11, color: '#888' }}>分值</span>
          <input
            type="number" min="1" max="100" value={form.score}
            onChange={event => patch({ score: event.target.value })}
            style={{ ...inputStyle, width: 64, padding: '3px 6px' }}
          />
          <select
            value={form.difficulty}
            onChange={event => patch({ difficulty: event.target.value })}
            style={{ ...inputStyle, width: 72, padding: '3px 6px' }}
          >
            {Object.entries(DIFFICULTY_LABEL).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
          </select>
          {onRemove && (
            <button type="button" onClick={onRemove} title="删除这道小题" style={{ ...smallBtn, color: '#dc3545' }}>
              <Trash2 size={12} />
            </button>
          )}
          <button type="button" onClick={() => setCollapsed(value => !value)} title={collapsed ? '展开' : '收起'} style={smallBtn}>
            {collapsed ? <ChevronDown size={12} /> : <ChevronUp size={12} />}
          </button>
        </div>
      </div>

      {!collapsed && (
        <div style={{ padding: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', marginBottom: 4 }}>
              <label style={{ ...labelStyle, marginBottom: 0 }}>题干 *</label>
              <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
                <QuestionImageButton onInsert={insertAtCursor} />
                <span style={{ fontSize: 11, color: '#999' }}>可粘贴截图</span>
              </div>
            </div>
            <textarea
              ref={textRef}
              value={form.text}
              onChange={event => patch({ text: event.target.value })}
              onPaste={handlePaste}
              rows={3}
              placeholder="请输入题干，可以插图、贴代码块"
              style={{ ...inputStyle, resize: 'vertical' }}
            />
            {form.text.trim() && (
              <div style={{ marginTop: 6, padding: 8, border: '1px dashed #ddd', borderRadius: 8, background: '#fafafa' }}>
                <RichQuestionText value={form.text} inline />
              </div>
            )}
          </div>

          <QuestionBody form={form} onChange={onChange} />

          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 11, color: '#999' }}>
              共 {subitemCount(form)} 小项 · 每小项 {((Number(form.score) || 0) / Math.max(1, subitemCount(form))).toFixed(2)} 分
            </span>
          </div>

          <div>
            <label style={labelStyle}>解析（可选）</label>
            <textarea
              value={form.explanation}
              onChange={event => patch({ explanation: event.target.value })}
              rows={2}
              placeholder="排序题解析不要用 A/B/C 指代步骤——每个学生的顺序都不一样"
              style={{ ...inputStyle, resize: 'vertical' }}
            />
          </div>
        </div>
      )}
    </div>
  )
}

function QuestionBody({ form, onChange }) {
  const patch = (changes) => onChange({ ...form, ...changes })

  if (form.kind === 'single_choice') {
    const setOption = (index, value) => {
      const options = [...form.options]
      options[index] = value
      patch({ options })
    }
    const addOption = () => {
      if (form.options.length >= 8) return
      patch({ options: [...form.options, ''] })
    }
    const removeOption = (index) => {
      if (form.options.length <= 2) return
      const options = form.options.filter((_, position) => position !== index)
      const correct = form.correct >= options.length ? options.length - 1 : form.correct
      patch({ options, correct })
    }
    return (
      <div style={{ border: '1px solid #eee', borderRadius: 8, padding: 10, display: 'flex', flexDirection: 'column', gap: 6 }}>
        <div style={{ fontSize: 11, color: '#888' }}>点左侧圆点标记正确答案；学生端选项顺序会按人打乱。</div>
        {form.options.map((option, index) => (
          <div key={index} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <input
              type="radio"
              checked={Number(form.correct) === index}
              onChange={() => patch({ correct: index })}
              style={{ cursor: 'pointer' }}
            />
            <input
              value={option}
              onChange={event => setOption(index, event.target.value)}
              placeholder={`选项 ${String.fromCharCode(65 + index)}`}
              style={inputStyle}
            />
            <button type="button" onClick={() => removeOption(index)} disabled={form.options.length <= 2} style={{ ...smallBtn, color: form.options.length <= 2 ? '#ccc' : '#dc3545' }}>
              <X size={12} />
            </button>
          </div>
        ))}
        <button type="button" onClick={addOption} disabled={form.options.length >= 8} style={{ ...smallBtn, alignSelf: 'start', color: form.options.length >= 8 ? '#ccc' : '#8b5cf6' }}>
          <Plus size={12} /> 添加选项
        </button>
      </div>
    )
  }

  if (form.kind === 'match') {
    const setPair = (side, index, value) => {
      const next = [...form[side]]
      next[index] = value
      patch({ [side]: next })
    }
    const addPair = () => {
      patch({
        left: [...form.left, ''],
        right: [...form.right, ''],
        answer: [...form.answer, form.left.length],
      })
    }
    const removePair = (index) => {
      if (form.left.length <= 2) return
      const answer = form.answer
        .filter((_, position) => position !== index)
        .map(target => (target > index ? target - 1 : target))
      patch({
        left: form.left.filter((_, position) => position !== index),
        right: form.right.filter((_, position) => position !== index),
        answer,
      })
    }
    const setAnswer = (index, value) => {
      const answer = [...form.answer]
      const target = Number(value)
      const occupied = answer.indexOf(target)
      if (occupied !== -1) answer[occupied] = answer[index]
      answer[index] = target
      patch({ answer })
    }
    return (
      <div style={{ border: '1px solid #eee', borderRadius: 8, padding: 10, display: 'grid', gap: 6 }}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 150px 1fr 32px', gap: 8, fontSize: 11, color: '#888' }}>
          <span>左项</span><span>正确配对</span><span>右项</span><span />
        </div>
        {form.left.map((text, index) => (
          <div key={index} style={{ display: 'grid', gridTemplateColumns: '1fr 150px 1fr 32px', gap: 8, alignItems: 'center' }}>
            <input value={text} onChange={event => setPair('left', index, event.target.value)} style={inputStyle} placeholder={`左项 ${index + 1}`} />
            <select value={form.answer[index] ?? index} onChange={event => setAnswer(index, event.target.value)} style={inputStyle}>
              {form.right.map((option, optionIndex) => (
                <option key={optionIndex} value={optionIndex}>右项 {optionIndex + 1}{option ? `：${option.slice(0, 12)}` : ''}</option>
              ))}
            </select>
            <input value={form.right[index] || ''} onChange={event => setPair('right', index, event.target.value)} style={inputStyle} placeholder={`右项 ${index + 1}`} />
            <button type="button" onClick={() => removePair(index)} disabled={form.left.length <= 2} style={{ ...smallBtn, color: form.left.length <= 2 ? '#ccc' : '#dc3545' }}>
              <X size={12} />
            </button>
          </div>
        ))}
        <button type="button" onClick={addPair} style={{ ...smallBtn, alignSelf: 'start', color: '#667eea' }}>
          <Plus size={12} /> 添加一组
        </button>
      </div>
    )
  }

  if (form.kind === 'choice_match') {
    const patchGroup = (index, changes) => {
      patch({ groups: form.groups.map((group, position) => position === index ? { ...group, ...changes } : group) })
    }
    const setOption = (groupIndex, optionIndex, value) => {
      const options = [...form.groups[groupIndex].options]
      options[optionIndex] = value
      patchGroup(groupIndex, { options })
    }
    const addOption = (groupIndex) => {
      const group = form.groups[groupIndex]
      patchGroup(groupIndex, { options: [...group.options, ''] })
    }
    const removeOption = (groupIndex, optionIndex) => {
      const group = form.groups[groupIndex]
      if (group.options.length <= 2) return
      const options = group.options.filter((_, index) => index !== optionIndex)
      const correct = group.correct >= options.length ? options.length - 1 : group.correct
      patchGroup(groupIndex, { options, correct })
    }
    return (
      <div style={{ border: '1px solid #eee', borderRadius: 8, padding: 10, display: 'grid', gap: 10 }}>
        {form.groups.map((group, groupIndex) => (
          <div key={groupIndex} style={{ border: '1px solid #f0f0f0', borderRadius: 8, padding: 8 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 6 }}>
              <span style={{ fontSize: 11, color: '#888', flexShrink: 0 }}>第 {groupIndex + 1} 空</span>
              <input
                value={group.stem}
                onChange={event => patchGroup(groupIndex, { stem: event.target.value })}
                placeholder="例如：监测温度应选用______传感器。"
                style={inputStyle}
              />
              <button
                type="button"
                onClick={() => patch({ groups: form.groups.filter((_, position) => position !== groupIndex) })}
                disabled={form.groups.length <= 1}
                style={{ ...smallBtn, color: form.groups.length <= 1 ? '#ccc' : '#dc3545' }}
              >
                <Trash2 size={12} />
              </button>
            </div>
            {group.options.map((option, optionIndex) => (
              <div key={optionIndex} style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 5 }}>
                <input
                  type="radio"
                  checked={Number(group.correct) === optionIndex}
                  onChange={() => patchGroup(groupIndex, { correct: optionIndex })}
                  style={{ cursor: 'pointer' }}
                />
                <input
                  value={option}
                  onChange={event => setOption(groupIndex, optionIndex, event.target.value)}
                  placeholder={`选项 ${optionIndex + 1}`}
                  style={inputStyle}
                />
                <button type="button" onClick={() => removeOption(groupIndex, optionIndex)} disabled={group.options.length <= 2} style={{ ...smallBtn, color: group.options.length <= 2 ? '#ccc' : '#dc3545' }}>
                  <X size={12} />
                </button>
              </div>
            ))}
            <button type="button" onClick={() => addOption(groupIndex)} style={{ ...smallBtn, color: '#11998e' }}>
              <Plus size={12} /> 添加选项
            </button>
          </div>
        ))}
        <button
          type="button"
          onClick={() => patch({ groups: [...form.groups, { stem: '', options: ['', ''], correct: 0 }] })}
          style={{ ...smallBtn, alignSelf: 'start', color: '#667eea' }}
        >
          <Plus size={12} /> 添加一个空
        </button>
      </div>
    )
  }

  return (
    <div style={{ border: '1px solid #eee', borderRadius: 8, padding: 10, display: 'grid', gap: 6 }}>
      <div style={{ fontSize: 11, color: '#888' }}>按正确顺序填写步骤；学生看到的是打乱后的顺序。</div>
      {form.steps.map((step, index) => (
        <div key={index} style={{ display: 'grid', gridTemplateColumns: '26px 1fr 32px', gap: 8, alignItems: 'center' }}>
          <span style={{ fontSize: 12, color: '#999' }}>{index + 1}</span>
          <input
            value={step}
            onChange={event => patch({ steps: form.steps.map((value, position) => position === index ? event.target.value : value) })}
            placeholder={`第 ${index + 1} 步`}
            style={inputStyle}
          />
          <button
            type="button"
            onClick={() => patch({ steps: form.steps.filter((_, position) => position !== index) })}
            disabled={form.steps.length <= 2}
            style={{ ...smallBtn, color: form.steps.length <= 2 ? '#ccc' : '#dc3545' }}
          >
            <X size={12} />
          </button>
        </div>
      ))}
      <button
        type="button"
        onClick={() => patch({ steps: [...form.steps, ''] })}
        style={{ ...smallBtn, alignSelf: 'start', color: '#667eea' }}
      >
        <Plus size={12} /> 添加一步
      </button>
    </div>
  )
}

function SingleQuestionModal({ form, grade, sections, sectionLabel, onChange, onClose, onSave, saving, error }) {
  const [question, setQuestion] = useState(form)
  const patch = (changes) => {
    const next = { ...question, ...changes }
    setQuestion(next)
    onChange(next)
  }

  return (
    <div style={overlayStyle}>
      <div style={{ background: 'white', borderRadius: 14, width: 820, maxWidth: '94vw', maxHeight: '92vh', overflowY: 'auto', padding: 22 }}>
        <div style={{ display: 'flex', alignItems: 'center', marginBottom: 12 }}>
          <span style={{ fontSize: 16, fontWeight: 700, color: '#333' }}>{form.id ? '编辑散题' : '新建单题'}</span>
          <span style={{ marginLeft: 10, fontSize: 12, color: '#999' }}>散题不参与场景，适合快速补一道题</span>
          <button onClick={onClose} style={{ marginLeft: 'auto', background: 'none', border: 'none', cursor: 'pointer', color: '#888' }}>
            <X size={18} />
          </button>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 10 }}>
          <div>
            <label style={labelStyle}>小节 *</label>
            <select value={question.unit} onChange={event => patch({ unit: event.target.value })} style={inputStyle}>
              <option value="">请选择</option>
              {sections.map(section => (
                <option key={section.id} value={section.name}>{sectionLabel(section)}</option>
              ))}
            </select>
          </div>
          <div>
            <label style={labelStyle}>年级</label>
            <div style={{ ...inputStyle, background: '#f7f8fa', color: '#666' }}>{grade}</div>
          </div>
        </div>

        <QuestionCard form={question} index={0} onChange={patch} onRemove={null} />

        {error && (
          <div role="alert" style={{ marginTop: 12, padding: '8px 12px', borderRadius: 8, background: '#fdecec', color: '#a12c2c', fontSize: 12 }}>
            {error}
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 14 }}>
          <button onClick={onClose} style={{ ...primaryBtn, background: '#f2f2f2', color: '#555' }}>取消</button>
          <button onClick={onSave} disabled={saving} style={{ ...primaryBtn, opacity: saving ? 0.7 : 1 }}>
            {saving ? <Loader size={13} /> : null} 保存
          </button>
        </div>
      </div>
    </div>
  )
}

/**
 * HTML 编程题的编辑弹窗（PRD 2026-12-08 第 4.1 节）。
 *
 * 流程固定成三步：上传模板 → 自动识别 ① 这类编号 → 逐空填参考答案。
 * 老师不需要手写定位器；保存前服务端会再校验一遍编号唯一性和路径登记。
 */
function HtmlQuestionModal({ form, grade, sections, sectionLabel, onChange, onClose, onSave, saving, error }) {
  const [question, setQuestion] = useState(form)
  const [inspecting, setInspecting] = useState(false)
  const [inspectError, setInspectError] = useState('')
  const templateRef = useRef(null)
  const zipRef = useRef(null)

  const patch = (changes) => {
    const next = { ...question, ...changes }
    setQuestion(next)
    onChange(next)
  }

  const patchBlank = (index, changes) => {
    patch({
      blanks: question.blanks.map((row, i) => (i === index ? { ...row, ...changes } : row)),
    })
  }

  const pickTemplate = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setInspecting(true)
    setInspectError('')
    try {
      const data = await inspectHtmlTemplate(file)
      // 重新识别时按编号沿用已填内容，换个模板不至于把答案全清空
      const previous = new Map((question.blanks || []).map(row => [row.marker, row]))
      const blanks = (data.candidates || []).map(candidate => {
        const old = previous.get(candidate.marker)
        return {
          marker: candidate.marker,
          label: old?.label || '',
          kind: old?.kind || candidate.kind_hint,
          attribute: old?.attribute ?? candidate.attribute,
          expected: old?.expected || '',
          tag: candidate.tag,
          preview: candidate.preview,
        }
      })
      patch({ templateFile: file, templateName: data.template_name, blanks })
      if (!blanks.length) {
        setInspectError('模板里没有识别到 ① 这类编号。编号要独占整个元素文字或整个属性值，例如 <h1>①</h1>、<img src="②">')
      }
    } catch (err) {
      setInspectError(err?.message || '模板识别失败')
    } finally {
      setInspecting(false)
    }
  }

  const pickZip = (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (file) patch({ assetZipFile: file, removeZip: false })
  }

  return (
    <div style={overlayStyle}>
      <div style={{ background: 'white', borderRadius: 14, width: 900, maxWidth: '96vw', maxHeight: '92vh', overflowY: 'auto', padding: 22 }}>
        <div style={{ display: 'flex', alignItems: 'center', marginBottom: 12 }}>
          <Code2 size={18} style={{ color: KIND_META.html_programming.color, marginRight: 6 }} />
          <span style={{ fontSize: 16, fontWeight: 700, color: '#333' }}>
            {form.id ? '编辑 HTML 编程题' : '导入 HTML 编程题'}
          </span>
          <span style={{ marginLeft: 10, fontSize: 12, color: '#999' }}>
            学生本地改文件、只上传 HTML，服务端按空位判分
          </span>
          <button onClick={onClose} style={{ marginLeft: 'auto', background: 'none', border: 'none', cursor: 'pointer', color: '#888' }}>
            <X size={18} />
          </button>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr 1fr', gap: 10, marginBottom: 10 }}>
          <div>
            <label style={labelStyle}>小节 *</label>
            <select value={question.unit} onChange={event => patch({ unit: event.target.value })} style={inputStyle}>
              <option value="">请选择</option>
              {sections.map(section => (
                <option key={section.id} value={section.name}>{sectionLabel(section)}</option>
              ))}
            </select>
          </div>
          <div>
            <label style={labelStyle}>年级</label>
            <div style={{ ...inputStyle, background: '#f7f8fa', color: '#666' }}>{grade}</div>
          </div>
          <div>
            <label style={labelStyle}>分值</label>
            <input
              type="number" min="1" max="100" value={question.score}
              onChange={event => patch({ score: event.target.value })}
              style={inputStyle}
            />
          </div>
          <div>
            <label style={labelStyle}>难度</label>
            <select value={question.difficulty} onChange={event => patch({ difficulty: event.target.value })} style={inputStyle}>
              {Object.entries(DIFFICULTY_LABEL).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
            </select>
          </div>
        </div>

        <div style={{ marginBottom: 12 }}>
          <label style={labelStyle}>题干 * <span style={{ fontWeight: 400, color: '#999' }}>列出每空要做什么，Markdown 可用</span></label>
          <textarea
            value={question.text}
            onChange={event => patch({ text: event.target.value })}
            rows={4}
            placeholder="例如：请把标题改成「白省好少年」，并给图片填上正确的相对路径。"
            style={{ ...inputStyle, resize: 'vertical' }}
          />
        </div>

        {/* 模板与空位识别 */}
        <div style={{ border: '1.5px solid #d9e6e2', borderRadius: 10, padding: 12, marginBottom: 12, background: '#fbfdfc' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: question.blanks.length ? 10 : 0 }}>
            <input ref={templateRef} type="file" accept=".html,.htm" onChange={pickTemplate} style={{ display: 'none' }} />
            <button
              type="button"
              onClick={() => templateRef.current?.click()}
              disabled={inspecting}
              style={{ ...primaryBtn, background: 'white', color: '#0f6e56', border: '1.5px solid #0f6e56' }}
            >
              {inspecting ? <Loader size={12} /> : <Upload size={12} />}
              {inspecting ? '识别中…' : (question.templateName ? '更换模板' : '上传模板')}
            </button>
            <span style={{ fontSize: 12, color: question.templateName ? '#0f6e56' : '#999', fontWeight: question.templateName ? 700 : 400 }}>
              {question.templateName || '还没有上传模板'}
              {question.revisionVersion ? `（当前 v${question.revisionVersion}）` : ''}
            </span>
            <span style={{ marginLeft: 'auto', fontSize: 12, color: '#7a828a' }}>
              {question.blanks.length
                ? <>识别到 <b>{question.blanks.length}</b> 个空位，在下面逐空填「参考答案」</>
                : '上传模板后，下方会出现每个空位的「参考答案」输入框'}
            </span>
          </div>

          {question.blanks.length > 0 && (
            <div style={{ borderTop: '1px dashed #dbe7e3', paddingTop: 8 }}>
              <div style={{ display: 'grid', gridTemplateColumns: '52px 1.4fr 1fr 78px 1.6fr', gap: 6, fontSize: 11, fontWeight: 700, color: '#7a828a', marginBottom: 4 }}>
                <span>编号</span><span>空位说明</span><span>检查</span><span>属性</span><span>参考答案 *</span>
              </div>
              {question.blanks.map((blank, index) => (
                <div key={`${blank.marker}-${index}`} style={{ display: 'grid', gridTemplateColumns: '52px 1.4fr 1fr 78px 1.6fr', gap: 6, alignItems: 'center', marginBottom: 4 }}>
                  <span style={{ fontSize: 14, fontWeight: 700, color: '#0f6e56' }} title={blank.preview || ''}>{blank.marker}</span>
                  <input
                    value={blank.label}
                    onChange={event => patchBlank(index, { label: event.target.value })}
                    placeholder={blank.tag ? `<${blank.tag}>` : '如：主标题'}
                    style={{ ...inputStyle, padding: '4px 7px' }}
                  />
                  <select
                    value={blank.kind}
                    onChange={event => patchBlank(index, { kind: event.target.value })}
                    style={{ ...inputStyle, padding: '4px 7px' }}
                  >
                    {Object.entries(HTML_CHECK_LABEL).map(([value, text]) => (
                      <option key={value} value={value}>{text}</option>
                    ))}
                  </select>
                  <input
                    value={blank.attribute}
                    onChange={event => patchBlank(index, { attribute: event.target.value })}
                    disabled={blank.kind === 'text'}
                    placeholder={blank.kind === 'text' ? '—' : (blank.kind === 'css' ? 'background-color' : 'src')}
                    style={{ ...inputStyle, padding: '4px 7px', background: blank.kind === 'text' ? '#f2f4f6' : 'white' }}
                  />
                  <input
                    value={blank.expected}
                    onChange={event => patchBlank(index, { expected: event.target.value })}
                    placeholder={blank.kind === 'relative_path' ? 'images/student.jpg' : (blank.kind === 'css' ? '如：#f5f7fb 或 0.6' : '期望的文字或属性值')}
                    style={{ ...inputStyle, padding: '4px 7px' }}
                  />
                </div>
              ))}
            </div>
          )}

          {inspectError && (
            <div role="alert" style={{ marginTop: 8, padding: '6px 10px', borderRadius: 6, background: '#fff5e6', color: '#8a5a00', fontSize: 12, lineHeight: 1.6 }}>
              {inspectError}
            </div>
          )}
        </div>

        {/* 素材下发说明 */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 10 }}>
          <div>
            <label style={labelStyle}>桌面作业文件夹名</label>
            <input
              value={question.desktopFolder}
              onChange={event => patch({ desktopFolder: event.target.value })}
              placeholder="如：期末网页练习"
              style={inputStyle}
            />
          </div>
          <div>
            <label style={labelStyle}>备用素材包（.zip，≤5 MB）</label>
            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <input ref={zipRef} type="file" accept=".zip" onChange={pickZip} style={{ display: 'none' }} />
              <button type="button" onClick={() => zipRef.current?.click()} style={{ ...smallBtn, padding: '5px 9px' }}>
                选择 ZIP
              </button>
              <span style={{ fontSize: 12, color: '#7a828a' }}>
                {question.assetZipFile?.name || question.zipName || '未上传'}
              </span>
              {(question.assetZipFile || question.zipName) && !question.removeZip && (
                <button
                  type="button"
                  onClick={() => patch({ assetZipFile: null, removeZip: true, zipName: '' })}
                  style={{ ...smallBtn, color: '#dc3545' }}
                >
                  移除
                </button>
              )}
            </div>
          </div>
        </div>

        <div style={{ marginBottom: 10 }}>
          <label style={labelStyle}>打开路径说明 <span style={{ fontWeight: 400, color: '#999' }}>写清从桌面打开哪个文件，学生照做即可</span></label>
          <input
            value={question.openHint}
            onChange={event => patch({ openHint: event.target.value })}
            placeholder="如：打开桌面的「期末网页练习」文件夹，双击 index.html"
            style={inputStyle}
          />
        </div>

        <div style={{ marginBottom: 10 }}>
          <label style={labelStyle}>素材清单 <span style={{ fontWeight: 400, color: '#999' }}>一行一个相对路径，路径题只能指向这里登记的文件</span></label>
          <textarea
            value={question.assets}
            onChange={event => patch({ assets: event.target.value })}
            rows={3}
            placeholder={'images/student.jpg'}
            style={{ ...inputStyle, resize: 'vertical', fontFamily: 'monospace', fontSize: 12 }}
          />
        </div>

        <div style={{ marginBottom: 10 }}>
          <label style={labelStyle}>解析 <span style={{ fontWeight: 400, color: '#999' }}>交卷后才展示给学生</span></label>
          <textarea
            value={question.explanation}
            onChange={event => patch({ explanation: event.target.value })}
            rows={3}
            style={{ ...inputStyle, resize: 'vertical' }}
          />
        </div>

        {error && (
          <div role="alert" style={{ marginTop: 4, padding: '8px 12px', borderRadius: 8, background: '#fdecec', color: '#a12c2c', fontSize: 12 }}>
            {error}
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 12 }}>
          <button onClick={onClose} style={{ ...primaryBtn, background: '#f2f2f2', color: '#555' }}>取消</button>
          <button onClick={onSave} disabled={saving} style={{ ...primaryBtn, opacity: saving ? 0.7 : 1 }}>
            {saving ? <Loader size={13} /> : null} 保存
          </button>
        </div>
      </div>
    </div>
  )
}

function ImportScenarioModal({ grade, sections, sectionLabel, defaultUnit, onClose, onDone }) {
  const [unit, setUnit] = useState(defaultUnit)
  const [scenarioName, setScenarioName] = useState('')
  const [scenarioIntro, setScenarioIntro] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  const template = JSON.stringify({
    scenario: '智慧校园',
    scenario_intro: '某校要建设智慧校园，请围绕门禁、照明、环境监测完成下列任务。',
    questions: [
      {
        type: 'single',
        question: '采集教室温湿度最适合用哪种设备？',
        options: ['摄像头', '温湿度传感器', '路由器', '投影仪'],
        answer: 'B',
      },
      {
        type: 'matching',
        question: '请把智慧校园子系统与功能连线。',
        leftItems: ['门禁系统', '照明系统'],
        rightItems: ['身份识别', '智能调光'],
        answer: ['身份识别', '智能调光'],
      },
      {
        type: 'choiceMatch',
        question: '为下列数据选择合适的存储位置。',
        matchGroups: [
          { stem: '学生人脸特征', opts: ['本地存储', '云端存储'], correctIdx: 0 },
          { stem: '实时温湿度', opts: ['本地存储', '云端存储'], correctIdx: 1 },
        ],
      },
      {
        type: 'ordering',
        question: '按一卡通刷卡进校的流程排序。',
        items: ['刷卡', '读卡器上传', '系统校验', '闸机放行'],
        answer: 'A → B → C → D',
      },
    ],
  }, null, 2)

  const submit = async () => {
    setMessage('')
    if (!unit) { setMessage('请先选择导入到哪个小节'); return }
    let parsed
    try {
      parsed = JSON.parse(text)
    } catch {
      setMessage('JSON 格式不正确，请检查逗号与引号')
      return
    }
    const questions = Array.isArray(parsed) ? parsed : parsed.questions
    if (!Array.isArray(questions) || !questions.length) {
      setMessage('JSON 里没有 questions 数组')
      return
    }
    setBusy(true)
    try {
      const result = await importOperationQuestions({
        unit,
        grade,
        scenario: scenarioName.trim() || (Array.isArray(parsed) ? '' : (parsed.scenario || '')),
        scenario_intro: scenarioIntro.trim() || (Array.isArray(parsed) ? '' : (parsed.scenario_intro || '')),
        questions,
      })
      setMessage(result.detail || `已导入 ${result.imported} 道`)
      await onDone()
    } catch (err) {
      setMessage(firstError(err?.data, err?.message || '导入失败'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div style={overlayStyle}>
      <div style={{ background: 'white', borderRadius: 14, width: 780, maxWidth: '94vw', maxHeight: '92vh', overflowY: 'auto', padding: 22 }}>
        <div style={{ display: 'flex', alignItems: 'center', marginBottom: 10 }}>
          <span style={{ fontSize: 16, fontWeight: 700, color: '#333' }}>导入场景</span>
          <button onClick={onClose} style={{ marginLeft: 'auto', background: 'none', border: 'none', cursor: 'pointer', color: '#888' }}>
            <X size={18} />
          </button>
        </div>
        <div style={{ fontSize: 12, color: '#666', marginBottom: 10 }}>
          JSON 里同时写多道小题，导入后会落进同一个场景；也支持原始写法（<code>type / leftItems / answer</code>）。
          题干里的 <code>data:image/png;base64,...</code> 会自动转存成图片地址。
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10, marginBottom: 10 }}>
          <div>
            <label style={labelStyle}>导入到小节 *</label>
            <select value={unit} onChange={event => setUnit(event.target.value)} style={inputStyle}>
              <option value="">请选择</option>
              {sections.map(section => (
                <option key={section.id} value={section.name}>{sectionLabel(section)}</option>
              ))}
            </select>
          </div>
          <div>
            <label style={labelStyle}>场景名称（留空 = 散题）</label>
            <input value={scenarioName} onChange={event => setScenarioName(event.target.value)} placeholder="例如：智慧校园" style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>年级</label>
            <div style={{ ...inputStyle, background: '#f7f8fa', color: '#666' }}>{grade}</div>
          </div>
        </div>

        <div style={{ marginBottom: 10 }}>
          <label style={labelStyle}>场景说明（可选）</label>
          <input value={scenarioIntro} onChange={event => setScenarioIntro(event.target.value)} placeholder="整包共享的背景说明，学生只看到一次" style={inputStyle} />
        </div>

        <textarea
          value={text}
          onChange={event => setText(event.target.value)}
          rows={14}
          placeholder={template}
          style={{ ...inputStyle, fontFamily: 'ui-monospace, monospace', fontSize: 12, resize: 'vertical' }}
        />
        {message && (
          <div style={{ marginTop: 8, padding: '8px 12px', borderRadius: 8, background: '#eef6ff', color: '#1a5b96', fontSize: 12 }}>
            {message}
          </div>
        )}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 12 }}>
          <button onClick={onClose} style={{ ...primaryBtn, background: '#f2f2f2', color: '#555' }}>关闭</button>
          <button onClick={submit} disabled={busy} style={{ ...primaryBtn, opacity: busy ? 0.7 : 1 }}>
            {busy ? <Loader size={13} /> : null} 开始导入
          </button>
        </div>
      </div>
    </div>
  )
}

const filterStyle = {
  padding: '4px 6px', borderRadius: 8, border: '1.5px solid #ddd', fontSize: 12, flexShrink: 0,
}
const thStyle = {
  padding: '8px 10px', textAlign: 'center', fontWeight: 700, color: '#666', whiteSpace: 'nowrap',
}
const tdStyle = { padding: '8px 10px', textAlign: 'center' }
const primaryBtn = {
  padding: '5px 12px', borderRadius: 8, border: 'none', background: '#667eea', color: 'white',
  cursor: 'pointer', fontWeight: 700, fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4,
}
const iconBtn = {
  background: 'none', border: 'none', cursor: 'pointer', color: '#17a2b8', padding: 4, display: 'inline-flex',
}
const overlayStyle = {
  position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.45)', display: 'flex',
  alignItems: 'center', justifyContent: 'center', zIndex: 1000, padding: 20,
}
