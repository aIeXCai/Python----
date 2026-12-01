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
  time_stop: '点答题页右上角的「暂停计时」让倒计时停住，再点「继续计时」接着走。累计最多暂停 2 分钟，可以分几次用；额度用完按钮就会失效。',
  easy_shuffle: '先浏览试卷、选好想换的易题，再点「确认换题」。开始作答后无法使用。',
  same_tier_swap: '题目下方出现换题入口时，可选中并确认。换来的题保持同难度和分值，已选答案会清空。',
  downgrade: '选一道可换的中题或难题，再点「确认换题」。新题仍值原来的分数，需要重新作答。',
  self_improvement: '这张卡只在重做时出现——首答没有历史成绩，算不出目标。答题页会显示本次原始分要达到多少，达标并有效交卷后积分到账。',
  redraw_coupon: '有效交卷后在成绩页查看到账提示。下一次积分换卡自动使用这张券。',
  prism_fivefold: '只计算抽中这张卡的那次成绩，之后重做提分不会补发这笔奖励。',
  prism_rescue: '按题号顺序挽救最多三道已答错的题，未作答题不参加。交卷后可查看被挽救的题。',
  prism_class_joy: '你有效交卷后领取奖励。其他同班同学先交或后交都可领取 20 积分，每人每场一次。',
  death_immunity: '交卷时自动救回题号最前的一道答错题。留空的题不享受豁免，错题解析仍可回看。',
  easy_buffer: '交卷时自动给题号最前的一道答错易题补一半题分，最多补 5 分。',
  last_question_bonus: '只要最后一道题答对就加分，答题顺序随意。最终成绩封顶 100。',
  streak_bonus: '按题号顺序连续三道答对即触发，一场只加一次。',
  pass_supply: '原始分达到 60 就发积分，与常规小测积分分开记账。',
  eighty_catch: '原始分达到 80 就发积分。差一点到 80 时这张卡帮不上，它只奖不补。',
  mid_hard_bounty: '本卷至少答对一道中题或难题才有积分。只易题的卷子不会抽到这张卡。',
  wrong_refund: '按交卷时的错题数算，每错一题返 5 积分，最多 25。留空不算错题。',
  redraw_gift: '抽到即返还 100 积分，并留一次免费刷新。换卡按钮会变成「免费刷新一次」。',
  hourglass: '抽中后自动加到倒计时，答题页显示的时间已包含这部分。',
  single_mine: '翻到想用的题，点「排除一个选项」。只有一次机会，用掉就没了。',
  spot_check: '翻到一道已作答的题，点「核验本题」。只告诉你对不对，不说正确选项。',
  easy_swap_gold: '选一道易题换成本单元没出现过的备用易题，题号和分值不变，已选答案会清空。',
  double_points: '按本次最终分翻倍发放，最多 200 积分。与常规小测积分分开记账。',
  finish_medal: '要在原定时间的八成以内交卷，且原始分达到 80，两个条件都满足才发 50 积分。',
  gut_feeling: '每道题里文字最长的那个选项会挂一枚「语感标」。它和正确答案没有任何关系，纯属好玩。',
  gold_numbers: '只改了题号的样式，已答、未答、当前题仍然分得清。',
  lucky_number: '这个数字是抽到这枚卡时随机定下的，刷新页面也不会变。它不兑奖，也不加任何效果。',
  confetti: '交卷后成绩页会放一小簇金色礼花，看完就散。',
  gold_seal: '成绩页的分数旁会多一枚「已完成」金印，只做装饰。',
  energy_bar: '顶部进度条换成金色能量条，进度仍按你翻到第几页算。',
  slip: '每次点选项时按钮会先躲开，最多躲 3 次，躲完再点就能正常选中。刷新页面会重置次数，不会影响交卷。',
  wrong_shuffle: '答题时每 10 秒会把当前这道题换成本单元一道没出现过的新题，全场最多 8 次、同一题最多 3 次。被换掉的题已选答案会清空。',
  question_sea: '抽到时试卷末尾直接多出几道题，这些题不占卷面分，答对一道额外加 4 分，总分仍然封顶 100。',
}

export default function HexCardDetails({ card, meta, params = {} }) {
  const dialog = useRef(null)
  const titleId = useId()
  const effectId = useId()
  const luckyNumber = card.id === 'lucky_number' ? params.lucky_number : null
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
        {luckyNumber != null && (
          <p className="hex-lucky-number">你的今日幸运数字：<strong>{luckyNumber}</strong></p>
        )}
        {instructions && <p>{instructions}</p>}
        <form method="dialog">
          <button type="submit" className="btn btn-primary">关闭说明</button>
        </form>
      </dialog>
    </>
  )
}
