import { useState } from 'react'

// 排序题：拖动或用 ↑ ↓ 调序。顺序完全由外部答案派生（没有答案时就是快照给的初始顺序），
// 避免「组件内部状态」与「已保存答案」两份真相打架。
export default function OrderQuestion({ item, value, onChange, disabled = false }) {
  const steps = item.steps || []
  const seq = Array.isArray(value) && value.length === steps.length
    ? value
    : steps.map(step => step.id)
  const [dragIndex, setDragIndex] = useState(null)
  const [hoverIndex, setHoverIndex] = useState(null)

  const move = (from, to) => {
    if (disabled || from === to || to < 0 || to >= seq.length) return
    const next = [...seq]
    const [moved] = next.splice(from, 1)
    next.splice(to, 0, moved)
    onChange(next)
  }

  const textOf = (stepId) => steps.find(step => step.id === stepId)?.text || ''

  const onDrop = (event, index) => {
    event.preventDefault()
    if (dragIndex !== null) move(dragIndex, index)
    setDragIndex(null)
    setHoverIndex(null)
  }

  return (
    <div className="op-order">
      <p className="op-tip">拖动或用 ↑ ↓ 调整顺序，当前顺序就是你的答案。</p>
      <ol className="op-order-list">
        {seq.map((stepId, index) => (
          <li
            key={stepId}
            className={`op-order-item${dragIndex === index ? ' is-dragging' : ''}${hoverIndex === index ? ' is-hover' : ''}`}
            draggable={!disabled}
            onDragStart={(event) => {
              setDragIndex(index)
              event.dataTransfer.effectAllowed = 'move'
              event.dataTransfer.setData('text/plain', String(index))
            }}
            onDragOver={(event) => {
              event.preventDefault()
              setHoverIndex(index)
            }}
            onDragLeave={() => setHoverIndex(null)}
            onDrop={(event) => onDrop(event, index)}
            onDragEnd={() => {
              setDragIndex(null)
              setHoverIndex(null)
            }}
          >
            <span className="op-order-no">{index + 1}</span>
            <span className="op-order-text">{textOf(stepId)}</span>
            <span className="op-order-actions">
              <button
                type="button"
                aria-label={`第 ${index + 1} 项上移`}
                disabled={disabled || index === 0}
                onClick={() => move(index, index - 1)}
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={`第 ${index + 1} 项下移`}
                disabled={disabled || index === seq.length - 1}
                onClick={() => move(index, index + 1)}
              >
                ↓
              </button>
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}
