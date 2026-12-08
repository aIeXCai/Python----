import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useParams, useNavigate, Link } from 'react-router-dom'
import Navbar from '../../../components/Navbar.jsx'
import RichQuestionText from '../../../components/RichQuestionText.jsx'
import {
  drawInfoQuizHex,
  optInInfoQuizHex,
  skipInfoQuizHexQuestion,
  clearInfoQuizHexSkip,
  saveInfoQuizAnswers,
  shuffleInfoQuizHex,
  startInfoQuizAttempt,
  submitInfoQuizAttempt,
  toggleInfoQuizHexTimeStop,
  uploadInfoQuizHtmlFile,
  fetchInfoQuizHtmlMaterial,
  // 它只是发请求的普通函数，`use` 前缀会被 eslint 误判成 Hook，导入时改名
  useInfoQuizHex as submitHexAction,
} from '../../../api/info.js'
import { useChat } from '../../../contexts/ChatContext.jsx'
import { Loader, Clock, ChevronLeft, ChevronRight, Star, Pause, Play } from 'lucide-react'
import HexDrawOverlay from './HexDrawOverlay.jsx'
import HexOptInDialog from './HexOptInDialog.jsx'
import HexCardDetails from './HexCardDetails.jsx'
import HexEffects from './HexEffects.jsx'
import QuizHexActions from './QuizHexActions.jsx'
import OperationAnswer from './operation/OperationAnswer.jsx'
import HtmlProgrammingQuestion from './operation/HtmlProgrammingQuestion.jsx'
import ScenarioBanner from './operation/ScenarioBanner.jsx'
import { KIND_LABEL, answeredCount, buildPages, isAnswered, isChoiceKind, pageIndexOf } from './operation/answers.js'
import {
  SOUP_LINES,
  makeArithmeticQuestions,
  pickTraditionalItems,
  rarityMeta,
  shuffleOptions,
  splitChars,
  toTraditional,
} from './hexEffects.js'
import './hex.css'
import './operation/operation.css'

// 作答保存去抖时间：从 400ms 调大到 1500ms，把快速连续作答合并成一次写入，
// 显著降低全班并发作答时的 SQLite 写锁压力（页面切换/离开时有兜底强制保存）
const SAVE_DELAY_MS = 1500
const answerKey = (answers, backups) => JSON.stringify([answers, backups])

const INITIAL_FX = {
  blackout: false,
  brightness: 100,
  mirror: false,
  rotate: 0,
  nightMode: false,
  neon: null,
  font: null,
  fontSize: {},
  traditional: {},
  drift: {},
  // 2026-12-01 新增灰卡
  timeGhost: 0,        // 时间幻觉：倒计时的假偏移（秒）
  ink: null,           // 墨点遮字：{left, top, width} 百分比
  echo: null,          // 选项残影：{rows:[{itemId,texts}]}
  fogNumbers: [],      // 题号迷雾：假的题号批次
  fakeProgress: 30,    // 进度迷雾：假进度百分比
  shed: null,          // 字迹脱落：{itemId, letter, hidden}
}

const BUFFER_HINT = '缓冲中……'

// 放在组件外：避免在渲染作用域里直接调用 Math.random（React Compiler purity 规则）
const pickSoupLine = () => SOUP_LINES[Math.floor(Math.random() * SOUP_LINES.length)]

// 「手滑」的躲闪位移与节流时间同样放组件外，理由同上
const nowMs = () => Date.now()
const slipShift = () => ({
  x: Math.round((Math.random() < 0.5 ? -1 : 1) * (34 + Math.random() * 40)),
  y: Math.round((Math.random() < 0.5 ? -1 : 1) * (10 + Math.random() * 16)),
})
// 每道题躲 3 次：翻到新题就回满，不是整场只用 3 次
const SLIP_DODGES_PER_PAGE = 3

