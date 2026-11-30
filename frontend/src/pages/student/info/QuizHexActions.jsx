export default function QuizHexActions({
  cardId, question, answer, backups, choosingBackup, onChooseBackup, onClearBackup,
  betCandidates, betDraft, onToggleBet, interaction, onUse, goToQuestion, reviewPosition, disabled,
  swapOffer, swapDraft, onToggleSwap, hasAnswered, spotPosition,
}) {
  if (!question) return null
  const id = question.id
  const excluded = interaction.excluded_options || {}
  const review = interaction.review
  const picked = interaction.picked_item_ids || []
  const backup = backups[id]
  let message
  let actions

  if (cardId === 'double_insurance') {
    const hasSlot = backup || Object.keys(backups).length < 2
    message = choosingBackup
      ? '点击一个不同于主选的选项，设为备选。'
      : `已保险 ${Object.keys(backups).length}/2 题。先选择主答案，再添加备选。`
    actions = <>
      <button type="button" disabled={disabled || !answer || !hasSlot} onClick={onChooseBackup}>
        {choosingBackup ? '取消选择' : backup ? '修改备选' : '添加备选'}
      </button>
      {backup && <button type="button" disabled={disabled} onClick={onClearBackup}>移除备选</button>}
    </>
  } else if (cardId === 'core_bet') {
    const locked = picked.length > 0
    const checked = betDraft.includes(id)
    const hasChallenge = betDraft.some(itemId => betCandidates.includes(itemId))
    message = locked
      ? '押注已确认。两题都答对即可加 12 分。'
      : `已选 ${betDraft.length}/2 题。至少选一道中题或难题，确认后不可换押。`
    actions = !locked && <>
      <button type="button" disabled={disabled || Boolean(answer) || (!checked && betDraft.length === 2)} onClick={onToggleBet}>
        {checked ? '取消选题' : '选本题押注'}
      </button>
      <button type="button" disabled={disabled || betDraft.length !== 2 || !hasChallenge} onClick={() => onUse(betDraft)}>
        确认押注
      </button>
    </>
  } else if (cardId === 'lamp' || cardId === 'double_choice' || cardId === 'single_mine') {
    const maxItems = cardId === 'lamp' ? 2 : 1
    const uses = maxItems - Object.keys(excluded).length
    message = excluded[id] ? '本题已排除错误选项。' : `还可排除 ${uses} 道题的错误选项。`
    actions = <button type="button" disabled={disabled || Boolean(excluded[id]) || uses <= 0} onClick={() => onUse([id])}>
      {cardId === 'double_choice' ? '排除两个选项' : '排除一个选项'}
    </button>
  } else if (cardId === 'spot_check') {
    const checked = interaction.spot_check
    if (checked) {
      const sameItem = checked.item_id === id
      message = sameItem
        ? (checked.correct ? '这道题的答案是对的，保持住。' : '这道题的答案不对，再想想。')
        : `已核验第 ${spotPosition || '?'} 题：${checked.correct ? '当时答案是对的' : '当时答案是错的'}。`
      actions = null
    } else {
      message = answer ? '只告诉你对不对，不说正确选项。确认要核验这道题吗？' : '先选一个答案，才有东西可核验。'
      actions = <button type="button" disabled={disabled || !answer} onClick={() => onUse([id])}>核验本题</button>
    }
  } else if (['easy_shuffle', 'same_tier_swap', 'downgrade', 'easy_swap_gold'].includes(cardId)) {
    const replaced = interaction.replaced_positions
    const blocked = cardId === 'easy_shuffle' && hasAnswered
    const chosen = swapDraft.includes(id)
    const eligible = swapOffer?.item_ids.includes(id)
    if (replaced?.length) {
      message = `已更换第 ${replaced.join('、')} 题，题号和分值照旧。`
    } else if (blocked || !swapOffer) {
      message = blocked ? '基础洗牌须在首次作答前使用。' : '当前没有符合条件的备用题。'
    } else {
      message = `已选 ${swapDraft.length}/${swapOffer.max_count} 题。${cardId === 'downgrade' ? '新题为易题，分值照旧。' : '新题保持同难度。'}确认后会清空被换题目的原答案。`
      actions = <>
        <button type="button" disabled={disabled || !eligible || (!chosen && swapDraft.length >= swapOffer.max_count)} onClick={onToggleSwap}>
          {chosen ? '取消选题' : '选本题换题'}
        </button>
        <button type="button" disabled={disabled || !swapDraft.length} onClick={() => onUse(swapDraft)}>确认换题</button>
      </>
    }
  } else if (cardId === 'omniscient' || cardId === 'red_alert') {
    message = !review ? '可检查一次已作答的题目。' : cardId === 'omniscient'
      ? `当时已答 ${review.answered_count} 题，其中 ${review.wrong_count} 题答错。`
      : reviewPosition ? `第 ${reviewPosition} 题需要复查。` : '检查时已答题均正确。'
    actions = review
      ? reviewPosition && <button type="button" onClick={goToQuestion}>去复查</button>
      : <button type="button" disabled={disabled} onClick={() => onUse([])}>检查已答题目</button>
  } else {
    return null
  }

  return (
    <section className="hex-quiz-actions" aria-label="海克斯操作">
      <p role="status">{message}</p>
      {actions && <div>{actions}</div>}
    </section>
  )
}
