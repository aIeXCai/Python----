/**
 * 组卷弹窗（真实 SessionModal）：操作题勾选、海克斯自动关闭、至少 1 题校验。
 * 运行: cd frontend && npx vitest run src/pages/teacher/tabs/Tab2SessionsCompose.test.jsx
 */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { useState } from 'react'
import { render, screen, waitFor } from '@testing-library/react'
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

const units = [{
  id: 9,
  name: 'unit_1',
  display_name: '第一单元 物联网',
  sections: [{ id: 10, name: 'unit_1_1', display_name: '1.1 感知层', difficulty_counts: { easy: 6, medium: 3, hard: 1 } }],
}]

const operationQuestions = [
  {
    id: 101, kind: 'match', text: '请把传感器与功能连线。', score: 4,
    unit_name: '二、物联网', unit_code: 'operation_iot',
  },
  {
    id: 102, kind: 'order', text: '按顺序排列数据流转。', score: 2,
    unit_name: '二、物联网', unit_code: 'operation_iot',
  },
  {
    id: 201, kind: 'single_choice', text: '采集温湿度用哪种设备？', score: 2,
    unit_name: '四、跨学科综合', unit_code: 'operation_cross',
    scenario: 7, scenario_name: '智慧校园',
  },
  {
    id: 202, kind: 'match', text: '请把智慧校园子系统与功能连线。', score: 4,
    unit_name: '四、跨学科综合', unit_code: 'operation_cross',
    scenario: 7, scenario_name: '智慧校园',
  },
]

const mockFetch = vi.fn()
vi.stubGlobal('fetch', mockFetch)

beforeEach(() => {
  mockFetch.mockReset()
  mockFetch.mockImplementation(url => {
    const target = String(url)
    const body = target.includes('/operation-questions/')
      ? operationQuestions
      : target.includes('/classes/')
        ? { classes: ['1', '2'] }
        : target.includes('/hex/cards/')
          ? { cards: [] }
          : target.includes('/units/')
            ? units
            : {}
    return Promise.resolve({ ok: true, json: async () => body })
  })
})

function Harness({ questionCount = 0, operations = [], choicePoints = 0, operationPoints = 0, ratio = {}, ratioAuto = false, selectedUnits = [] }) {
  const [sForm, setSForm] = useState({
    name: '测试小测', grade: '八年级', units: selectedUnits, duration: 20,
    question_count: questionCount, difficulty_ratio: ratio, difficulty_auto: ratioAuto, visible_classes: [],
    choice_points: choicePoints, operation_points: operationPoints,
    hex_enabled: true, hex_gold_rate: 33, hex_purple_rate: 17, hex_disabled_cards: [],
    operation_questions: operations,
  })
  const [sModal, setSModal] = useState({ open: true, mode: 'create', data: null })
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

describe('组卷弹窗 · 操作题', () => {
  it('列出本年级操作题并可按题型标注分值', async () => {
    render(<Harness />)
    expect(await screen.findByText('请把传感器与功能连线。')).toBeTruthy()
    expect(screen.getByText('按顺序排列数据流转。')).toBeTruthy()
    expect(screen.getByText('已选 0 道')).toBeTruthy()
    expect(screen.getAllByText('连线').length).toBeGreaterThan(0)
    expect(screen.getByText('排序')).toBeTruthy()
    expect(screen.getByText('单选')).toBeTruthy()
  })

  it('场景整包选入：点一次带进全部小题', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    expect(await screen.findByText('智慧校园')).toBeTruthy()
    // 场景组和散题组都可能是「2 题 · 6 分」，这里只确认场景组渲染出来了
    expect(screen.getAllByText('2 题 · 6 分').length).toBeGreaterThan(0)

    await user.click(screen.getByRole('button', { name: '选入整场' }))

    await waitFor(() => expect(screen.getByText(/已选 2 道 · 6 分/)).toBeTruthy())
    expect(screen.getByRole('button', { name: '取消整场' })).toBeTruthy()
    expect(screen.getByLabelText('操作题 201').checked).toBe(true)
    expect(screen.getByLabelText('操作题 202').checked).toBe(true)

    // 取消整场应把这一组全部退回
    await user.click(screen.getByRole('button', { name: '取消整场' }))
    await waitFor(() => expect(screen.getByText('已选 0 道')).toBeTruthy())
  })

  it('勾选操作题后自动关闭海克斯并提示', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    const checkbox = await screen.findByLabelText('操作题 101')

    await user.click(checkbox)

    await waitFor(() => expect(screen.getByText(/已选 1 道 · 4 分/)).toBeTruthy())
    expect(screen.getByText(/含操作题的小测会强制关闭海克斯抽卡/)).toBeTruthy()

    // 海克斯区默认折叠，展开后开关应是「关闭且禁用」
    await user.click(screen.getByRole('button', { name: /海克斯抽卡/ }))
    const hexSwitch = await screen.findByRole('checkbox', { name: /启用海克斯/ })
    expect(hexSwitch.disabled).toBe(true)
    expect(hexSwitch.checked).toBe(false)
  })

  it('0 道选择 + 0 道操作时不允许保存', async () => {
    render(<Harness questionCount={0} operations={[]} />)
    await screen.findByText('请把传感器与功能连线。')
    expect(screen.getByRole('button', { name: /^保存/ }).disabled).toBe(true)
  })

  it('纯操作题小测可以保存（无需关联小节）', async () => {
    render(<Harness questionCount={0} operations={[101]} />)
    await screen.findByText('请把传感器与功能连线。')
    expect(screen.getByRole('button', { name: /^保存/ }).disabled).toBe(false)
    expect(screen.getByText(/已选 1 道 · 4 分/)).toBeTruthy()
  })
})

