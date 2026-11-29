import { useState } from 'react'

// 场景包（大题）抬头：场景名 + 第几小题 + 本题题型/分值 + 场景说明。
// 说明只在组首题带着，跳到组内其它小题时从组首补齐，避免学生漏读背景。
// whole=true 表示整个场景的小题都摊在同一页，此时不再显示"第几小题"。
export default function ScenarioBanner({ scenario, intro = '', kindLabel, points, whole = false }) {
  const [open, setOpen] = useState(true)
  const text = intro || scenario.intro || ''
  const long = text.length > 90

  return (
    <div className="op-scenario">
      <div className="op-scenario-head">
        <span className="op-scenario-tag">
          {whole ? `共 ${scenario.question_count} 小题` : `场景 ${scenario.index}/${scenario.question_count}`}
        </span>
        <strong className="op-scenario-name">{scenario.name}</strong>
        <span className="op-scenario-meta">
          {kindLabel}
          {points ? ` · ${points} 分` : ''}
        </span>
      </div>
      {text && (
        <p className={`op-scenario-intro${long && !open ? ' is-clamped' : ''}`}>
          {text}
          {long && (
            <button type="button" className="op-link-btn" onClick={() => setOpen(value => !value)}>
              {open ? '收起' : '展开'}
            </button>
          )}
        </p>
      )}
    </div>
  )
}
