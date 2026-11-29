import { useId, useRef } from 'react'

const usage = {
  skip_one: '在题目下方点「保护第 X 题」。交卷前可以改选或取消。被保护的题留空也按答对计分，整卷题数不变。',
  gale: '抽中时将当时的剩余时间减半。最终成绩以本次实际答题得分为基准，交卷时应用加分。',
  hard_hunter: '只奖励实际答对的难题。答对两道或更多难题时，最多额外加 12 分。',
  partial_refund: '交卷时按题号顺序选最多两道已答错的题抵扣。空题不参与，错题解析仍可回看。',
  core_bet: '先用题目下方的按钮选题，再点「确认押注」。确认后不可变更，押中的两题需要自行作答。',
  double_insurance: '先选主答案，再点「添加备选」。两者必须不同。备选交卷前可改或移除，主选和备选同时命中也只计一次。',
  lamp: '翻到想使用的题，点击「排除一个选项」。两次机会要用在不同题目上。',
  double_choice: '翻到最没把握的一题，点击「排除两个选项」。确认使用后，其余题目照常作答。',
  omniscient: '至少答一题后点「检查已答题目」。错题数以检查当时的作答为准，可以回去改答案。',
  red_alert: '至少答一题后点「检查已答题目」。若标出待复查题，可点击题号跳过去修改。',
  time_expansion: '抽中后自动增加时长，答题页倒计时已包含增加的时间。',
  last_stand: '原倒计时走完会自动切到续时倒计时。如果提前交卷，就按本次作答结算。',
  easy_shuffle: '先浏览试卷、选好想换的易题，再点「确认换题」。开始作答后无法使用。',
  same_tier_swap: '题目下方出现换题入口时，可选中并确认。换来的题保持同难度和分值，已选答案会清空。',
  downgrade: '选一道可换的中题或难题，再点「确认换题」。新题仍值原来的分数，需要重新作答。',
  self_improvement: '答题页会显示本次目标。积分在达到目标并有效交卷后到账。',
  redraw_coupon: '有效交卷后在成绩页查看到账提示。下一次积分换卡自动使用这张券。',
  prism_fivefold: '只计算抽中这张卡的那次成绩，之后重做提分不会补发这笔奖励。',
  prism_rescue: '按题号顺序挽救最多三道已答错的题，未作答题不参加。交卷后可查看被挽救的题。',
  prism_class_joy: '你有效交卷后领取奖励。其他同班同学先交或后交都可领取 20 积分，每人每场一次。',
}

export default function HexCardDetails({ card, meta }) {
  const dialog = useRef(null)
  const titleId = useId()
  const effectId = useId()
  const instructions = usage[card.id]
    || (['violet_gift', 'easy_mastery', 'elite_bounty', 'prism_jackpot', 'prism_perfect'].includes(card.id)
      ? '完成有效交卷后结算，可在成绩页查看是否生效。'
      : null)

  return (
    <>
      <button
        type="button"
        className="hex-badge"
        style={{ background: meta.bg, color: meta.text, borderColor: meta.border }}
        aria-haspopup="dialog"
        aria-label={`查看海克斯说明：${card.name}`}
        onClick={() => dialog.current.showModal()}
      >
        <span className="hex-badge-dot" style={{ background: meta.border }} aria-hidden="true" />
        {card.name}
        <span className="hex-badge-help" aria-hidden="true">?</span>
      </button>
      <dialog ref={dialog} className="hex-card-details" aria-labelledby={titleId} aria-describedby={effectId}>
        <span className="hex-card-details-tier" style={{ background: meta.bg, color: meta.text }}>{meta.label}海克斯</span>
        <h2 id={titleId}>{card.name}</h2>
        <p id={effectId}>{card.effect}</p>
        {instructions && <p>{instructions}</p>}
        <form method="dialog">
          <button type="submit" className="btn btn-primary">关闭说明</button>
        </form>
      </dialog>
    </>
  )
}
