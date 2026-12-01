import { useEffect, useRef } from 'react'
import {
  FONT_POOL,
  NEON_THEMES,
  driftProgress,
  fakeQuestionNumbers,
  pickInkSpot,
  pickShedTarget,
} from './hexEffects.js'

/** [min, max] 之间的整数，用于「每 15–25 秒抖一次」这类随机节奏。 */
const randBetween = (min, max) => min + Math.floor(Math.random() * Math.max(1, max - min + 1))

/**
 * 时间驱动的海克斯效果。
 *
 * 只负责"每隔多久发生一次"，具体怎么渲染由 QuizPage 根据 fx 状态决定；
 * 与作答相关的即时效果（漂移、三段提交、手滑等）留在 QuizPage 里处理。
 */
export default function HexEffects({ card, ctx }) {
  const {
    questions = [],
    answersRef,
    currentIdx = 0,
    pageItems = [],
    pageCount = 0,
    patchFx,
    setBlocked,
  } = ctx
  const lastSlowRef = useRef(0)
  const brightnessRef = useRef(100)
  const neonRef = useRef(-1)
  const progressRef = useRef(30)
  const shedDoneRef = useRef(new Set())
  const echoPrevRef = useRef(null)
  // pageItems 每次渲染都是新数组（buildPages 在渲染里跑），
  // 直接放进依赖会让效果被无限重置，所以只跟 currentIdx 走，内容从 ref 读。
  // ref 在 effect 里同步（渲染期间写 ref 会触发 react-hooks 规则）。
  const pageItemsRef = useRef(pageItems)
  useEffect(() => { pageItemsRef.current = pageItems })

  const cardId = card?.id || ''
  const params = card?.params || {}

  const reducedMotion = typeof window !== 'undefined'
    && window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches

  // ── 定时类效果 ────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!cardId) return undefined
    const timers = []
    const later = (ms, fn) => { timers.push(window.setTimeout(fn, ms)) }
    const every = (ms, fn) => { timers.push(window.setInterval(fn, ms)) }

    if (cardId === 'blackout') {
      every(20000, () => {
        patchFx({ blackout: true })
        later(1000, () => patchFx({ blackout: false }))
      })
    }

    if (cardId === 'low_battery') {
      const step = params.step || 10
      const floor = params.floor || 20
      every(30000, () => {
        brightnessRef.current = Math.max(floor, brightnessRef.current - step)
        patchFx({ brightness: brightnessRef.current })
      })
    }

    if (cardId === 'back_to_top') {
      every((params.interval || 5) * 1000, () => {
        ctx.jumpToFirst?.()
      })
    }

    if (cardId === 'wrong_shuffle') {
      // 具体换哪道题、还能不能换，都由后端判定；这里只负责按时敲门
      every((params.interval || 10) * 1000, () => {
        ctx.requestShuffle?.()
      })
    }

    if (cardId === 'gyro' && !reducedMotion) {
      every(20000, () => {
        patchFx({ rotate: 90 })
        later(3000, () => patchFx({ rotate: 0 }))
      })
    }

    if (cardId === 'day_night') {
      every(20000, () => {
        patchFx(prev => ({ nightMode: !prev.nightMode }))
      })
    }

    if (cardId === 'neon_skin') {
      every(5000, () => {
        neonRef.current = (neonRef.current + 1) % NEON_THEMES.length
        patchFx({ neon: NEON_THEMES[neonRef.current] })
      })
    }

    if (cardId === 'mirror' && !reducedMotion) {
      every(30000, () => {
        patchFx({ mirror: true })
        later(5000, () => patchFx({ mirror: false }))
      })
    }

    if (cardId === 'tiny_font' || cardId === 'huge_font') {
      const isTiny = cardId === 'tiny_font'
      const interval = (params.interval || (isTiny ? 10 : 15)) * 1000
      const minPx = params.min_px || 12
      const maxPx = params.max_px || 48
      every(interval, () => {
        const answered = answersRef?.current || {}
        const pending = questions.filter(item => !answered[item.id])
        if (!pending.length) return
        const target = pending[Math.floor(Math.random() * pending.length)]
        patchFx(prev => {
          const current = prev.fontSize[target.id] || 16
          const next = isTiny
            ? Math.max(minPx, current - 2)
            : Math.min(maxPx, current + 8)
          return { fontSize: { ...prev.fontSize, [target.id]: next } }
        })
      })
    }

    return () => {
      timers.forEach(timer => {
        window.clearInterval(timer)
        window.clearTimeout(timer)
      })
    }
  }, [cardId, reducedMotion, params.interval, params.step, params.floor, params.min_px, params.max_px])

  // ── 时间幻觉：只抖显示值，真实 deadline 一秒不动 ──────────────────────────
  useEffect(() => {
    if (cardId !== 'time_illusion') return undefined
    let alive = true
    const timers = []
    const schedule = () => {
      const wait = randBetween(params.interval_min ?? 15, params.interval_max ?? 25) * 1000
      timers.push(window.setTimeout(() => {
        if (!alive) return
        const magnitude = randBetween(params.jitter_min ?? 30, params.jitter_max ?? 90)
        patchFx({ timeGhost: (randBetween(0, 1) === 0 ? -1 : 1) * magnitude })
        timers.push(window.setTimeout(() => {
          if (alive) patchFx({ timeGhost: 0 })
        }, params.hold_ms ?? 1200))
        schedule()
      }, wait))
    }
    schedule()
    return () => {
      alive = false
      timers.forEach(timer => window.clearTimeout(timer))
    }
  }, [
    cardId, patchFx, params.interval_min, params.interval_max,
    params.jitter_min, params.jitter_max, params.hold_ms,
  ])

  // ── 墨点遮字：每隔一阵在题干上糊一团，5 秒后淡去 ──────────────────────────
  useEffect(() => {
    if (cardId !== 'ink_blot') return undefined
    let alive = true
    const timers = []
    const cycle = (firstDelay) => {
      const wait = firstDelay ?? randBetween(params.interval_min ?? 10, params.interval_max ?? 16) * 1000
      timers.push(window.setTimeout(() => {
        if (!alive) return
        patchFx({ ink: pickInkSpot(Math.random, params.max_width_ratio ?? 0.25) })
        timers.push(window.setTimeout(() => {
          if (alive) patchFx({ ink: null })
        }, params.hold_ms ?? 5000))
        cycle()
      }, wait))
    }
    // 首团提前到 4 秒，免得抽到卡的学生先答一分钟才看见效果
    cycle(params.first_delay_ms ?? 4000)
    return () => {
      alive = false
      timers.forEach(timer => window.clearTimeout(timer))
    }
  }, [
    cardId, patchFx, params.interval_min, params.interval_max,
    params.hold_ms, params.max_width_ratio, params.first_delay_ms,
  ])

  // ── 题号迷雾：0–99 的随机数，每 10 秒整体换一批 ────────────────────────────
  useEffect(() => {
    if (cardId !== 'number_fog') return undefined
    const count = Math.max(1, pageCount || 1)
    const refresh = () => patchFx({
      fogNumbers: fakeQuestionNumbers(count, Math.random, params.min ?? 0, params.max ?? 99),
    })
    refresh()
    const timer = window.setInterval(refresh, (params.interval ?? 10) * 1000)
    return () => window.clearInterval(timer)
  }, [cardId, pageCount, patchFx, params.interval, params.min, params.max])

  // ── 进度迷雾：进度条自己前进或倒退，与真实作答无关 ─────────────────────────
  useEffect(() => {
    if (cardId !== 'progress_fog') return undefined
    progressRef.current = 30
    patchFx({ fakeProgress: 30 })
    const timer = window.setInterval(() => {
      progressRef.current = driftProgress(
        progressRef.current, Math.random, params.step_min ?? 10, params.step_max ?? 25,
      )
      patchFx({ fakeProgress: progressRef.current })
    }, (params.interval ?? 4) * 1000)
    return () => window.clearInterval(timer)
  }, [cardId, patchFx, params.interval, params.step_min, params.step_max])

  // ── 选项残影：翻页后把上一页的选项文字压在新选项上 3 秒 ─────────────────────
  useEffect(() => {
    if (cardId !== 'option_echo') return undefined
    const snapshot = pageItemsRef.current.map(item => ({
      itemId: item.id,
      texts: Object.entries(item.options || {}).map(([letter, text]) => ({ letter, text })),
    }))
    const prev = echoPrevRef.current
    echoPrevRef.current = snapshot
    if (!prev) return undefined
    const rows = prev.filter(row => row.texts.length)
    if (!rows.length) return undefined
    patchFx({ echo: { rows } })
    const timer = window.setTimeout(() => patchFx({ echo: null }), params.hold_ms ?? 3000)
    return () => window.clearTimeout(timer)
  }, [cardId, currentIdx, patchFx, params.hold_ms])

  // ── 字迹脱落：每题停 8 秒后掉一个选项的文字，10 秒后再长回来 ─────────────────
  useEffect(() => {
    if (cardId !== 'text_shed') return undefined
    const page = pageItemsRef.current || []
    const key = page.map(item => item.id).join(',')
    if (!key || shedDoneRef.current.has(key)) return undefined
    const fadeMs = params.fade_ms ?? 1200
    const timers = []
    timers.push(window.setTimeout(() => {
      const target = pickShedTarget(pageItemsRef.current || [], Math.random)
      if (!target) return
      // 真正触发过才记账：中途翻页走掉的题目下次进来还能再掉
      shedDoneRef.current.add(key)
      patchFx({ shed: { ...target, hidden: true } })
      timers.push(window.setTimeout(() => {
        patchFx({ shed: { ...target, hidden: false } })
        timers.push(window.setTimeout(() => patchFx({ shed: null }), fadeMs))
      }, params.hidden_ms ?? 10000))
    }, params.delay_ms ?? 8000))
    return () => timers.forEach(timer => window.clearTimeout(timer))
  }, [cardId, currentIdx, patchFx, params.delay_ms, params.hidden_ms, params.fade_ms])

  // ── 字体轮盘：每题换字体 ──────────────────────────────────────────────────
  useEffect(() => {
    if (cardId !== 'font_roulette') return
    patchFx({ font: FONT_POOL[currentIdx % FONT_POOL.length] })
  }, [cardId, currentIdx])

  // ── 慢热：每 5 题冷却 12 秒 ───────────────────────────────────────────────
  useEffect(() => {
    if (cardId !== 'slow_start') return undefined
    const every = params.every || 5
    const cooldown = params.cooldown || 12
    const answered = Object.keys(answersRef?.current || {}).length
    const milestone = Math.floor(answered / every)
    if (milestone > 0 && milestone > lastSlowRef.current) {
      lastSlowRef.current = milestone
      setBlocked(true, `慢热：第 ${milestone} 组题已答完，冷却 ${cooldown} 秒`)
      const timer = window.setTimeout(() => setBlocked(false, ''), cooldown * 1000)
      return () => window.clearTimeout(timer)
    }
    return undefined
  }, [cardId, answersRef, params.every, params.cooldown])

  return null
}
