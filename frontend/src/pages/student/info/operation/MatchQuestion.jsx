import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { pairCount } from './answers.js'

const EMPTY = {}

const sameLines = (a, b) => a.length === b.length && a.every((line, index) => (
  line.key === b[index].key
  && Math.abs(line.x1 - b[index].x1) < 0.5
  && Math.abs(line.y1 - b[index].y1) < 0.5
  && Math.abs(line.x2 - b[index].x2) < 0.5
  && Math.abs(line.y2 - b[index].y2) < 0.5
))

// 连线题：点左边一项 → 再点右边一项即完成一条连线；再点一次左项可取消。
// 视觉上用 SVG 画贝塞尔曲线，跨列也能看清对应关系（拖拽在教室触控板上不稳，故用点击）。
export default function MatchQuestion({ item, value, onChange, disabled = false }) {
  const pairs = useMemo(
    () => (value && typeof value === 'object' && !Array.isArray(value) ? value : EMPTY),
    [value],
  )
  const [activeLeft, setActiveLeft] = useState(null)
  const [lines, setLines] = useState([])
  const boxRef = useRef(null)
  const leftRefs = useRef(new Map())
  const rightRefs = useRef(new Map())
  const left = item.left || []
  const right = item.right || []

  const connect = (leftId, rightId) => {
    // 右项是"一对一"的：先摘掉任何占用该右项或该左项的旧配对
    const next = {}
    Object.entries(pairs).forEach(([key, target]) => {
      if (key !== leftId && target !== rightId) next[key] = target
    })
    next[leftId] = rightId
    onChange(next)
    setActiveLeft(null)
  }

  const handleLeft = (leftId) => {
    if (disabled) return
    if (pairs[leftId]) {
      const next = { ...pairs }
      delete next[leftId]
      onChange(next)
      setActiveLeft(null)
      return
    }
    setActiveLeft(activeLeft === leftId ? null : leftId)
  }

  const handleRight = (rightId) => {
    if (disabled) return
    if (activeLeft) {
      connect(activeLeft, rightId)
      return
    }
    const owner = Object.keys(pairs).find(key => pairs[key] === rightId)
    if (owner) handleLeft(owner)
  }

  const measure = useCallback(() => {
    const box = boxRef.current?.getBoundingClientRect()
    if (!box) return
    const next = []
    Object.entries(pairs).forEach(([leftId, rightId]) => {
      const leftNode = leftRefs.current.get(leftId)
      const rightNode = rightRefs.current.get(rightId)
      if (!leftNode || !rightNode) return
      const start = leftNode.getBoundingClientRect()
      const end = rightNode.getBoundingClientRect()
      next.push({
        key: `${leftId}-${rightId}`,
        x1: start.right - box.left,
        y1: start.top + start.height / 2 - box.top,
        x2: end.left - box.left,
        y2: end.top + end.height / 2 - box.top,
      })
    })
    setLines(prev => (sameLines(prev, next) ? prev : next))
  }, [pairs])

  useEffect(() => {
    measure()
  }, [measure, item.left, item.right])

  useEffect(() => {
    const onResize = () => measure()
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [measure])

  const connected = pairCount(item, pairs)
  const leftIndexOf = (leftId) => left.findIndex(row => row.id === leftId) + 1

  return (
    <div className="op-match">
      <p className="op-tip">
        点左侧一项，再点右侧对应项即可连线；再次点击左项可取消。已连 <b>{connected}</b>/{left.length} 对
        {connected > 0 && (
          <button type="button" className="op-link-btn" disabled={disabled} onClick={() => onChange({})}>
            全部清空
          </button>
        )}
      </p>
      <div className="op-match-grid" ref={boxRef}>
        <svg className="op-match-lines" aria-hidden="true">
          {lines.map(line => {
            const mid = (line.x1 + line.x2) / 2
            return (
              <path
                key={line.key}
                d={`M ${line.x1} ${line.y1} C ${mid} ${line.y1}, ${mid} ${line.y2}, ${line.x2} ${line.y2}`}
              />
            )
          })}
        </svg>
        <div className="op-match-col">
          {left.map(row => {
            const target = pairs[row.id]
            const active = activeLeft === row.id
            return (
              <button
                key={row.id}
                type="button"
                ref={(node) => {
                  if (node) leftRefs.current.set(row.id, node)
                  else leftRefs.current.delete(row.id)
                }}
                className={`op-match-item${active ? ' is-active' : ''}${target ? ' is-linked' : ''}`}
                aria-pressed={active}
                disabled={disabled}
                onClick={() => handleLeft(row.id)}
              >
                <span className="op-match-no">{leftIndexOf(row.id)}</span>
                <span className="op-match-text">{row.text}</span>
              </button>
            )
          })}
        </div>
        <div className="op-match-col">
          {right.map(row => {
            const owner = Object.keys(pairs).find(key => pairs[key] === row.id)
            return (
              <button
                key={row.id}
                type="button"
                ref={(node) => {
                  if (node) rightRefs.current.set(row.id, node)
                  else rightRefs.current.delete(row.id)
                }}
                className={`op-match-item op-match-right${owner ? ' is-linked' : ''}`}
                disabled={disabled}
                onClick={() => handleRight(row.id)}
              >
                <span className="op-match-badge">{owner ? leftIndexOf(owner) : row.id}</span>
                <span className="op-match-text">{row.text}</span>
              </button>
            )
          })}
        </div>
      </div>
    </div>
  )
}
