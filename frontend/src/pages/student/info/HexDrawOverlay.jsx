import { useEffect, useRef, useState } from 'react'
import { rarityMeta } from './hexEffects.js'
import neutralArt from './hex-art/neutral.webp'
import purpleArt from './hex-art/purple.webp'
import goldArt from './hex-art/gold.webp'
import grayArt from './hex-art/gray.webp'
import prismaticArt from './hex-art/prismatic.webp'
import './hex.css'

// 卡背聚能并停顿后转到侧面，CSS 在同一时刻接上正面动画。
const REVEAL_MS = 3200
const REVEAL_ART = { prismatic: prismaticArt, purple: purpleArt, gold: goldArt, gray: grayArt }
const SPARKS = Array.from({ length: 12 }, (_, index) => index)
const PRISM_SHARDS = Array.from({ length: 20 }, (_, index) => index)

// 提前缓存整组素材，避免揭晓时等待图片，也避免预载请求暴露本次抽卡结果。
if (typeof Image !== 'undefined') {
  for (const url of [neutralArt, ...Object.values(REVEAL_ART)]) new Image().src = url
}

function prefersReducedMotion() {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/**
 * 抽卡揭示：卡背旋转 → 闪光爆开 → 翻面展示卡面。
 *
 * 动画纯展示，稀有度信息在服务端返回时就已知，前端不依据它做任何判定。
 */
function formatPoints(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '0'
  return Number.isInteger(number) ? String(number) : number.toFixed(1)
}

function PrismaticBurst() {
  return (
    <div className="hex-prism-burst" aria-hidden="true">
      <span className="hex-prism-beam" />
      <span className="hex-prism-rays" />
      <span className="hex-prism-wave" />
      <span className="hex-prism-wave hex-prism-wave-echo" />
      {PRISM_SHARDS.map(index => (
        <i
          key={index}
          style={{
            '--angle': `${index * 18 + (index % 3) * 5}deg`,
            '--hue': index * 29 % 360,
            '--delay': `${70 + (index % 5) * 25}ms`,
            '--distance': `${52 + (index % 4) * 9}cqw`,
            '--shard-size': `${8 + (index % 4) * 4}px`,
          }}
        />
      ))}
    </div>
  )
}

export function FullScreenReveal({ children, label = '海克斯抽卡' }) {
  const dialogRef = useRef(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (typeof dialog.showModal === 'function') {
      if (!dialog.open) dialog.showModal()
    } else {
      dialog.setAttribute('open', '')
    }
    return () => {
      if (dialog.open && typeof dialog.close === 'function') dialog.close()
      else dialog.removeAttribute('open')
    }
  }, [])

  return (
    <dialog
      ref={dialogRef}
      className="hex-overlay"
      lang="zh-CN"
      aria-modal="true"
      aria-label={label}
      onCancel={event => event.preventDefault()}
    >
      {children}
    </dialog>
  )
}

