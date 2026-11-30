import { useEffect, useRef } from 'react'
import { FONT_POOL, NEON_THEMES } from './hexEffects.js'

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
    patchFx,
    setBlocked,
  } = ctx
  const lastSlowRef = useRef(0)
  const brightnessRef = useRef(100)
  const neonRef = useRef(-1)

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