describe('组卷弹窗 · 分值设置', () => {
  it('不填总分时按题库分值累加', async () => {
    render(<Harness questionCount={10} operations={[101]} />)
    await screen.findByText('请把传感器与功能连线。')
    // 选择题 10 × 2 + 连线 4 = 24
    expect(screen.getByText('卷面 24 分')).toBeTruthy()
    expect(screen.getByText('10 题，每题 2 分')).toBeTruthy()
    expect(screen.getByRole('button', { name: /11 题 · 24 分/ })).toBeTruthy()
  })

  it('选择题按总分等权平分', async () => {
    render(<Harness questionCount={10} operations={[]} choicePoints={80} />)
    await screen.findByText('请把传感器与功能连线。')
    expect(screen.getByText('10 题，每题 8 分')).toBeTruthy()
    expect(screen.getByText('卷面 80 分')).toBeTruthy()
    expect(screen.getByText('本场没有操作题')).toBeTruthy()
  })

  it('设了操作题总分后，小题分数按题库比例放大', async () => {
    const user = userEvent.setup()
    render(<Harness questionCount={0} operations={[101, 102]} />)
    await screen.findByText('请把传感器与功能连线。')
    // 未设总分时显示题库原值，设 20 分后按 4 : 2 分成 13.3 / 6.7
    expect(screen.getByText('已选 2 道 · 6 分')).toBeTruthy()

    const input = screen.getByLabelText('操作题总分')
    await user.clear(input)
    await user.type(input, '20')

    await waitFor(() => expect(screen.getByText(/已选 2 道 · 20 分/)).toBeTruthy())
    expect(screen.getByText('13.3分')).toBeTruthy()
    expect(screen.getByText('6.7分')).toBeTruthy()
    expect(screen.getByText('卷面 20 分')).toBeTruthy()
  })

  it('选择题与操作题总分相加得到卷面分', async () => {
    const user = userEvent.setup()
    render(<Harness questionCount={10} operations={[101]} choicePoints={80} />)
    await screen.findByText('请把传感器与功能连线。')

    const input = screen.getByLabelText('操作题总分')
    await user.clear(input)
    await user.type(input, '20')

    await waitFor(() => expect(screen.getByText('卷面 100 分')).toBeTruthy())
    expect(screen.getByRole('button', { name: /11 题 · 100 分/ })).toBeTruthy()
  })

  it('没有选择题时选择题总分不可编辑', async () => {
    render(<Harness questionCount={0} operations={[101]} />)
    await screen.findByText('请把传感器与功能连线。')
    expect(screen.getByLabelText('选择题总分').disabled).toBe(true)
    expect(screen.getByLabelText('操作题总分').disabled).toBe(false)
  })
})