function CardReveal({ card, meta, redraw, onAccept, accepting, onRedraw, redrawing, error }) {
  // 初始值就把"减少动效"偏好算进去，避免在 effect 里同步 setState
  const [instant, setInstant] = useState(prefersReducedMotion)
  const [revealed, setRevealed] = useState(instant)
  const showJackpot = revealed && card.rarity === 'prismatic'

  useEffect(() => {
    if (revealed) return undefined
    const timer = window.setTimeout(() => setRevealed(true), REVEAL_MS)
    return () => window.clearTimeout(timer)
  }, [revealed])

  return (
    <div
      className={revealed ? `hex-stage is-revealed is-${card.rarity}${instant ? ' is-instant' : ''}` : 'hex-stage'}
      style={{
        '--hex-reveal-time': `${REVEAL_MS}ms`,
        '--hex-art': `url("${revealed ? REVEAL_ART[card.rarity] || grayArt : neutralArt}")`,
      }}
    >
      <div className="hex-platform" aria-hidden="true" />
      {!instant && showJackpot && <PrismaticBurst />}
      {!instant && !showJackpot && (
        <div className="hex-energy" key={revealed ? 'burst' : 'charge'} aria-hidden="true">
          <span className="hex-orbit" />
          <span className="hex-orbit hex-orbit-cross" />
          {SPARKS.map(index => <i key={index} style={{ '--angle': `${index * 30}deg`, '--delay': `${(index % 4) * 55}ms` }} />)}
        </div>
      )}

      {!revealed && (
        <>
          <button
            type="button"
            className="hex-card-back"
            onClick={() => { setInstant(true); setRevealed(true) }}
            aria-label="点击跳过抽卡动画"
          >
            <span className="hex-back-face">
              <span className="hex-back-title">海克斯</span>
            </span>
          </button>
          <p className="hex-skip-hint">点击卡片立即揭晓</p>
        </>
      )}

      {revealed && (
        <>
          {showJackpot && (
            <p className="hex-jackpot-message" role="status">
              恭喜你抽中了概率只有<strong>1%</strong>的彩色海克斯，获得超强强化！
            </p>
          )}
          <div className="hex-overlay-card">
            <div className="hex-card-copy">
              <span className="hex-rarity">{meta.label}海克斯</span>
              <h3 className="hex-card-name">{card.name}</h3>
              <p className="hex-card-effect">{card.effect}</p>
            </div>
          </div>
          <div className="hex-actions">
            <button
              type="button"
              className="hex-accept"
              onClick={onAccept}
              disabled={accepting}
            >
              {accepting ? '生效中…' : '接受命运'}
            </button>
            <button
              type="button"
              className="hex-redraw"
              aria-describedby={redraw?.balance != null ? 'hex-points-balance' : undefined}
              onClick={onRedraw}
              disabled={redrawing || !redraw?.available}
              title={
                redraw?.available
                  ? '花积分换一张新卡'
                  : `积分不足，需要 ${formatPoints(redraw?.cost ?? 100)} 分`
              }
            >
              {redrawing
                ? '刷新中…'
                : redraw?.free_available
                  ? '免费刷新一次'
                  : `${redraw?.coupon_available ? '用券，' : ''}花 ${formatPoints(redraw?.cost ?? 100)} 积分刷新`}
            </button>
            {redraw?.balance != null && (
              <p className="hex-points-balance" id="hex-points-balance">
                积分余额 <strong>{formatPoints(redraw.balance)}</strong>
              </p>
            )}
            {error && <div className="hex-error">{error}</div>}
          </div>
        </>
      )}
    </div>
  )
}

/**
 * 抽卡遮罩。
 *
 * 抽卡发生在答题前：题目被模糊掉，避免学生"先看题再决定要不要重抽"。
 * 刷新按钮消耗积分换一张新卡，余额不足时禁用并提示当前积分。
 *
 * `revealKey` 变化时重播揭示动画（抽卡/刷新各算一次）。
 */
export default function HexDrawOverlay({
  drawing = false,
  card = null,
  error = '',
  redraw = null,
  revealKey = 0,
  onAccept,
  accepting = false,
  onRedraw,
  redrawing = false,
}) {
  if (!card && !drawing) return null
  const meta = card ? rarityMeta(card.rarity) : null

  return (
    <FullScreenReveal>
      {drawing && !card && (
        <div className="hex-drawing">
          <div className="hex-spinner" />
          <p>正在抽取海克斯…</p>
          {error && <div className="hex-error" style={{ maxWidth: 320, margin: '16px auto 0' }}>{error}</div>}
        </div>
      )}

      {card && (
        <CardReveal
          key={revealKey}
          card={card}
          meta={meta}
          redraw={redraw}
          onAccept={onAccept}
          accepting={accepting}
          onRedraw={onRedraw}
          redrawing={redrawing}
          error={error}
        />
      )}
    </FullScreenReveal>
  )
}
