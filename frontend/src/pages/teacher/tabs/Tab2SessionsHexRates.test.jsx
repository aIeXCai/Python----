/**
 * 小测编辑页 · 海克斯概率输入（真实 SessionModal）。
 * 回归点：旧实现里两个输入框互相夹断，紫色打 99 会被静默改成 99-金色；
 * 现在改为「另一档自动让位」，要能在界面上真的把紫色调到 99。
 * 运行: cd frontend && npx vitest run src/pages/teacher/tabs/Tab2SessionsHexRates.test.jsx
 */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { useState } from 'react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('lucide-react', () => ({
  ClipboardList: () => <span>clipboard</span>,
  Plus: () => <span>plus</span>,
  Edit2: () => <span>edit</span>,
  Trash2: () => <span>trash</span>,
  Play: () => <span>play</span>,
  X: () => <span>x</span>,
  ChevronDown: () => <span>chevron</span>,
  Filter: () => <span>filter</span>,
}))

import Tab2Sessions from './Tab2Sessions.jsx'

vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => ({}) })))

beforeEach(() => {
  fetch.mockClear()
})

function Harness({ gold = 33, purple = 17 }) {
  const [sForm, setSForm] = useState({
    name: '测试小测', grade: '八年级', units: [], duration: 20,
    question_count: 10, difficulty_ratio: { easy: 10 }, visible_classes: [],
    choice_points: 0, operation_points: 0,
    hex_enabled: true, hex_gold_rate: String(gold), hex_purple_rate: String(purple),
    hex_disabled_cards: [], operation_questions: [],
  })
  const [sModal, setSModal] = useState({ open: true, mode: 'edit', data: { id: 37 } })
  const [sMsg, setSMsg] = useState({ type: '', text: '' })
  return (
    <Tab2Sessions
      sessions={[]} sLoading={false} unitGradeFilter="八年级"
      openNewSession={vi.fn()} openEditSession={vi.fn()} deleteSession={vi.fn()}
      handleStartSession={vi.fn()} handleEndSession={vi.fn()}
      sModal={sModal} setSModal={setSModal}
      sForm={sForm} setSForm={setSForm}
      sMsg={sMsg} setSMsg={setSMsg} handleSaveSession={vi.fn()} sSaving={false}
    />
  )
}

async function openHexPanel(user) {
  await user.click(await screen.findByRole('button', { name: /海克斯抽卡/ }))
}

describe('小测编辑页 · 四档概率', () => {
  it('紫色打 99：金色自动让到 0，灰色 0，不会被夹成 66', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await openHexPanel(user)

    const purple = await screen.findByLabelText('紫色概率')
    await user.clear(purple)
    await user.type(purple, '99')

    expect(purple.value).toBe('99')
    expect(screen.getByLabelText('金色概率').value).toBe('0')
    expect(screen.getByLabelText('灰色概率').value).toBe('0')
    expect(screen.getByText('除 1% 彩色外必抽紫卡')).toBeTruthy()
  })

  it('金色打 99：紫色自动让到 0', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await openHexPanel(user)

    const gold = await screen.findByLabelText('金色概率')
    await user.clear(gold)
    await user.type(gold, '99')

    expect(gold.value).toBe('99')
    expect(screen.getByLabelText('紫色概率').value).toBe('0')
    expect(screen.getByLabelText('灰色概率').value).toBe('0')
  })

  it('金色与紫色同时为 0 时给出明确警告', async () => {
    const user = userEvent.setup()
    render(<Harness gold={0} purple={0} />)
    await openHexPanel(user)

    expect(await screen.findByText(/紫\/金都是 0/)).toBeTruthy()
    expect(screen.getByLabelText('灰色概率').value).toBe('99')
  })
})