describe('组卷弹窗 · 海克斯重复抽取开关', () => {
  it('默认不勾选，勾选后表单记录为 true', async () => {
    const user = userEvent.setup()
    render(<Harness questionCount={10} />)
    await user.click(screen.getByRole('button', { name: /海克斯抽卡/ }))

    const box = screen.getByLabelText(/允许重复抽取海克斯/)
    expect(box.checked).toBe(false)
    await user.click(box)
    expect(box.checked).toBe(true)
    expect(screen.getByText(/每次重做都会重新抽 1 张/)).toBeTruthy()
  })

  it('关掉「启用海克斯」后重复抽取也不可勾选', async () => {
    const user = userEvent.setup()
    render(<Harness questionCount={10} />)
    await user.click(screen.getByRole('button', { name: /海克斯抽卡/ }))

    const box = screen.getByLabelText(/允许重复抽取海克斯/)
    await user.click(box)
    expect(box.checked).toBe(true)

    await user.click(screen.getByLabelText(/启用海克斯$/))
    expect(box.disabled).toBe(true)
  })
})

describe('组卷弹窗 · 难度配比', () => {
  it('选择题数大于 0 时给出三档输入，并显示合计', async () => {
    render(<Harness questionCount={10} ratio={{ easy: 7, medium: 2, hard: 1 }} />)
    expect(await screen.findByLabelText('容易题数')).toBeTruthy()
    expect(screen.getByLabelText('中等题数').value).toBe('2')
    expect(screen.getByLabelText('困难题数').value).toBe('1')
    expect(screen.getByLabelText('难度配比合计').textContent).toBe('10 / 10 题')
    expect(screen.getByText('三档合计等于选择题数')).toBeTruthy()
  })

  it('纯操作题不显示难度配比', async () => {
    render(<Harness questionCount={0} operations={[101]} ratio={{}} />)
    await screen.findByText('请把传感器与功能连线。')
    expect(screen.queryByLabelText('容易题数')).toBeNull()
  })

  it('配比还是自动状态时，改题数按 7:2:1 重排', async () => {
    const user = userEvent.setup()
    render(<Harness questionCount={10} ratio={{ easy: 7, medium: 2, hard: 1 }} ratioAuto />)
    const countInput = await screen.findByLabelText('抽题数量')
    await user.clear(countInput)
    await user.type(countInput, '20')

    await waitFor(() => expect(screen.getByLabelText('容易题数').value).toBe('14'))
    expect(screen.getByLabelText('中等题数').value).toBe('4')
    expect(screen.getByLabelText('困难题数').value).toBe('2')
  })

  it('手动改过某一档后，再改题数不会覆盖老师的选择', async () => {
    const user = userEvent.setup()
    render(<Harness questionCount={10} ratio={{ easy: 7, medium: 2, hard: 1 }} ratioAuto />)
    const easyInput = await screen.findByLabelText('容易题数')
    await user.clear(easyInput)
    await user.type(easyInput, '5')

    const countInput = screen.getByLabelText('抽题数量')
    await user.clear(countInput)
    await user.type(countInput, '20')

    await waitFor(() => expect(screen.getByLabelText('抽题数量').value).toBe('20'))
    expect(screen.getByLabelText('容易题数').value).toBe('5')
    expect(screen.getByLabelText('中等题数').value).toBe('2')
  })

  it('点「按 7:2:1 重排」把配比按当前题数重新分配', async () => {
    const user = userEvent.setup()
    render(<Harness questionCount={10} ratio={{ easy: 10, medium: 0, hard: 0 }} />)
    await user.click(await screen.findByRole('button', { name: '按 7:2:1 重排' }))

    await waitFor(() => expect(screen.getByLabelText('容易题数').value).toBe('7'))
    expect(screen.getByLabelText('中等题数').value).toBe('2')
    expect(screen.getByLabelText('困难题数').value).toBe('1')
  })

  it('合计超过选择题数时给出错误提示', async () => {
    render(<Harness questionCount={5} ratio={{ easy: 4, medium: 2, hard: 1 }} />)
    expect(await screen.findByText(/超过选择题总数 5 题/)).toBeTruthy()
    expect(screen.getByLabelText('难度配比合计').textContent).toBe('7 / 5 题')
  })

  it('所选小节库存不足时提示会补足', async () => {
    render(<Harness questionCount={10} ratio={{ easy: 5, medium: 2, hard: 3 }} selectedUnits={[10]} />)
    // 该小节库存 easy 6 / medium 3 / hard 1，困难要 3 道不够
    expect(await screen.findByText(/题库 6 题/)).toBeTruthy()
    expect(screen.getByText(/题库 1 题 · 不够/)).toBeTruthy()
    expect(screen.getByText(/实际抽出可能与配比不一致/)).toBeTruthy()
  })
})
