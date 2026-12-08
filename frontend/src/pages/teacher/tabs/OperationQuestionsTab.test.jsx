/**
 * OperationQuestionsTab 行为测试：场景列表、场景内一次出多题、散题、导入。
 * 运行: cd frontend && npx vitest run src/pages/teacher/tabs/OperationQuestionsTab.test.jsx
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('lucide-react', () => ({
  ArrowLeftRight: () => <span>arrow</span>,
  Check: () => <span>check</span>,
  ChevronDown: () => <span>down</span>,
  ChevronUp: () => <span>up</span>,
  CircleDot: () => <span>dot</span>,
  Code2: () => <span>code</span>,
  Edit2: () => <span>edit</span>,
  FileText: () => <span>file</span>,
  Layers: () => <span>layers</span>,
  ListOrdered: () => <span>order</span>,
  Loader: () => <span>loader</span>,
  Plus: () => <span>plus</span>,
  Trash2: () => <span>trash</span>,
  Upload: () => <span>upload</span>,
  X: () => <span>x</span>,
  ImagePlus: () => <span>image</span>,
}))

vi.mock('../../../api/info.js', () => ({
  listOperationQuestions: vi.fn(),
  createOperationQuestion: vi.fn(),
  updateOperationQuestion: vi.fn(),
  deleteOperationQuestion: vi.fn(),
  importOperationQuestions: vi.fn(),
  uploadQuestionImageMarkdown: vi.fn(),
  listOperationScenarios: vi.fn(),
  createOperationScenario: vi.fn(),
  updateOperationScenario: vi.fn(),
  deleteOperationScenario: vi.fn(),
  inspectHtmlTemplate: vi.fn(),
  createHtmlProgrammingQuestion: vi.fn(),
  updateHtmlProgrammingQuestion: vi.fn(),
}))

import OperationQuestionsTab from './OperationQuestionsTab.jsx'
import {
  listOperationQuestions, listOperationScenarios, createOperationScenario,
  updateOperationScenario, deleteOperationQuestion,
} from '../../../api/info.js'

const units = [{
  id: 1,
  name: 'operation_review',
  display_name: '操作题专项（结业复习）',
  grade: '七年级',
  operation_question_count: 5,
  operation_scenario_count: 1,
  question_count: 0,
  sections: [{
    id: 2, name: 'operation_iot', display_name: '物联网',
    operation_question_count: 5, operation_scenario_count: 1,
  }],
}]

const scenarios = [{
  id: 5,
  unit: 2,
  unit_code: 'operation_iot',
  unit_name: '物联网',
  grade: '七年级',
  name: '智慧校园',
  intro: '某校要建设智慧校园，请完成下列任务。',
  order: 0,
  question_count: 4,
  total_score: 11,
  kind_summary: { single_choice: 1, match: 1, choice_match: 1, order: 1 },
  questions: [
    {
      id: 21, kind: 'single_choice', unit_code: 'operation_iot', text: '采集温湿度用哪种设备？',
      score: 2, difficulty: 'easy', payload_json: { options: ['摄像头', '温湿度传感器'] },
      answer_json: { correct: 1 },
    },
    {
      id: 22, kind: 'match', unit_code: 'operation_iot', text: '请把子系统与功能连线。',
      score: 4, difficulty: 'medium',
      payload_json: { left: ['门禁', '照明'], right: ['身份识别', '智能调光'] },
      answer_json: { right_for_left: [0, 1] },
    },
  ],
}]

const looseItems = [{
  id: 12, kind: 'order', unit_code: 'operation_iot', unit_name: '物联网', grade: '七年级',
  difficulty: 'easy', text: '按顺序排列数据流转。', score: 2, subitem_count: 3,
  payload_json: { steps: ['采集', '传输', '分析'] }, answer_json: { order: [0, 1, 2] },
  scenario: null,
}]

beforeEach(() => {
  vi.clearAllMocks()
  global.fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => units })
  listOperationScenarios.mockResolvedValue(scenarios)
  listOperationQuestions.mockResolvedValue(looseItems)
})

function renderTab() {
  return render(<OperationQuestionsTab API="/api" headers={{}} initialGrade="七年级" />)
}

describe('OperationQuestionsTab', () => {
  it('按场景列出题目，散题单独分组', async () => {
    renderTab()
    expect(await screen.findByText('智慧校园')).toBeTruthy()
    expect(screen.getByText('某校要建设智慧校园，请完成下列任务。')).toBeTruthy()
    expect(screen.getByText(/共 1 个场景 · 5 道题/)).toBeTruthy()
    expect(screen.getByText('未归入场景的散题')).toBeTruthy()
    expect(screen.getByText('按顺序排列数据流转。')).toBeTruthy()
    // 场景卡片里能看到小题数与小节
    expect(screen.getAllByText('物联网').length).toBeGreaterThan(0)
  })

  it('新建场景默认摆好 4 道小题（单选/连线/匹配/排序）', async () => {
    const user = userEvent.setup()
    renderTab()
    await screen.findByText('智慧校园')

    await user.click(screen.getByRole('button', { name: /新建场景/ }))
    expect(screen.getByText('一个场景 = 一场考试里的一个大题，下面可以挂多道小题')).toBeTruthy()
    expect(screen.getByText('第 1 题')).toBeTruthy()
    expect(screen.getByText('第 4 题')).toBeTruthy()
    expect(screen.getByRole('button', { name: /保存场景（0\/4 题）/ })).toBeTruthy()
  })

  it('一张小题都没填时提示，不会提交', async () => {
    const user = userEvent.setup()
    renderTab()
    await screen.findByText('智慧校园')

    await user.click(screen.getByRole('button', { name: /新建场景/ }))
    await user.type(screen.getByPlaceholderText('例如：智慧校园'), '智慧农业')
    await user.click(screen.getByRole('button', { name: /保存场景/ }))

    expect(await screen.findByText('至少要填一道小题')).toBeTruthy()
    expect(createOperationScenario).not.toHaveBeenCalled()
  })

  it('只填了一部分小题时，空卡自动丢弃，只提交已填的题', async () => {
    const user = userEvent.setup()
    createOperationScenario.mockResolvedValue({ id: 6 })
    renderTab()
    await screen.findByText('智慧校园')

    await user.click(screen.getByRole('button', { name: /新建场景/ }))
    await user.type(screen.getByPlaceholderText('例如：智慧校园'), '智慧农业')
    await user.type(screen.getAllByPlaceholderText(/请输入题干/)[0], '监测土壤湿度用哪种传感器？')
    await user.type(screen.getByPlaceholderText('选项 A'), '光敏传感器')
    await user.type(screen.getByPlaceholderText('选项 B'), '土壤湿度传感器')
    await user.type(screen.getByPlaceholderText('选项 C'), '声音传感器')
    await user.type(screen.getByPlaceholderText('选项 D'), '气压传感器')
    await user.click(screen.getAllByRole('radio')[0])
    expect(screen.getByRole('button', { name: /保存场景（1\/4 题）/ })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: /保存场景/ }))

    await waitFor(() => expect(createOperationScenario).toHaveBeenCalled())
    const body = createOperationScenario.mock.calls[0][0]
    expect(body.name).toBe('智慧农业')
    expect(body.questions).toHaveLength(1)
    expect(body.questions[0].kind).toBe('single_choice')
    expect(body.questions[0].payload.options).toEqual(['光敏传感器', '土壤湿度传感器', '声音传感器', '气压传感器'])
  })

  it('编辑场景时回填名称并整包提交', async () => {
    const user = userEvent.setup()
    updateOperationScenario.mockResolvedValue({ id: 5 })
    renderTab()
    await screen.findByText('智慧校园')

    await user.click(screen.getByRole('button', { name: /编辑场景/ }))
    const nameInput = screen.getByDisplayValue('智慧校园')
    await user.clear(nameInput)
    await user.type(nameInput, '智慧校园（改）')
    await user.click(screen.getByRole('button', { name: /保存场景/ }))

    await waitFor(() => expect(updateOperationScenario).toHaveBeenCalled())
    const [id, body] = updateOperationScenario.mock.calls[0]
    expect(id).toBe(5)
    expect(body.name).toBe('智慧校园（改）')
    expect(body.unit).toBe('operation_iot')
    // 场景内已有的小题要带 id 一起提交，后端据此更新而不是重建
    expect(body.questions.map(item => item.id)).toEqual([21, 22])
  })

  it('删除散题前确认，确认后调用接口', async () => {
    const user = userEvent.setup()
    deleteOperationQuestion.mockResolvedValue({ detail: 'ok' })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderTab()
    await screen.findByText('智慧校园')

    await user.click(screen.getAllByTitle('删除')[0])
    await waitFor(() => expect(deleteOperationQuestion).toHaveBeenCalledWith(12))
  })
})
