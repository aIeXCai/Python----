// 匹配题：每个空（group）从自己的选项里挑一个，互不影响。
export default function ChoiceMatchQuestion({ item, value, onChange, disabled = false }) {
  const picked = value && typeof value === 'object' && !Array.isArray(value) ? value : {}
  const groups = item.groups || []

  const choose = (groupId, optionId) => {
    if (disabled) return
    const next = { ...picked }
    if (next[groupId] === optionId) delete next[groupId]
    else next[groupId] = optionId
    onChange(next)
  }

  return (
    <div className="op-match-blank">
      <p className="op-tip">
        每个空各选一项，已填 <b>{Object.keys(picked).length}</b>/{groups.length} 空
      </p>
      {groups.map((group, index) => (
        <div key={group.id} className="op-blank-row">
          <p className="op-blank-stem">
            <span className="op-match-no">{index + 1}</span>
            {group.stem || `第 ${index + 1} 空`}
          </p>
          <div className="op-chips">
            {(group.options || []).map(option => {
              const active = picked[group.id] === option.id
              return (
                <button
                  key={option.id}
                  type="button"
                  className={`op-chip${active ? ' is-active' : ''}`}
                  aria-pressed={active}
                  disabled={disabled}
                  onClick={() => choose(group.id, option.id)}
                >
                  <b>{option.id}</b> {option.text}
                </button>
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}