export default function QuizPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const chat = useChat()
  const setChatContext = chat.setContext
  const setChatDisabled = chat.setDisabled
  const closeChat = chat.close
  const [quiz, setQuiz] = useState(null)
  const [questions, setQuestions] = useState([])
  const [answers, setAnswers] = useState({})
  const [attemptId, setAttemptId] = useState(null)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [saveStatus, setSaveStatus] = useState('')
  const [error, setError] = useState('')
  const [username, setUsername] = useState('')
  const [grade, setGrade] = useState('')
  const [classNum, setClassNum] = useState('')
  const [timeLeft, setTimeLeft] = useState(null)
  const [currentIdx, setCurrentIdx] = useState(0)

  // ── 海克斯相关状态 ──
  const [hexCard, setHexCard] = useState(null)
  // 首次作答、还没做「注入 / 老实答题」选择时，弹选择框而不是直接抽卡
  const [hexChoosing, setHexChoosing] = useState(false)
  const [hexOptBusy, setHexOptBusy] = useState(false)
  const [hexDrawing, setHexDrawing] = useState(false)
  const [hexReady, setHexReady] = useState(false)
  const [hexError, setHexError] = useState('')
  const [hexRedraw, setHexRedraw] = useState(null)
  const [hexRedrawing, setHexRedrawing] = useState(false)
  // 每次抽到新卡就 +1，用来重播揭示动画
  const [hexSeq, setHexSeq] = useState(0)
  const [fx, setFx] = useState(INITIAL_FX)
  const [blockState, setBlockState] = useState({ active: false, reason: '' })
  // 「时间静止」：剩余额度与当前是否暂停，均由服务端下发
  const [timeStop, setTimeStop] = useState(null)
  const [timeStopBusy, setTimeStopBusy] = useState(false)
  const [popup, setPopup] = useState(null)
  const [arithmetic, setArithmetic] = useState(null)
  const [submitTries, setSubmitTries] = useState(0)
  const [wrapUp, setWrapUp] = useState(null)
  const [marks, setMarks] = useState({})
  const [note, setNote] = useState('')
  // 「跳过一题」：按答对计分的题号，最多 1 个
  const [skipPositions, setSkipPositions] = useState([])
  const [skipBusy, setSkipBusy] = useState(false)
  const [backupAnswers, setBackupAnswers] = useState({})
  const [backupTarget, setBackupTarget] = useState(null)
  // HTML 编程题的上传状态：{ [item_id]: { status, error } }
  const [htmlUploads, setHtmlUploads] = useState({})
  const [betDraft, setBetDraft] = useState([])
  const [betCandidates, setBetCandidates] = useState([])
  const [interaction, setInteraction] = useState({})
  const [swapOffer, setSwapOffer] = useState(null)
  const [swapDraft, setSwapDraft] = useState([])
  const [timeEffect, setTimeEffect] = useState({})
  const [lastStandActive, setLastStandActive] = useState(false)
  const [hexBusy, setHexBusy] = useState(false)
  // 「手滑」：点选项时按钮躲开。每道题（每页）各 3 次，翻到新题就重置
  const [slipDodges, setSlipDodges] = useState(SLIP_DODGES_PER_PAGE)
  const [slipSpots, setSlipSpots] = useState({})
  const [holdKey, setHoldKey] = useState(null)
  const [slipHint, setSlipHint] = useState('')
  // 「错题洗牌」：自动换题后给一句提示，学生才知道题目怎么变了
  const [shuffleNotice, setShuffleNotice] = useState('')

  const answersRef = useRef({})
  // 在途上传：交卷前要等它们落地，否则刚传的文件会被"未作答"结算
  const htmlUploadsRef = useRef({})
  const backupAnswersRef = useRef({})
  const hexActionRef = useRef(null)
  const revisionRef = useRef(0)
  const attemptIdRef = useRef(null)
  const deadlineRef = useRef(null)
  const lastStandBoundaryRef = useRef(null)
  const serverOffsetRef = useRef(0)
  const saveTimerRef = useRef(null)
  const saveChainRef = useRef(Promise.resolve())
  const lastSavedRef = useRef(answerKey({}, {}))
  const autoSubmittedRef = useRef(false)
  const blockTimerRef = useRef(null)
  const arithmeticDoneRef = useRef(false)
  // 「时间静止」暂停中：记录本地开始计时的时刻，用于把倒计时冻住
  const timeStopRef = useRef(null)
  const timeStopPauseStartRef = useRef(0)

  const drawnHexId = hexCard?.id || ''
  const hexId = hexReady ? drawnHexId : ''
  const hexParams = hexCard?.params || {}

  // 定时触发的效果（错题洗牌）拿不到最新的 state，统一走 ref
  const hexIdRef = useRef('')
  const blockActiveRef = useRef(false)
  const submittingRef = useRef(false)
  const currentPositionRef = useRef(1)
  const slipDodgeRef = useRef('')
  const slipLockRef = useRef(0)
  const holdTimerRef = useRef(null)
  const holdUnlockedRef = useRef('')

  useEffect(() => { hexIdRef.current = hexId }, [hexId])
  // 「手滑」：换题即回满 3 次，同时清掉上题残留的位移与提示
  useEffect(() => {
    setSlipDodges(SLIP_DODGES_PER_PAGE)
    setSlipSpots({})
    setSlipHint('')
    slipDodgeRef.current = ''
    slipLockRef.current = 0
  }, [currentIdx, hexId])
  useEffect(() => () => window.clearTimeout(holdTimerRef.current), [])
  useEffect(() => { blockActiveRef.current = blockState.active }, [blockState.active])
  useEffect(() => { submittingRef.current = submitting }, [submitting])
  useEffect(() => {
    if (hexId === 'slip') setSlipDodges(hexParams.dodges || 3)
  }, [hexId, hexParams.dodges])

  // 当前页第一题的题号：错题洗牌要告诉后端换哪一道
  const pagesForPosition = useMemo(() => buildPages(questions), [questions])
  useEffect(() => {
    const page = pagesForPosition[Math.min(currentIdx, Math.max(0, pagesForPosition.length - 1))]
    currentPositionRef.current = page?.items?.[0]?.position || 1
  }, [pagesForPosition, currentIdx])

  const patchFx = useCallback((patch) => {
    setFx(prev => (typeof patch === 'function' ? { ...prev, ...patch(prev) } : { ...prev, ...patch }))
  }, [])

  const setBlocked = useCallback((active, reason = '') => {
    setBlockState({ active, reason })
  }, [])

  const blockFor = useCallback((seconds, reason) => {
    setBlocked(true, reason)
    window.clearTimeout(blockTimerRef.current)
    blockTimerRef.current = window.setTimeout(() => setBlocked(false, ''), seconds * 1000)
  }, [setBlocked])

  const persistAnswers = useCallback((answerSnapshot, { keepalive = false, silent = false } = {}) => {
    const serialized = answerKey(answerSnapshot, backupAnswersRef.current)
    if (!attemptIdRef.current || serialized === lastSavedRef.current) {
      return saveChainRef.current
    }
    if (!silent) setSaveStatus('保存中…')
    saveChainRef.current = saveChainRef.current
      .catch(() => undefined)
      .then(async () => {
        const latest = answersRef.current
        const backups = backupAnswersRef.current
        const latestSerialized = answerKey(latest, backups)
        if (latestSerialized === lastSavedRef.current) return
        const data = await saveInfoQuizAnswers(
          sessionId,
          {
            attempt_id: attemptIdRef.current,
            revision: revisionRef.current,
            answers: latest,
            backup_answers: backups,
          },
          { keepalive },
        )
        revisionRef.current = data.revision
        lastSavedRef.current = latestSerialized
        if (!silent) setSaveStatus('已保存')
      })
      .catch((err) => {
        if (!silent) setSaveStatus('保存失败')
        if (!silent && err.code === 'attempt_revision_conflict') {
          setError('答案已在另一个页面发生变化，请刷新后继续。')
        }
      })
    return saveChainRef.current
  }, [sessionId])

  /** 交卷前等在途上传落地；失败的不阻塞交卷，按服务端已保存的版本结算。 */
  const waitForHtmlUploads = useCallback(async () => {
    const tasks = Object.values(htmlUploadsRef.current).filter(Boolean)
    if (tasks.length) await Promise.allSettled(tasks)
  }, [])

  const doSubmit = useCallback(async (auto = false) => {
    if (submitting || !attemptIdRef.current) return
    if (!auto) {
      const unanswered = questions.filter((q, index) => (
        !isAnswered(q, answersRef.current[q.id]) && !skipPositions.includes(index + 1)
      ))
      if (unanswered.length > 0 && !window.confirm(`还有 ${unanswered.length} 题未作答，确定提交吗？`)) return
    }

    clearTimeout(saveTimerRef.current)
    setSubmitting(true)
    setError('')
    await hexActionRef.current
    // 先把在途的 HTML 上传等到落地，再交卷：否则刚传的文件会被当成未作答
    await waitForHtmlUploads()
    await persistAnswers(answersRef.current)
    try {
      await submitInfoQuizAttempt(sessionId, {
        attempt_id: attemptIdRef.current,
        revision: revisionRef.current,
        answers: answersRef.current,
        backup_answers: backupAnswersRef.current,
      })
      if (drawnHexId === 'delayed_result') {
        setBlocked(true, '延迟开奖')
        setWrapUp({ left: hexParams.delay || 25 })
        return
      }
      navigate(`/student/quiz-result/${sessionId}`)
    } catch (err) {
      if (err.data?.result_available || err.code === 'attempt_completed') {
        navigate(`/student/quiz-result/${sessionId}`)
        return
      }
      setError('提交失败：' + (err.message || String(err)))
      setSubmitting(false)
      autoSubmittedRef.current = false
    }
  }, [drawnHexId, hexParams.delay, navigate, persistAnswers, questions, sessionId, setBlocked, skipPositions, submitting, waitForHtmlUploads])

  const restoreHexState = useCallback((hex) => {
    const effects = hex?.effects || {}
    const backups = effects.backup_answers || {}
    backupAnswersRef.current = backups
    setBackupAnswers(backups)
    setBackupTarget(null)
    setInteraction(effects.interaction || {})
    setSwapOffer(hex?.swap_offer || null)
    setSwapDraft([])
    setTimeEffect(effects)
    lastStandBoundaryRef.current = hex?.card?.id === 'last_stand'
      ? Date.parse(effects.original_deadline_at) || null : null
    setLastStandActive(false)
    setBetCandidates(hex?.bet_candidates || [])
    setBetDraft([])
    setSkipPositions(effects.skip_positions || [])
    // 「时间静止」：暂停中时记下本地起点，倒计时从这里继续冻住
    const stop = hex?.time_stop || null
    timeStopRef.current = stop
    setTimeStop(stop)
    timeStopPauseStartRef.current = stop?.paused ? Date.now() : 0
  }, [])

  const readClock = useCallback(() => {
    const now = Date.now() + serverOffsetRef.current
    const boundary = lastStandBoundaryRef.current
    const deadline = deadlineRef.current
    const showOriginal = boundary != null && now < boundary
    setLastStandActive(boundary != null && !showOriginal && now < deadline)
    if (!deadline) {
      setTimeLeft(null)
      return null
    }
    // 「时间静止」暂停中：把已暂停的时长叠回截止时刻，倒计时就地冻住；
    // 额度用小钳住，避免暂停到额度耗尽后还在白送时间。
    let pauseBonusMs = 0
    const stop = timeStopRef.current
    if (stop?.paused) {
      const quotaLeftMs = Math.max(0, (stop.quota || 0) - (stop.used || 0)) * 1000
      const elapsedMs = (stop.paused_seconds || 0) * 1000
        + Math.max(0, Date.now() - timeStopPauseStartRef.current)
      pauseBonusMs = Math.min(elapsedMs, quotaLeftMs)
    }
    const remaining = Math.max(
      0, Math.ceil(((showOriginal ? boundary : deadline) + pauseBonusMs - now) / 1000),
    )
    setTimeLeft(remaining)
    return remaining
  }, [])

  const syncClock = useCallback((data) => {
    const serverTime = Date.parse(data.server_time)
    if (Number.isFinite(serverTime)) serverOffsetRef.current = serverTime - Date.now()
    deadlineRef.current = data.deadline_at ? Date.parse(data.deadline_at) : null
    readClock()
  }, [readClock])

  // 「时间静止」：暂停 / 继续。暂停不动 deadline，恢复时由服务端把暂停时长补进截止时刻。
  const toggleTimeStop = useCallback(async () => {
    const current = timeStopRef.current
    if (!current || timeStopBusy) return
    const action = current.paused ? 'resume' : 'pause'
    setTimeStopBusy(true)
    setError('')
    try {
      const data = await toggleInfoQuizHexTimeStop(sessionId, {
        attempt_id: attemptIdRef.current,
        revision: revisionRef.current,
        action,
      })
      const serverTime = Date.parse(data.server_time)
      if (Number.isFinite(serverTime)) serverOffsetRef.current = serverTime - Date.now()
      if (action === 'resume' && data.deadline_at) {
        // 服务端已把暂停时长补进截止时刻，这里不能再叠加本地补偿
        deadlineRef.current = Date.parse(data.deadline_at)
      }
      if (data.hex) {
        restoreHexState(data.hex)
        setHexRedraw(data.hex.redraw || null)
      }
      readClock()
    } catch (err) {
      setError(err?.message || '暂停失败，请重试')
    } finally {
      setTimeStopBusy(false)
    }
  }, [readClock, restoreHexState, sessionId, timeStopBusy])

  // 抽卡：只在「选择注入」之后调用，或刷新页面时发现已注入但还没卡
  const runHexDraw = useCallback(async () => {
    setHexDrawing(true)
    setHexError('')
    try {
      const drawn = await drawInfoQuizHex(sessionId)
      if (drawn?.hex?.card) {
        setHexCard(drawn.hex.card)
        setHexSeq(n => n + 1)
        setHexRedraw(drawn.hex.redraw || null)
        restoreHexState(drawn.hex)
        syncClock(drawn)
        // 「题海无边」抽到即多出几道题，试卷要换成加长后的版本
        if (Array.isArray(drawn.questions)) {
          const fresh = drawn.saved_answers || {}
          answersRef.current = fresh
          lastSavedRef.current = answerKey(fresh, backupAnswersRef.current)
          setAnswers(fresh)
          setQuestions(drawn.questions.map(item => ({ ...item, id: item.item_id })))
        }
      } else {
        setHexError('海克斯抽取失败，本场按普通模式作答')
        setHexReady(true)
      }
    } catch {
      setHexError('海克斯抽取失败，本场按普通模式作答')
      setHexReady(true)
    } finally {
      setHexDrawing(false)
    }
  }, [restoreHexState, sessionId, syncClock])

  // 「错题洗牌」：每 10 秒由 HexEffects 触发一次，冷却/次数都由后端判定
  const requestShuffle = useCallback(async () => {
    if (hexIdRef.current !== 'wrong_shuffle') return
    if (blockActiveRef.current || submittingRef.current) return
    const attemptId = attemptIdRef.current
    if (!attemptId) return
    try {
      const data = await shuffleInfoQuizHex(sessionId, {
        attempt_id: attemptId,
        position: currentPositionRef.current || 1,
      })
      if (!data?.shuffle?.replaced) return
      revisionRef.current = data.revision
      const fresh = data.saved_answers || {}
      answersRef.current = fresh
      lastSavedRef.current = answerKey(fresh, backupAnswersRef.current)
      setAnswers(fresh)
      setQuestions((data.questions || []).map(item => ({ ...item, id: item.item_id })))
      setShuffleNotice(`错题洗牌：第 ${data.shuffle.position} 题被换成了一道新题`)
      window.setTimeout(() => setShuffleNotice(''), 4000)
    } catch {
      // 自动效果失败就当没发生，绝不打断学生答题
    }
  }, [sessionId])

  // 「注入！赌一把！」/「不了，老实答题」——每场只决定一次
  const chooseHexOptIn = async (inject) => {
    if (hexOptBusy) return
    setHexOptBusy(true)
    setHexError('')
    try {
      const res = await optInInfoQuizHex(sessionId, inject)
      setHexChoosing(false)
      const willDraw = inject && res?.hex?.enabled && res?.hex?.opted_in
      if (!willDraw) {
        setHexReady(true)
        return
      }
      await runHexDraw()
    } catch (err) {
      // 已经不算首次作答（例如另一个标签页重做过了），退回普通模式
      if (err?.code === 'hex_first_attempt_only' || err?.code === 'hex_declined') {
        setHexChoosing(false)
        setHexReady(true)
        return
      }
      setHexError(err?.message || '选择失败，请重试')
    } finally {
      setHexOptBusy(false)
    }
  }

  const handleHexAction = (itemIds) => {
    if (hexActionRef.current || submitting || timeLeft === 0 || blockState.active) return
    clearTimeout(saveTimerRef.current)
    setHexBusy(true)
    setError('')
    hexActionRef.current = (async () => {
      try {
        await persistAnswers(answersRef.current)
        if (lastSavedRef.current !== answerKey(answersRef.current, backupAnswersRef.current)) {
          throw new Error('请先成功保存答案，再使用海克斯。')
        }
        const data = await submitHexAction(sessionId, {
          attempt_id: attemptIdRef.current,
          revision: revisionRef.current,
          item_ids: itemIds,
        })
        revisionRef.current = data.revision
        setInteraction(data.hex.effects?.interaction || {})
        if (Array.isArray(data.questions)) {
          const freshAnswers = data.saved_answers || {}
          answersRef.current = freshAnswers
          lastSavedRef.current = answerKey(freshAnswers, backupAnswersRef.current)
          setAnswers(freshAnswers)
          setQuestions(data.questions.map(item => ({ ...item, id: item.item_id })))
          setSwapOffer(data.hex.swap_offer || null)
          setSwapDraft([])
        }
        setBetDraft([])
      } catch (err) {
        setError(err?.message || '海克斯使用失败，请稍后重试')
      } finally {
        hexActionRef.current = null
        setHexBusy(false)
      }
    })()
  }

  const handleSubmit = useCallback((auto = false) => {
    if (submitting || !attemptIdRef.current) return
    if (blockState.active) return

    // 三段提交：必须连点三次
    if (!auto && hexId === 'three_submit') {
      const need = hexParams.clicks || 3
      const next = submitTries + 1
      if (next < need) {
        setSubmitTries(next)
        setPopup({
          type: 'notice',
          title: '三段提交',
          text: `已按 ${next}/${need} 次，还要再点 ${need - next} 次才能提交。`,
        })
        return
      }
    }

    // 反向欧气：先做 5 道算术题
    if (!auto && hexId === 'reverse_luck' && !arithmeticDoneRef.current) {
      setArithmetic({
        list: makeArithmeticQuestions(hexParams.questions || 5),
        index: 0,
        input: '',
        wrong: false,
      })
      return
    }

    doSubmit(auto)
  }, [blockState.active, doSubmit, hexId, hexParams.clicks, hexParams.questions, submitTries, submitting])

  useEffect(() => {
    const raw = localStorage.getItem('user')
    if (raw) {
      try {
        const user = JSON.parse(raw)
        setUsername(user.display_name || user.username || '')
        setGrade(user.grade || '')
        setClassNum(user.class_num || '')
      } catch { /* ignore invalid local display cache */ }
    }

    // 草稿纸与标注按场次持久化，重做时仍在
    try {
      setNote(localStorage.getItem(`hex-note-${sessionId}`) || '')
      setMarks(JSON.parse(localStorage.getItem(`hex-marks-${sessionId}`) || '{}'))
    } catch { /* ignore broken local cache */ }

    let cancelled = false
    setLoading(true)
    setError('')
    startInfoQuizAttempt(sessionId)
      .then((data) => {
        if (cancelled) return
        const normalizedQuestions = (data.questions || []).map(item => ({ ...item, id: item.item_id }))
        const initialAnswers = {}
        normalizedQuestions.forEach(item => {
          if (data.saved_answers?.[item.id]) {
            initialAnswers[item.id] = data.saved_answers[item.id]
          } else if (item.kind === 'order' && item.steps?.length) {
            // 排序题看到的那一列就是答案：不预填的话"没动过"会被判成未作答 0 分
            initialAnswers[item.id] = item.steps.map(step => step.id)
          }
        })
        setQuiz(data.quiz)
        setQuestions(normalizedQuestions)
        setAnswers(initialAnswers)
        answersRef.current = initialAnswers
        revisionRef.current = data.revision || 0
        attemptIdRef.current = data.attempt_id
        setAttemptId(data.attempt_id)
        restoreHexState(data.hex)
        lastSavedRef.current = answerKey(initialAnswers, backupAnswersRef.current)
        syncClock(data)

        // 海克斯：已抽过恢复卡面；首次作答未选则弹选择框；选了注入才抽卡。
        // 重做时后端返回 enabled=false，直接进普通模式。
        if (data.hex?.card) {
          setHexCard(data.hex.card)
          setHexSeq(n => n + 1)
          setHexRedraw(data.hex.redraw || null)
          setHexReady(true)
        } else if (data.hex?.choice_required) {
          setHexChoosing(true)
        } else if (data.hex?.enabled && data.hex?.opted_in) {
          void runHexDraw()
        } else {
          setHexReady(true)
        }
      })
      .catch((err) => {
        if (cancelled) return
        if (err.code === 'attempt_completed' || err.data?.result_available) {
          navigate(`/student/quiz-result/${sessionId}`, { replace: true })
          return
        }
        setError('加载小测失败：' + (err.message || String(err)))
      })
      .finally(() => { if (!cancelled) setLoading(false) })

    setChatContext(null)
    setChatDisabled?.(true, '正式小测作答期间不能使用站内 AI 助手')
    closeChat?.()
    const flushLatestAnswer = () => {
      clearTimeout(saveTimerRef.current)
      void persistAnswers(answersRef.current, { keepalive: true, silent: true })
    }
    const retryPendingAnswer = () => {
      void persistAnswers(answersRef.current)
    }
    window.addEventListener('pagehide', flushLatestAnswer)
    window.addEventListener('online', retryPendingAnswer)
    return () => {
      cancelled = true
      window.removeEventListener('pagehide', flushLatestAnswer)
      window.removeEventListener('online', retryPendingAnswer)
      window.clearTimeout(blockTimerRef.current)
      flushLatestAnswer()
      setChatContext(null)
      setChatDisabled?.(false)
    }
  }, [closeChat, navigate, persistAnswers, restoreHexState, runHexDraw, sessionId, setChatContext, setChatDisabled, syncClock])

  // 鬼画符：拿到卡后决定哪一半题目变繁体
  useEffect(() => {
    if (hexId === 'traditional' && questions.length) {
      patchFx({ traditional: pickTraditionalItems(questions) })
    }
  }, [hexId, questions, patchFx])

  // 延迟开奖倒计时
  useEffect(() => {
    if (!wrapUp) return undefined
    if (wrapUp.left <= 0) {
      navigate(`/student/quiz-result/${sessionId}`, { replace: true })
      return undefined
    }
    const timer = window.setTimeout(() => setWrapUp({ left: wrapUp.left - 1 }), 1000)
    return () => window.clearTimeout(timer)
  }, [wrapUp, navigate, sessionId])

  useEffect(() => {
    if (!deadlineRef.current) return undefined
    const updateClock = () => {
      const remaining = readClock()
      if (remaining === 0 && !autoSubmittedRef.current) {
        autoSubmittedRef.current = true
        doSubmit(true)
      }
    }
    updateClock()
    const timer = window.setInterval(updateClock, 1000)
    return () => window.clearInterval(timer)
  }, [attemptId, doSubmit, readClock])

  const toggleSkip = useCallback(async (position) => {
    if (skipBusy || blockState.active) return
    const isSkipped = skipPositions.includes(position)
    setSkipBusy(true)
    try {
      const data = isSkipped
        ? await clearInfoQuizHexSkip(sessionId)
        : await skipInfoQuizHexQuestion(sessionId, position)
      setSkipPositions(data?.skip_positions || [])
    } catch (err) {
      setPopup({ title: '设置保护失败', body: err?.message || '请稍后再试' })
    } finally {
      setSkipBusy(false)
    }
  }, [blockState.active, sessionId, skipBusy, skipPositions])

  const goTo = useCallback((index) => {
    if (blockState.active) return
    setCurrentIdx(index)
    if (hexId === 'buffering') {
      blockFor(hexParams.cooldown || 5, BUFFER_HINT)
    }
  }, [blockState.active, blockFor, hexId, hexParams.cooldown])

  const acceptHex = () => {
    setHexReady(true)
    if (drawnHexId === 'buffering') {
      blockFor(hexParams.cooldown || 5, BUFFER_HINT)
    }
  }

  // 花积分刷新海克斯：余额不足时按钮本身是禁用的，这里再兜一层防连点
  const redrawHex = async () => {
    if (!hexRedraw?.available || hexRedrawing) return
    setHexRedrawing(true)
    setHexError('')
    try {
      const drawn = await drawInfoQuizHex(sessionId, { refresh: true })
      if (drawn?.hex?.card) {
        setHexCard(drawn.hex.card)
        setHexSeq(n => n + 1)
        setHexRedraw(drawn.hex.redraw || null)
        restoreHexState(drawn.hex)
        syncClock(drawn)
        // 换掉「题海无边」时后端会把追加的题撤掉，题面要跟着回滚，
        // 否则卡面换成小字诅咒、卷子还挂着 15 题
        if (Array.isArray(drawn.questions)) {
          const fresh = drawn.saved_answers || {}
          answersRef.current = fresh
          lastSavedRef.current = answerKey(fresh, backupAnswersRef.current)
          setAnswers(fresh)
          setQuestions(drawn.questions.map(item => ({ ...item, id: item.item_id })))
        }
      }
    } catch (err) {
      setHexError(err?.message || '刷新失败，请稍后再试')
    } finally {
      setHexRedrawing(false)
    }
  }

  const scheduleAnswerSave = (next) => {
    setSaveStatus('待保存')
    clearTimeout(saveTimerRef.current)
    saveTimerRef.current = window.setTimeout(() => persistAnswers(next), SAVE_DELAY_MS)
  }

  const updateBackup = (questionId, option) => {
    const next = { ...backupAnswersRef.current }
    if (option) next[questionId] = option
    else delete next[questionId]
    backupAnswersRef.current = next
    setBackupAnswers(next)
    setBackupTarget(null)
    scheduleAnswerSave(answersRef.current)
  }

  // 「手滑」：点选项时按钮先躲开一次。用 pointerdown 而不是 hover，
  // 机房平板没有鼠标悬停，触摸也走 pointer 事件。
  const maybeSlip = (event, letter) => {
    if (hexId !== 'slip' || slipDodges <= 0) return false
    if (nowMs() < slipLockRef.current) return false
    event.preventDefault()
    event.stopPropagation()
    slipLockRef.current = nowMs() + 450
    slipDodgeRef.current = letter
    setSlipSpots({ [letter]: slipShift() })
    setSlipDodges(count => Math.max(0, count - 1))
    setSlipHint(slipDodges > 1 ? `手滑了！这题还能躲 ${slipDodges - 1} 次` : '手滑了！这题不躲了')
    window.setTimeout(() => setSlipSpots({}), 620)
    window.setTimeout(() => setSlipHint(''), 1600)
    return true
  }

  // pointerdown 被取消后浏览器仍可能补一个 click，这里把它吃掉，避免误选
  const consumeSlipDodge = (letter) => {
    if (slipDodgeRef.current !== letter) return false
    slipDodgeRef.current = ''
    return true
  }

  // 「长按解锁」：选项要按住 3 秒才生效。按住时显示进度条，
  // 松手/移出即取消；键盘（click 的 detail 为 0）直接放行。
  const holdMs = Number(hexCard?.params?.hold_ms) || 3000
  const startHold = (itemId, letter) => {
    if (hexId !== 'hold_unlock') return
    const key = `${itemId}:${letter}`
    window.clearTimeout(holdTimerRef.current)
    setHoldKey(key)
    holdTimerRef.current = window.setTimeout(() => {
      holdUnlockedRef.current = key
      setHoldKey(null)
      handleSelect(itemId, letter)
    }, holdMs)
  }
  const cancelHold = () => {
    if (hexId !== 'hold_unlock') return
    window.clearTimeout(holdTimerRef.current)
    holdTimerRef.current = null
    setHoldKey(null)
  }
  // 长按已经提交过的那一下 click 要吃掉，否则等于连选两次
  const consumeHoldClick = (itemId, letter, detail) => {
    if (hexId !== 'hold_unlock') return false
    if (detail === 0) return false // 键盘：直接按一下就算数
    const key = `${itemId}:${letter}`
    if (holdUnlockedRef.current === key) {
      holdUnlockedRef.current = null
      return true
    }
    return true // 没按满 3 秒的短按一律不算
  }

  const handleSelect = (questionId, option) => {
    if (submitting || timeLeft === 0 || blockState.active || hexActionRef.current) return
    if (hexId === 'double_insurance' && backupTarget === questionId) {
      if (answersRef.current[questionId] !== option) updateBackup(questionId, option)
      return
    }
    const next = { ...answersRef.current, [questionId]: option }
    answersRef.current = next
    setAnswers(next)
    if (backupAnswersRef.current[questionId] === option) updateBackup(questionId, null)
    else scheduleAnswerSave(next)
    if (hexId === 'core_bet') setBetDraft(prev => prev.filter(id => id !== questionId))

    // 即时触发的海克斯
    const current = questions.find(item => item.id === questionId)
    if (hexId === 'drift' && current) {
      patchFx(prev => ({
        drift: { ...prev.drift, [questionId]: shuffleOptions(current.options) },
      }))
    }
    if (hexId === 'freeze') {
      blockFor(hexParams.freeze_seconds || 2, '冰封千里')
    }
    if (hexId === 'soup') {
      setPopup({
        type: 'notice',
        title: '毒鸡汤',
        text: pickSoupLine(),
      })
    }
  }

  /**
   * HTML 编程题上传。
   *
   * 上传和普通答案保存是两条独立通道：这里不调用 scheduleAnswerSave，
   * 服务端会把摘要并进 answers_json，前端只需要把公开摘要存回本地。
   * 上传中不阻塞其它题作答，但交卷会等所有在途上传落地。
   */
  const handleHtmlUpload = useCallback(async (item, file) => {
    const attempt = attemptIdRef.current
    if (!attempt || !item || submitting) return
    const itemKey = item.id
    const saved = answersRef.current[itemKey]
    const expectedVersion = Number(saved?.file_version || 0)

    setHtmlUploads(prev => ({ ...prev, [itemKey]: { status: 'uploading', error: '' } }))
    const task = (async () => {
      try {
        const data = await uploadInfoQuizHtmlFile(sessionId, itemKey, {
          attemptId: attempt,
          expectedVersion,
          file,
        })
        const nextFile = {
          filename: data.file?.filename || file.name,
          file_version: data.file?.version || expectedVersion + 1,
          saved_at: data.file?.saved_at || new Date().toISOString(),
        }
        const nextAnswers = { ...answersRef.current, [itemKey]: nextFile }
        answersRef.current = nextAnswers
        setAnswers(nextAnswers)
        // 服务端已确认，摘要就是最新状态，不需要再走一次答案保存
        lastSavedRef.current = answerKey(nextAnswers, backupAnswersRef.current)
        setHtmlUploads(prev => ({ ...prev, [itemKey]: { status: 'saved', error: '' } }))
      } catch (err) {
        if (err?.code === 'file_version_conflict') {
          // 版本被别人（另一个标签页）顶掉了：重新拉一次作答，把最新版本取回来
          try {
            const fresh = await startInfoQuizAttempt(sessionId)
            if (fresh?.saved_answers) {
              const merged = { ...answersRef.current, ...fresh.saved_answers }
              answersRef.current = merged
              setAnswers(merged)
              revisionRef.current = fresh.revision ?? revisionRef.current
            }
          } catch { /* 拉取失败就只提示重试，不影响已保存的版本 */ }
        }
        setHtmlUploads(prev => ({
          ...prev,
          [itemKey]: { status: 'error', error: err?.message || '上传失败，请重试' },
        }))
      }
    })()
    htmlUploadsRef.current[itemKey] = task
    try {
      await task
    } finally {
      if (htmlUploadsRef.current[itemKey] === task) delete htmlUploadsRef.current[itemKey]
    }
  }, [sessionId, submitting])

  /** 下载模板或备用素材包，直接用 Blob 触发保存，不新开标签页。 */
  const handleMaterialDownload = useCallback(async (item, asset) => {
    try {
      const blob = await fetchInfoQuizHtmlMaterial(
        sessionId, item.id, asset, attemptIdRef.current,
      )
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = asset === 'zip'
        ? (item.template_name || 'assets').replace(/\.html?$/i, '') + '-素材.zip'
        : (item.template_name || 'template.html')
      document.body.appendChild(link)
      link.click()
      link.remove()
      // 立刻撤销会让部分浏览器下载中断，延后释放
      window.setTimeout(() => URL.revokeObjectURL(url), 10000)
    } catch (err) {
      setError(err?.message || '下载材料失败，请让老师确认题目配置')
    }
  }, [sessionId])

  // 操作题（连线 / 匹配 / 排序）：整题的答案是对象或数组，清空等于「未作答」
  const handleOperationChange = (questionId, next) => {
    if (submitting || timeLeft === 0 || blockState.active || hexActionRef.current) return
    const nextAnswers = { ...answersRef.current }
    const isEmptyObject = next && typeof next === 'object' && !Array.isArray(next)
      && Object.keys(next).length === 0
    if (!next || isEmptyObject || (Array.isArray(next) && next.length === 0)) {
      delete nextAnswers[questionId]
    } else {
      nextAnswers[questionId] = next
    }
    answersRef.current = nextAnswers
    setAnswers(nextAnswers)
    scheduleAnswerSave(nextAnswers)
  }

  const checkArithmetic = () => {
    if (!arithmetic) return
    const current = arithmetic.list[arithmetic.index]
    const value = Number(arithmetic.input)
    if (!Number.isFinite(value) || value !== current.answer) {
      setArithmetic({ ...arithmetic, input: '', wrong: true })
      return
    }
    const nextIndex = arithmetic.index + 1
    if (nextIndex >= arithmetic.list.length) {
      arithmeticDoneRef.current = true
      setArithmetic(null)
      doSubmit(false)
      return
    }
    setArithmetic({ ...arithmetic, index: nextIndex, input: '', wrong: false })
  }

  const toggleMark = (questionId) => {
    const next = { ...marks, [questionId]: !marks[questionId] }
    setMarks(next)
    try {
      localStorage.setItem(`hex-marks-${sessionId}`, JSON.stringify(next))
    } catch { /* 忽略存储失败 */ }
  }

  const handleNote = (value) => {
    setNote(value)
    try {
      localStorage.setItem(`hex-note-${sessionId}`, value)
    } catch { /* 忽略存储失败 */ }
  }

  const formatTime = (seconds) => {
    const value = Math.max(0, seconds || 0)
    return `${Math.floor(value / 60)}:${String(value % 60).padStart(2, '0')}`
  }

  if (loading) {
    return <div className="page-bg"><Navbar username={username} grade={grade} class_num={classNum} /><div className="loading-state" style={{ marginTop: 80 }}><Loader size={40} className="spin" /><p>加载小测中...</p></div></div>
  }

  if (error && !quiz) {
    return <div className="page-bg"><Navbar username={username} grade={grade} class_num={classNum} /><div style={{ textAlign: 'center', marginTop: 80, padding: 40 }}><p style={{ color: '#e53e3e' }}>{error}</p><Link to="/student/dashboard?course=info" className="btn btn-secondary">返回主页</Link></div></div>
  }

  // 一页 = 一个场景包里的全部小题（快照保证同场景相邻），散题一题一页
  const pages = buildPages(questions)
  const pageIndex = Math.min(currentIdx, Math.max(0, pages.length - 1))
  const pageItems = pages[pageIndex]?.items || []
  const q = pageItems[0]
  const meta = hexCard ? rarityMeta(hexCard.rarity) : null
  const dimOpacity = Math.min(0.72, (100 - (fx.brightness || 100)) / 100)
  const pageTransform = `rotate(${fx.rotate || 0}deg) scaleX(${fx.mirror ? -1 : 1})`

  const optionsOf = (item) => {
    if (!item) return []
    const drifted = fx.drift[item.id]
    if (drifted) return drifted
    const options = item.options || {}
    const letters = Object.keys(options)
    if (letters.length) return letters.map(letter => ({ letter, text: options[letter] }))
    return ['A', 'B', 'C', 'D'].map(letter => ({ letter, text: item.options?.[letter] }))
  }
  // 鬼画符只作用在「这一题要不要变繁体」上，题干和选项必须同时转，
  // 否则学生只看到题干里零星两三个字变形，选项全是简体，等于没抽到卡。
  const traditionalOn = (item) => Boolean(item && fx.traditional[item.id])
  const textOf = (item) => (traditionalOn(item) ? toTraditional(item.text) : item?.text)
  const optionTextOf = (item, text) => (traditionalOn(item) ? toTraditional(text) : text)
  const reviewPage = interaction.review?.item_id
    ? pageIndexOf(pages, interaction.review.item_id)
    : -1
  const spotPage = interaction.spot_check?.item_id
    ? pageIndexOf(pages, interaction.spot_check.item_id)
    : -1
  const choosingBackup = hexId === 'double_insurance' && q?.id === backupTarget
  const hexActionsDisabled = submitting || timeLeft === 0 || blockState.active || hexBusy
  const showingHexOverlay = !hexReady && (hexChoosing || hexDrawing || Boolean(hexCard))
  const choiceAnswered = answeredCount(questions, answers)
  // 场景说明只挂在组首题上，跳到组内其它小题时从组首补一份
  const scenarioIntro = q?.scenario
    ? (q.scenario.intro || (
      questions.find(item => item.scenario?.id === q.scenario.id && item.scenario.intro)?.scenario.intro || ''
    ))
    : ''
  const wideLayout = pageItems.some(item => !isChoiceKind(item))
  const pagePoints = pageItems.reduce((sum, item) => sum + (Number(item.score) || 0), 0)
  const pageKindSummary = pageItems.length > 1
    ? pageItems.map(item => KIND_LABEL[item.kind] || '操作题').join(' + ')
    : (KIND_LABEL[q?.kind] || '操作题')

  return (
    <div className="page-bg" style={{ '--bg-gradient': 'linear-gradient(135deg, #11998e 0%, #38ef7d 100%)' }}>
      {!showingHexOverlay && <Navbar username={username} grade={grade} class_num={classNum} />}
      {/* 昼夜交替：原先只在 <main> 上挂 brightness 滤镜，导航栏和页面背景在 main 之外，
          所以学生只看到答题区变黑。改成整屏遮罩，全页一起暗下去。 */}
      {fx.nightMode && <div className="hex-night-veil" aria-hidden="true" />}

      {showingHexOverlay && hexChoosing && (
        <HexOptInDialog
          busy={hexOptBusy}
          error={hexError}
          onChoose={chooseHexOptIn}
        />
      )}

      {showingHexOverlay && !hexChoosing && (
        <HexDrawOverlay
          drawing={hexDrawing}
          card={hexCard}
          error={hexError}
          redraw={hexRedraw}
          revealKey={hexSeq}
          onAccept={acceptHex}
          onRedraw={redrawHex}
          redrawing={hexRedrawing}
        />
      )}

      {hexReady && hexCard && (
        <HexEffects
          card={hexCard}
          ctx={{
            questions,
            answersRef,
            currentIdx,
            pageItems,
            pageCount: pages.length,
            patchFx,
            setBlocked,
            jumpToFirst: () => setCurrentIdx(0),
            requestShuffle,
          }}
        />
      )}

      {/* 视觉类遮罩 */}
      {fx.blackout && <div className="hex-veil hex-veil-black" aria-hidden="true" />}

      {(slipHint || shuffleNotice) && (
        <div className="hex-toast" role="status" aria-live="polite">
          {slipHint || shuffleNotice}
        </div>
      )}
      {hexId === 'low_battery' && <div className="hex-dim" style={{ opacity: dimOpacity }} aria-hidden="true" />}
      {blockState.active && hexId !== 'delayed_result' && (
        <div className={`hex-veil ${hexId === 'buffering' ? 'hex-veil-buffer' : 'hex-veil-frost'}`}>
          {hexId === 'buffering' && <div className="hex-spinner" style={{ borderTopColor: '#11998e', borderColor: 'rgba(17,153,142,0.2)' }} />}
          <p className="hex-veil-text">{blockState.reason || '请稍候'}</p>
        </div>
      )}
      {wrapUp && (
        <div className="hex-veil hex-veil-frost">
          <p className="hex-veil-text">延迟开奖：{wrapUp.left} 秒后显示成绩</p>
        </div>
      )}

      {popup && (
        <div className="hex-popup-mask" role="dialog" aria-modal="true">
          <div className="hex-popup">
            <h4>{popup.title}</h4>
            <p>{popup.text}</p>
            <div className="hex-popup-actions">
              <button type="button" className="primary" onClick={() => setPopup(null)}>确定</button>
            </div>
          </div>
        </div>
      )}

      {arithmetic && (
        <div className="hex-popup-mask" role="dialog" aria-modal="true">
          <div className="hex-popup">
            <h4>反向欧气 · 第 {arithmetic.index + 1}/{arithmetic.list.length} 题</h4>
            <p>算出结果才能提交：<strong>{arithmetic.list[arithmetic.index].text} = ?</strong></p>
            <input
              type="number"
              value={arithmetic.input}
              autoFocus
              onChange={e => setArithmetic({ ...arithmetic, input: e.target.value, wrong: false })}
              onKeyDown={e => { if (e.key === 'Enter') checkArithmetic() }}
            />
            {arithmetic.wrong && <p style={{ color: '#c53030', fontSize: 12, marginTop: -6 }}>答案不对，再算一次</p>}
            <div className="hex-popup-actions">
              <button type="button" className="primary" onClick={checkArithmetic}>提交答案</button>
            </div>
          </div>
        </div>
      )}

      <main
        className="main-content"
        inert={!hexReady}
        style={{
          maxWidth: wideLayout ? 880 : 720,
          transform: pageTransform,
          transition: 'transform 0.6s ease',
          filter: fx.neon ? 'saturate(1.4) hue-rotate(16deg)' : undefined,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24, padding: '16px 20px', background: '#fff', borderRadius: 12, boxShadow: '0 2px 8px rgba(0,0,0,0.08)' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '1.1rem' }}>{quiz?.title}</h2>
            {/* 「进度迷雾」连「共几题」也不给：知道总题数就能反推还剩几题 */}
            <p style={{ margin: '4px 0 0', color: '#666', fontSize: '0.85rem' }}>
              {hexId === 'progress_fog'
                ? (quiz?.time_limit ? `${quiz.time_limit}分钟` : '不限时')
                : `${quiz?.num_questions} 题 · ${quiz?.time_limit ? `${quiz.time_limit}分钟` : '不限时'}`}
            </p>
            {saveStatus && <p aria-live="polite" style={{ margin: '4px 0 0', color: saveStatus === '保存失败' ? '#e53e3e' : '#777', fontSize: '0.78rem' }}>{saveStatus}</p>}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {hexReady && hexCard && meta && (
              <HexCardDetails card={hexCard} meta={meta} params={timeEffect.params || {}} />
            )}
            {hexId === 'time_stop' && timeStop && (
              <button
                type="button"
                className={`hex-time-stop${timeStop.paused ? ' is-paused' : ''}`}
                onClick={toggleTimeStop}
                disabled={timeStopBusy || (!timeStop.paused && (timeStop.remaining || 0) <= 0)}
                title="时间静止：暂停后倒计时不走，累计可用 2 分钟"
              >
                {timeStop.paused ? <Play size={15} /> : <Pause size={15} />}
                {timeStop.paused ? '继续计时' : '暂停计时'}
                <span className="hex-time-stop-quota">{timeStop.remaining}s</span>
              </button>
            )}
            {hexReady && timeLeft !== null && <div style={{ fontSize: '1.4rem', fontWeight: 700, color: timeLeft < 60 ? '#e53e3e' : '#11998e', fontVariantNumeric: 'tabular-nums' }}><Clock size={18} style={{ verticalAlign: 'middle', marginRight: 6 }} />{formatTime(Math.max(0, timeLeft + (fx.timeGhost || 0)))}</div>}
          </div>
        </div>

        {hexId === 'time_expansion' && timeEffect.extra_seconds > 0 && (
          <p className="hex-quiz-info">时间扩容已增加 {timeEffect.extra_seconds} 秒。</p>
        )}
        {hexId === 'last_stand' && timeEffect.extra_seconds > 0 && (
          <p className="hex-quiz-info" role="status">
            {lastStandActive ? '最后一搏已触发，当前为续时倒计时。' : '倒计时归零时自动续 90 秒。'}
          </p>
        )}
        {hexId === 'time_stop' && timeStop?.paused && (
          <p className="hex-quiz-info hex-quiz-info-paused" role="status">
            时间已静止，倒计时不走。累计还可暂停 {timeStop.remaining} 秒。
          </p>
        )}
        {hexId === 'easy_shuffle' && !interaction.replaced_positions?.length && swapOffer && (
          <p className="hex-quiz-info hex-quiz-info-warn" role="status">
            {choiceAnswered > 0
              ? '基础洗牌只能在答第一题之前使用。本场已经开始作答，这张卡不再生效。'
              : `先选题：在任意一道易题下方点「选本题换题」（最多 ${swapOffer.max_count} 道），再点「确认换题」。答完第一题之后就不能再换了。`}
          </p>
        )}
        {hexId === 'self_improvement' && timeEffect.target_raw_score != null && (
          <p className="hex-quiz-info">
            重做专属 · 本次原始分达到 {timeEffect.target_raw_score}，额外获得 200 积分。
          </p>
        )}

        {error && <div role="alert" style={{ color: '#c53030', background: '#fff5f5', padding: 12, borderRadius: 8, marginBottom: 16 }}>{error}</div>}

        <div style={{ marginBottom: 24 }}>
          {/* 「进度迷雾」：连「第几页 / 共几页 / 已答几题」一起藏掉，
              否则学生只要读这行文字就绕过了整张卡，进度条骗人也没意义 */}
          {hexId !== 'progress_fog' && (
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', color: '#666', marginBottom: 6 }}>
              <span>
                第 {pageIndex + 1} / {pages.length} 页
                {pageItems.length > 1 ? ` · 本页 ${pageItems.length} 小题` : ''}
              </span>
              <span>{choiceAnswered} / {questions.length} 已答</span>
            </div>
          )}
          <div style={{ height: 6, background: hexId === 'energy_bar' ? '#f4ead2' : '#e0e0e0', borderRadius: 3, overflow: 'hidden' }}>
            <div
              className={hexId === 'energy_bar' ? 'hex-progress-fill hex-energy-fill' : 'hex-progress-fill'}
              style={{
                height: '100%',
                width: `${hexId === 'progress_fog'
                  ? (fx.fakeProgress ?? 30)
                  : (pages.length ? ((pageIndex + 1) / pages.length) * 100 : 0)}%`,
                background: hexId === 'energy_bar'
                  ? 'linear-gradient(90deg, #e8a11b, #ffd76e, #f7c14b)'
                  : 'linear-gradient(90deg, #11998e, #38ef7d)',
                borderRadius: 3,
                transition: 'width 0.4s ease',
              }}
            />
          </div>
        </div>

        {pageItems.length > 0 && <div style={{ background: '#fff', borderRadius: 12, padding: 24, boxShadow: '0 2px 12px rgba(0,0,0,0.08)', marginBottom: 16 }}>
          {q.scenario && (
            <ScenarioBanner
              scenario={q.scenario}
              intro={scenarioIntro}
              kindLabel={pageKindSummary}
              points={pagePoints}
              whole={pageItems.length >= (q.scenario.question_count || pageItems.length)}
            />
          )}
          {pageItems.map((item, subIndex) => {
            const options = optionsOf(item)
            const excludedOptions = interaction.excluded_options?.[item.id] || []
            const fontSize = fx.fontSize[item.id] || null
            // 「语感提示」：每题里最长的那个选项挂一枚趣味标记，与正确答案无关
            const longestOption = hexId === 'gut_feeling' && options.length
              ? options.reduce((best, cur) => (
                String(cur.text || '').length > String(best.text || '').length ? cur : best
              ), options[0]).letter
              : null
            return (
              <div
                key={item.id}
                style={subIndex > 0 ? { borderTop: '1px dashed #e2e8f0', marginTop: 22, paddingTop: 18 } : undefined}
              >
                {!item.scenario && !isChoiceKind(item) && (
                  <p className="op-tag-row">{KIND_LABEL[item.kind] || '操作题'}{item.score ? ` · ${item.score} 分` : ''}</p>
                )}
                {pageItems.length > 1 && (
                  <p className="op-sub-label">
                    {/* 「进度迷雾」时把「第 N 小题」这个序号去掉，题型与分值保留 */}
                    {hexId === 'progress_fog' ? '' : `第 ${subIndex + 1} 小题 · `}{KIND_LABEL[item.kind] || '操作题'}
                    {item.score ? ` · ${item.score} 分` : ''}
                  </p>
                )}
                <div className="question-media-compact" style={{ position: 'relative', fontSize: fontSize ? `${fontSize}px` : '0.95rem', color: '#333', lineHeight: 1.7, marginBottom: 20, fontFamily: fx.font || undefined }}>
                  {hexId !== 'progress_fog' && <span style={{
                    fontWeight: 700,
                    marginRight: 8,
                    color: hexId === 'gold_numbers' ? '#8a5c0d' : '#11998e',
                    ...(hexId === 'gold_numbers'
                      ? {
                        padding: '0 6px',
                        borderRadius: 6,
                        border: '1.5px solid #e0a63a',
                        background: 'linear-gradient(180deg, #fffaee, #fbedcb)',
                        boxShadow: '0 1px 3px rgba(200,140,20,0.28)',
                      }
                      : null),
                  }}>Q{item.position || subIndex + 1}.</span>}
                  <RichQuestionText value={textOf(item) || ''} inline zoomImages />
                  {hexId === 'ink_blot' && fx.ink && (
                    <span
                      className="hex-ink"
                      aria-hidden="true"
                      style={{
                        left: `${fx.ink.left}%`,
                        top: `${fx.ink.top}%`,
                        width: `${fx.ink.width}%`,
                        animationDuration: `${hexParams.hold_ms || 5000}ms`,
                      }}
                    />
                  )}
                  {hexId === 'core_bet' && betCandidates.includes(item.id) && <span className="hex-tag">中 / 难题</span>}
                  {hexId === 'mark_doubt' && (
                    <button
                      type="button"
                      onClick={() => toggleMark(item.id)}
                      style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 0, marginLeft: 8, verticalAlign: 'middle' }}
                      aria-label={marks[item.id] ? '取消标注' : '标注疑问'}
                      title={marks[item.id] ? '取消标注' : '标注疑问'}
                    >
                      <Star size={15} fill={marks[item.id] ? '#e8b923' : 'none'} color={marks[item.id] ? '#e8b923' : '#aaa'} />
                    </button>
                  )}
                </div>
                {isChoiceKind(item) ? (
                  <div style={{ position: 'relative', display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {hexId === 'option_echo' && fx.echo && (
                      <div
                        className="hex-echo-layer"
                        aria-hidden="true"
                        style={{ '--hex-echo-hold': `${hexParams.hold_ms || 3000}ms` }}
                      >
                        {fx.echo.rows
                          .flatMap(row => row.texts)
                          .map((entry, echoIndex) => (
                            <div key={echoIndex} className="hex-echo-row">{entry.text}</div>
                          ))}
                      </div>
                    )}
                    {options.map(({ letter: opt, text }) => {
                      const selected = answers[item.id] === opt
                      const backup = backupAnswers[item.id] === opt
                      const excluded = excludedOptions.includes(opt)
                      const optionKey = `${item.id}:${opt}`
                      const holding = hexId === 'hold_unlock' && holdKey === optionKey
                      const shedHere = hexId === 'text_shed' && fx.shed
                        && fx.shed.itemId === item.id && fx.shed.letter === opt
                      return (
                        <button
                          key={opt}
                          type="button"
                          disabled={hexActionsDisabled || excluded || (choosingBackup && selected)}
                          aria-pressed={choosingBackup ? backup : selected}
                          onPointerDown={event => {
                            if (maybeSlip(event, opt)) return
                            startHold(item.id, opt)
                          }}
                          onPointerUp={cancelHold}
                          onPointerLeave={cancelHold}
                          onPointerCancel={cancelHold}
                          onKeyDown={event => {
                            if (hexId === 'hold_unlock' && (event.key === 'Enter' || event.key === ' ')) {
                              event.preventDefault()
                              handleSelect(item.id, opt)
                            }
                          }}
                          onClick={(event) => {
                            // 手滑躲开的那一下不能算选中
                            if (consumeSlipDodge(opt)) return
                            if (consumeHoldClick(item.id, opt, event.detail)) return
                            handleSelect(item.id, opt)
                          }}
                          style={{ position: 'relative', display: 'flex', alignItems: 'flex-start', gap: 12, padding: '12px 16px', borderRadius: 8, border: selected ? '2px solid #11998e' : backup ? '2px solid #8d5cc8' : '2px solid #e0e0e0', background: selected ? '#e8f8f5' : backup ? '#f5ecff' : '#fff', cursor: excluded ? 'not-allowed' : 'pointer', textAlign: 'left', fontSize: '0.9rem', color: '#333', opacity: excluded ? 0.52 : 1, transform: slipSpots[opt] ? `translate(${slipSpots[opt].x}px, ${slipSpots[opt].y}px)` : undefined, transition: 'transform 140ms cubic-bezier(0.2, 0.9, 0.3, 1.2)', willChange: hexId === 'slip' ? 'transform' : undefined }}
                        >
                          <span style={{ width: 26, height: 26, borderRadius: '50%', background: selected ? '#11998e' : '#e0e0e0', color: selected ? '#fff' : '#666', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, flexShrink: 0 }}>{opt}</span>
                          <span className="hex-option-text">
                            {shedHere ? splitChars(optionTextOf(item, text)).map((char, charIndex, chars) => (
                              <span
                                key={charIndex}
                                className="hex-shed-char"
                                style={{
                                  transitionDelay: `${(fx.shed.hidden ? charIndex : chars.length - 1 - charIndex) * 35}ms`,
                                  ...(fx.shed.hidden
                                    ? { opacity: 0, transform: 'translateY(7px)', filter: 'blur(2px)' }
                                    : null),
                                }}
                              >{char}</span>
                            )) : optionTextOf(item, text)}
                          </span>
                          {holding && (
                            <span
                              className="hex-hold-ring"
                              aria-hidden="true"
                              style={{ animationDuration: `${holdMs}ms` }}
                            />
                          )}
                          {hexId === 'gut_feeling' && opt === longestOption && (
                            <span className="hex-option-label hex-gut-tag" title="与正确答案无关">语感标</span>
                          )}
                          {excluded && <span className="hex-option-label">已排除</span>}
                          {hexId === 'double_insurance' && (selected || backup) && (
                            <span className="hex-option-label">{selected ? '主选' : '备选'}</span>
                          )}
                        </button>
                      )
                    })}
                  </div>
                ) : item.kind === 'html_programming' ? (
                  <HtmlProgrammingQuestion
                    item={item}
                    value={answers[item.id]}
                    uploading={htmlUploads[item.id]?.status === 'uploading'}
                    error={htmlUploads[item.id]?.error || ''}
                    disabled={hexActionsDisabled || submitting}
                    onUpload={(file) => handleHtmlUpload(item, file)}
                    onDownload={(asset) => handleMaterialDownload(item, asset)}
                  />
                ) : (
                  <OperationAnswer
                    item={item}
                    value={answers[item.id]}
                    onChange={(next) => handleOperationChange(item.id, next)}
                    disabled={hexActionsDisabled}
                  />
                )}
                {hexId === 'hold_unlock' && isChoiceKind(item) && (
                  <p className="hex-hold-tip">长按选项 {Math.round(holdMs / 1000)} 秒才会选中，松手即取消</p>
                )}
              </div>
            )
          })}
        </div>}

        <QuizHexActions
          cardId={hexId}
          question={q}
          answer={answers[q?.id]}
          backups={backupAnswers}
          choosingBackup={choosingBackup}
          onChooseBackup={() => setBackupTarget(choosingBackup ? null : q.id)}
          onClearBackup={() => updateBackup(q.id, null)}
          betCandidates={betCandidates}
          betDraft={betDraft}
          onToggleBet={() => setBetDraft(prev => prev.includes(q.id) ? prev.filter(id => id !== q.id) : [...prev, q.id])}
          interaction={interaction}
          onUse={handleHexAction}
          reviewPosition={reviewPage + 1}
          spotPosition={spotPage + 1}
          goToQuestion={() => goTo(reviewPage)}
          disabled={hexActionsDisabled}
          hasAnswered={Object.keys(answers).length > 0}
          swapOffer={swapOffer}
          swapDraft={swapDraft}
          onToggleSwap={() => setSwapDraft(prev => prev.includes(q.id) ? prev.filter(id => id !== q.id) : [...prev, q.id])}
        />

        {hexId === 'skip_one' && q && (() => {
          const position = q.position || pageIndex + 1
          const isSkipped = skipPositions.includes(position)
          const otherSkipped = skipPositions.length > 0 && !isSkipped
          return (
            <div style={{
              display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
              marginBottom: 14, padding: '10px 14px', borderRadius: 10,
              background: isSkipped ? '#e8f8f5' : '#f7f8fb',
              border: `1.5px solid ${isSkipped ? '#11998e' : '#e6e8ef'}`,
            }}>
              <span style={{ fontSize: 13, color: '#4a5160' }}>
                {isSkipped
                  ? `第 ${position} 题已保护，交卷时按答对计分。`
                  : otherSkipped
                    ? `已保护第 ${skipPositions[0]} 题，要改为保护本题吗？`
                    : '「跳过一题」可指定一道题按答对计分，整卷仍按 100 分结算。'}
              </span>
              <button
                type="button"
                className={isSkipped ? 'btn btn-secondary' : 'btn btn-primary'}
                style={{ flex: '0 0 auto', width: 'auto', whiteSpace: 'nowrap', marginLeft: 'auto', fontSize: 13, padding: '5px 12px' }}
                disabled={skipBusy || blockState.active || submitting || timeLeft === 0}
                onClick={() => toggleSkip(position)}
              >
                {skipBusy ? '处理中…' : isSkipped ? '取消保护' : `保护第 ${position} 题`}
              </button>
            </div>
          )
        })()}

        {/* 两侧按钮必须 flex:none + nowrap，否则 .btn-primary 的 width:100% 会把「上一题」压成竖排 */}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center' }}>
          <button
            className="btn btn-secondary"
            style={{ flex: '0 0 auto', width: 'auto', whiteSpace: 'nowrap', padding: '10px 14px' }}
            onClick={() => goTo(Math.max(0, pageIndex - 1))}
            disabled={pageIndex === 0 || blockState.active}
          ><ChevronLeft size={18} /> 上一题</button>
          {/* 「进度迷雾」把整个题号栏藏掉：数字、共几题、已答标记、同场景合并号全部不显示。
              导航只剩「上一题 / 下一题」，这是这张卡真正的代价。 */}
          {hexId !== 'progress_fog' && (
          <div style={{ flex: '1 1 auto', minWidth: 0, display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'center' }}>
            {pages.map((page, index) => {
              const first = page.items[0]
              const doneCount = page.items.filter(item => isAnswered(item, answers[item.id])).length
              const allDone = doneCount === page.items.length
              const partial = doneCount > 0 && !allDone
              const marker = skipPositions.includes(first.position) ? '已保护'
                : backupAnswers[first.id] ? '已保险'
                  : interaction.picked_item_ids?.includes(first.id) ? '已押注'
                    : betDraft.includes(first.id) ? '已选中'
                      : reviewPage === index ? '待复查'
                        : swapDraft.includes(first.id) ? '待换题'
                          : interaction.replaced_positions?.includes(first.position) ? '已换题' : null
              const last = page.items[page.items.length - 1]
              const realLabel = page.items.length > 1
                ? `${first.position}-${last.position}`
                : (first.position || index + 1)
              // 题号迷雾：显示 0–99 的假题号，真实题号只留在 title / aria-label 里。
              const fogLabel = hexId === 'number_fog' ? fx.fogNumbers?.[index] : null
              return (
                <button
                  key={page.scenarioId ?? first.id}
                  type="button"
                  disabled={blockState.active}
                  aria-label={marker ? `第 ${realLabel} 题，${marker}` : `第 ${realLabel} 题`}
                  title={hexId === 'number_fog'
                    ? `第 ${realLabel} 题${marker ? ` · ${marker}` : ''}`
                    : (marker || (page.items.length > 1 ? `同场景 ${page.items.length} 小题` : undefined))}
                  onClick={() => goTo(index)}
                  style={{
                    minWidth: 28,
                    height: 28,
                    padding: page.items.length > 1 ? '0 8px' : 0,
                    borderRadius: 14,
                    border: index === pageIndex ? '2px solid #11998e' : '1px solid #ccc',
                    background: allDone ? '#11998e' : partial ? '#a8e6db' : '#fff',
                    color: allDone ? '#fff' : '#666',
                    position: 'relative',
                    fontSize: page.items.length > 1 ? 12 : 14,
                  }}
                >
                  {hexId === 'number_fog'
                    ? (fogLabel ?? realLabel)
                    : (page.items.length > 1 ? `${first.position}-${last.position}` : realLabel)}
                  {marker && <span className="hex-quiz-marker" aria-hidden="true">{reviewPage === index ? '!' : '✓'}</span>}
                  {hexId === 'mark_doubt' && marks[first.id] && <span className="hex-mark" style={{ position: 'absolute', top: -8, right: -6, fontSize: 11 }}>★</span>}
                </button>
              )
            })}
          </div>
          )}
          {pageIndex < pages.length - 1
            ? <button className="btn btn-primary" style={{ flex: '0 0 auto', width: 'auto', whiteSpace: 'nowrap', padding: '10px 18px' }} onClick={() => goTo(pageIndex + 1)} disabled={blockState.active}>下一题 <ChevronRight size={18} /></button>
            : <button className="btn btn-primary" style={{ flex: '0 0 auto', width: 'auto', whiteSpace: 'nowrap', padding: '10px 18px' }} onClick={() => handleSubmit(false)} disabled={submitting || skipBusy || hexBusy || timeLeft === 0 || blockState.active}>{submitting ? <><Loader size={16} className="spin" /> 提交中...</> : (hexId === 'three_submit' ? `提交小测（${submitTries}/3）` : '提交小测')}</button>}
        </div>

        {hexId === 'scratchpad' && (
          <div className="hex-side">
            <h4>草稿纸（本场保留，重做时还在）</h4>
            <textarea value={note} onChange={e => handleNote(e.target.value)} placeholder="随手记录思路、算式或不确定的题号" />
          </div>
        )}

        <div style={{ textAlign: 'center', marginTop: 20 }}><Link to="/student/dashboard?course=info" style={{ color: '#888', fontSize: '0.85rem' }}>← 返回小测列表</Link></div>
      </main>
    </div>
  )
}
