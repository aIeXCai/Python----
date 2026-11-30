import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

const mockNavigate = vi.fn()
const mockStart = vi.fn()
const mockSave = vi.fn()
const mockSubmit = vi.fn()

vi.mock('react-router-dom', () => ({
  useParams: () => ({ sessionId: '321' }),
  useNavigate: () => mockNavigate,
  Link: ({ children, to }) => <a href={to}>{children}</a>,
}))

vi.mock('../../../api/info.js', () => ({
  startInfoQuizAttempt: (...args) => mockStart(...args),
  saveInfoQuizAnswers: (...args) => mockSave(...args),
  submitInfoQuizAttempt: (...args) => mockSubmit(...args),
  skipInfoQuizHexQuestion: vi.fn(),
  clearInfoQuizHexSkip: vi.fn(),
  drawInfoQuizHex: vi.fn(),
  optInInfoQuizHex: vi.fn(),
  useInfoQuizHex: vi.fn(),
}))

// 必须用稳定的函数引用：ChatContext 的值进 useEffect 依赖，每次渲染新建会让加载副作用反复重跑
const { chatStub } = vi.hoisted(() => ({
  chatStub: { setContext: vi.fn(), setDisabled: vi.fn(), close: vi.fn() },
}))

vi.mock('../../../contexts/ChatContext.jsx', () => ({
  useChat: () => chatStub,
}))

vi.mock('../../../components/Navbar.jsx', () => ({ default: () => <div data-testid="navbar" /> }))
vi.mock('lucide-react', () => ({
  Loader: () => <span>loading</span>,
  Clock: () => <span>clock</span>,
  ChevronLeft: () => <span>left</span>,
  ChevronRight: () => <span>right</span>,
  Star: () => <span>star</span>,
}))

import QuizPage from './QuizPage.jsx'

const attemptData = {
  attempt_id: 77,
  status: 'in_progress',
  revision: 1,
  server_time: '2026-11-29T08:00:00Z',
  deadline_at: null,
  remaining_seconds: null,
  saved_answers: {},
  quiz: { id: 321, title: '智慧校园操作题', num_questions: 2, time_limit: null },
  questions: [
    {
      item_id: 'op-match',
      position: 1,
      kind: 'match',
      text: '请把智慧校园子系统与它的主要功能连线。',
      score: 7.3,
      left: [{ id: 'L1', text: '门禁系统' }, { id: 'L2', text: '照明系统' }],
      right: [{ id: 'R1', text: '身份识别' }, { id: 'R2', text: '智能调光' }],
      scenario: { id: 5, name: '智慧校园', intro: '学校要做一次智慧校园改造。', question_count: 2, index: 1 },
    },
    {
      item_id: 'op-order',
      position: 2,
      kind: 'order',
      text: '请按学生刷卡进校的正确流程排序。',
      score: 3.6,
      steps: [{ id: 'S1', text: '刷卡' }, { id: 'S2', text: '系统校验' }],
      scenario: { id: 5, name: '智慧校园', intro: '', question_count: 2, index: 2 },
    },
  ],
}

describe('QuizPage 操作题作答', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('user', JSON.stringify({ display_name: '学生', grade: '八年级', class_num: '1' }))
    mockStart.mockResolvedValue(attemptData)
    mockSave.mockResolvedValue({ revision: 2, saved_answers: {} })
    mockSubmit.mockResolvedValue({ score: 70, total_count: 2, correct_count: 1 })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('同场景的四道小题摊在同一页，抬头显示共几小题', async () => {
    render(<QuizPage />)
    expect(await screen.findByText('智慧校园操作题')).toBeInTheDocument()
    expect(screen.getByText('共 2 小题')).toBeInTheDocument()
    expect(screen.getByText(/学校要做一次智慧校园改造/)).toBeInTheDocument()
    // 两道小题同时可见，不需要翻页
    expect(screen.getByText('请把智慧校园子系统与它的主要功能连线。')).toBeInTheDocument()
    expect(screen.getByText('请按学生刷卡进校的正确流程排序。')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /下一题/ })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /门禁系统/ }))
    fireEvent.click(screen.getByRole('button', { name: /智能调光/ }))

    await waitFor(() => expect(mockSave).toHaveBeenCalled(), { timeout: 2000 })
    const [, payload] = mockSave.mock.calls.at(-1)
    expect(payload.answers['op-match']).toEqual({ L1: 'R2' })
  })

  it('排序题加载时预填展示顺序，提交时按数组上报', async () => {
    render(<QuizPage />)
    await screen.findByText('智慧校园操作题')
    // 排序题一进来就有默认答案，进度里算已答；连线还没连则不算
    expect(screen.getByText('1 / 2 已答')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '第 1 项下移' }))
    await waitFor(() => expect(mockSave).toHaveBeenCalled(), { timeout: 2000 })
    expect(mockSave.mock.calls.at(-1)[1].answers['op-order']).toEqual(['S2', 'S1'])

    fireEvent.click(screen.getByRole('button', { name: '提交小测' }))
    await waitFor(() => expect(mockSubmit).toHaveBeenCalled())
    const [, payload] = mockSubmit.mock.calls.at(-1)
    expect(payload.answers['op-order']).toEqual(['S2', 'S1'])
  })

  it('连线只连一对时仍提示有未答题目', async () => {
    render(<QuizPage />)
    await screen.findByText('智慧校园操作题')
    fireEvent.click(screen.getByRole('button', { name: /门禁系统/ }))
    fireEvent.click(screen.getByRole('button', { name: /智能调光/ }))
    // 排序题进入时就带着默认答案，所以只剩"连线没连满"这一题未答
    fireEvent.click(screen.getByRole('button', { name: '提交小测' }))
    await waitFor(() => expect(window.confirm).toHaveBeenCalled())
    expect(window.confirm.mock.calls[0][0]).toContain('1 题未作答')
  })

  it('选择题在前、场景在后时，按钮按页翻，不把场景拆成四页', async () => {
    mockStart.mockResolvedValue({
      ...attemptData,
      quiz: { ...attemptData.quiz, num_questions: 3 },
      questions: [
        {
          item_id: 'choice-1',
          position: 1,
          kind: 'choice',
          text: '采集教室温湿度用哪种设备？',
          score: 2,
          options: { A: '摄像头', B: '温湿度传感器' },
        },
        ...attemptData.questions,
      ],
    })
    render(<QuizPage />)
    await screen.findByText('智慧校园操作题')
    expect(screen.getByText('第 1 / 2 页')).toBeInTheDocument()
    expect(screen.queryByText(/本页/)).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /下一题/ }))
    expect(await screen.findByText(/第 2 \/ 2 页/)).toBeInTheDocument()
    expect(screen.getByText(/本页 2 小题/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '提交小测' })).toBeInTheDocument()
  })
})
