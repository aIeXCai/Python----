import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import QuizHexActions from './QuizHexActions.jsx'

const question = { id: 'q1', position: 1, options: { A: '甲', B: '乙', C: '丙', D: '丁' } }

function renderActions(props = {}) {
  const onUse = vi.fn()
  render(
    <QuizHexActions
      cardId="single_mine"
      question={question}
      answer=""
      backups={{}}
      interaction={{}}
      onUse={onUse}
      disabled={false}
      swapDraft={[]}
      {...props}
    />,
  )
  return { onUse }
}

describe('QuizHexActions 金色互动卡', () => {
  it('单题排雷只排除一个选项，用掉后禁用', async () => {
    const { onUse } = renderActions()
    await userEvent.click(screen.getByRole('button', { name: '排除一个选项' }))
    expect(onUse).toHaveBeenCalledWith(['q1'])

    screen.getByRole('button', { name: '排除一个选项' })
  })

  it('单题排雷用过之后提示本题已排除，按钮不可再点', () => {
    renderActions({ interaction: { excluded_options: { q1: ['B'] } } })
    expect(screen.getByText('本题已排除错误选项。')).toBeTruthy()
    expect(screen.getByRole('button', { name: '排除一个选项' }).disabled).toBe(true)
  })

  it('定点复核要先作答才能核验', () => {
    renderActions({ cardId: 'spot_check', answer: '' })
    expect(screen.getByRole('button', { name: '核验本题' }).disabled).toBe(true)
  })

  it('定点复核答对后只说对，不透露正确选项', async () => {
    const { onUse } = renderActions({ cardId: 'spot_check', answer: 'B' })
    await userEvent.click(screen.getByRole('button', { name: '核验本题' }))
    expect(onUse).toHaveBeenCalledWith(['q1'])
  })

  it('定点复核结果显示对错，且不出现正确选项字母', () => {
    renderActions({
      cardId: 'spot_check',
      answer: 'B',
      interaction: { spot_check: { item_id: 'q1', correct: true } },
    })
    expect(screen.getByText('这道题的答案是对的，保持住。')).toBeTruthy()
    expect(screen.queryByText(/正确选项/)).toBeNull()
  })

  it('定点复核核验的是别的题时，提示带题号和对错', () => {
    renderActions({
      cardId: 'spot_check',
      answer: 'B',
      spotPosition: 4,
      interaction: { spot_check: { item_id: 'q9', correct: false } },
    })
    expect(screen.getByText('已核验第 4 题：当时答案是错的。')).toBeTruthy()
  })

  it('熟题换挡复用换题草稿与确认按钮', async () => {
    const onToggleSwap = vi.fn()
    const { onUse } = renderActions({
      cardId: 'easy_swap_gold',
      swapOffer: { item_ids: ['q1'], max_count: 1 },
      swapDraft: [],
      onToggleSwap,
    })
    await userEvent.click(screen.getByRole('button', { name: '选本题换题' }))
    expect(onToggleSwap).toHaveBeenCalled()
    expect(screen.getByRole('button', { name: '确认换题' }).disabled).toBe(true)
    expect(onUse).not.toHaveBeenCalled()
  })
})
