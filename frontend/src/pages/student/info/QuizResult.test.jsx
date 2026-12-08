import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'

const mockGetResult = vi.fn()

vi.mock('react-router-dom', () => ({
  useParams: () => ({ sessionId: '123' }),
  Link: ({ children, to }) => <a href={to}>{children}</a>,
}))
vi.mock('../../../components/Navbar.jsx', () => ({ default: () => <div data-testid="navbar" /> }))
vi.mock('../../../api/info.js', () => ({ getInfoQuizResult: (...args) => mockGetResult(...args) }))
vi.mock('lucide-react', () => ({
  Loader: () => <span>loading</span>,
  ArrowLeft: () => <span>back</span>,
  Award: () => <span>award</span>,
}))

import QuizResult from './QuizResult.jsx'

const choiceReview = {
  item_id: 'wrong-1',
  position: 1,
  kind: 'choice',
  text: '错误题目',
  points: 10,
  earned: 0,
  ratio: 0,
  is_correct: false,
  explanation: '这里是错题解析',
  explanation_hidden: false,
  rows: [
    { label: 'A. 选项A', your: '', correct: '', ok: false, picked: false },
    { label: 'B. 选项B', your: 'B', correct: '', ok: false, picked: true },
    { label: 'C. 选项C', your: '', correct: 'C', ok: true, picked: false },
    { label: 'D. 选项D', your: '', correct: '', ok: false, picked: false },
  ],
}

const base = {
  quiz_title: '第一章小测',
  score: 50,
  correct_count: 1,
  total_count: 2,
  submitted_at: '2026-09-02T08:00:00Z',
  can_retry: true,
  legacy_record: false,
  analysis_available: true,
  question_results: [],
  question_reviews: [choiceReview],
}

const scenarioReview = (overrides) => ({
  item_id: 'op-1',
  position: 2,
  kind: 'match',
  text: '把子系统与功能连线。',
  scenario: { id: 1, name: '智慧校园', index: 1, question_count: 4 },
  points: 4,
  earned: 2,
  ratio: 0.5,
  is_correct: false,
  explanation: '门禁管身份识别。',
  explanation_hidden: false,
  rows: [
    { label: '门禁系统', your: '身份识别与放行', correct: '身份识别与放行', ok: true, picked: true },
    { label: '照明系统', your: '未作答', correct: '按光照自动调光', ok: false, picked: true },
  ],
  ...overrides,
})

describe('QuizResult 错题解析', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('user', JSON.stringify({ display_name: '学生' }))
    mockGetResult.mockResolvedValue(base)
  })

  it('shows score, correct count and the wrong question explanation', async () => {
    render(<QuizResult />)
    expect(await screen.findByText('第一章小测')).toBeInTheDocument()
    expect(screen.getByText('50')).toBeInTheDocument()
    expect(screen.getByText(/正确 1 题/)).toBeInTheDocument()
    expect(screen.getByText('错题解析')).toBeInTheDocument()
    expect(screen.getByText('错误题目')).toBeInTheDocument()
    expect(screen.getByText(/✓ 正确答案/)).toBeInTheDocument()
    expect(screen.getByText(/（你的选择）/)).toBeInTheDocument()
    expect(screen.getByText(/这里是错题解析/)).toBeInTheDocument()
  })

  it('puts every wrong question of one scenario into a single card', async () => {
    mockGetResult.mockResolvedValue({
      ...base,
      points: 14.35,
      max_points: 20,
      question_reviews: [
        scenarioReview({}),
        scenarioReview({
          item_id: 'op-2',
          position: 3,
          kind: 'order',
          text: '按刷卡流程排序。',
          scenario: { id: 1, name: '智慧校园', index: 2, question_count: 4 },
          points: 2,
          earned: 0,
          ratio: 0,
          is_correct: false,
          explanation: '先校验再放行。',
          rows: [{ label: '第 1 步', your: '上传', correct: '刷卡', ok: false, picked: true }],
        }),
      ],
    })
    render(<QuizResult />)
    await screen.findByText('错题解析')

    // 同一场景只出现一张卡，场景名只在卡头出现一次
    expect(screen.getAllByTestId('review-group-1')).toHaveLength(1)
    expect(screen.getAllByText('智慧校园')).toHaveLength(1)
    expect(screen.getByText(/共 4 小题 · 错 2 题/)).toBeInTheDocument()
    expect(screen.getByText(/失 4 分/)).toBeInTheDocument()
    // 卡里两道小题都在，序号沿用卷面
    expect(screen.getByTestId('review-item-2')).toBeInTheDocument()
    expect(screen.getByTestId('review-item-3')).toBeInTheDocument()
    expect(screen.getByText('第 1/4 小题')).toBeInTheDocument()
    expect(screen.getByText('第 2/4 小题')).toBeInTheDocument()
    expect(screen.getByText(/部分正确 · 2 \/ 4 分/)).toBeInTheDocument()
    expect(screen.getByText(/你的：未作答 正确：按光照自动调光/)).toBeInTheDocument()
  })

  it('keeps questions without a scenario in their own card', async () => {
    mockGetResult.mockResolvedValue({
      ...base,
      question_reviews: [
        scenarioReview({}),
        choiceReview,
      ],
    })
    render(<QuizResult />)
    await screen.findByText('错题解析')
    expect(screen.getByTestId('review-group-1')).toBeInTheDocument()
    expect(screen.getByTestId('review-solo-1')).toBeInTheDocument()
  })

  it('只列错题：做对的题不进错题解析', async () => {
    mockGetResult.mockResolvedValue({
      ...base,
      question_reviews: [
        scenarioReview({ is_correct: true, ratio: 1, earned: 4, explanation: '', explanation_hidden: true }),
        choiceReview,
      ],
    })
    render(<QuizResult />)
    await screen.findByText('错题解析')
    expect(screen.getByTestId('review-solo-1')).toBeInTheDocument()
    expect(screen.queryByTestId('review-group-1')).not.toBeInTheDocument()
    expect(screen.queryByText(/全对/)).not.toBeInTheDocument()
  })

  it('HTML 编程题整题做对也要展示，学生照每空答案核对', async () => {
    const htmlReview = {
      item_id: 'html-1',
      position: 6,
      kind: 'html_programming',
      text: '走近中国非遗（综合）',
      points: 10,
      earned: 10,
      ratio: 1,
      is_correct: true,
      explanation: '',
      explanation_hidden: true,
      rows: [
        { label: '① 标签页标题', your: '走近中国非遗', correct: '走近中国非遗', ok: true, picked: true },
        { label: '③ 剪纸图片路径', your: 'images/jianzhi.svg', correct: 'images/jianzhi.svg', ok: true, picked: true },
      ],
    }
    mockGetResult.mockResolvedValue({
      ...base,
      score: 100,
      correct_count: 1,
      total_count: 1,
      question_reviews: [htmlReview],
    })
    render(<QuizResult />)

    expect(await screen.findByText('题目解析')).toBeInTheDocument()
    expect(screen.getByText(/HTML 编程题附每空对照/)).toBeInTheDocument()
    expect(screen.getByTestId('review-item-6')).toBeInTheDocument()
    expect(screen.getByText('images/jianzhi.svg')).toBeInTheDocument()
  })

  it('says so when nothing is wrong', async () => {
    mockGetResult.mockResolvedValue({
      ...base,
      score: 100,
      correct_count: 2,
      question_reviews: [
        scenarioReview({ is_correct: true, ratio: 1, earned: 4, explanation: '', explanation_hidden: true }),
      ],
    })
    render(<QuizResult />)
    expect(await screen.findByText(/本次小测全部答对，没有错题/)).toBeInTheDocument()
    expect(screen.queryByText('错题解析')).not.toBeInTheDocument()
  })

  it('offers another attempt while the quiz remains open', async () => {
    render(<QuizResult />)
    await screen.findByText('第一章小测')
    expect(screen.getByRole('link', { name: '再做一次' })).toHaveAttribute('href', '/student/quiz/123')
    expect(screen.getByText('返回列表')).toBeInTheDocument()
  })

  it('shows only the posted prismatic and classmate rewards', async () => {
    mockGetResult.mockResolvedValue({
      ...base,
      quiz_points: '25.0',
      hex: {
        card: { name: '五倍加奖', rarity: 'prismatic' },
        bonus_points: '250.0',
        classmate_points: '20.0',
      },
    })
    render(<QuizResult />)
    expect(await screen.findByText(/彩色海克斯奖励已到账.*\+250 积分/)).toBeInTheDocument()
    expect(screen.getByText(/全班同喜奖励已到账.*\+20 积分/)).toBeInTheDocument()
    expect(screen.getByText('本次小测积分 +25')).toBeInTheDocument()
    expect(screen.getByText(/重做提分只补差额/)).toBeInTheDocument()
  })

  it('does not offer another attempt after the quiz is closed', async () => {
    mockGetResult.mockResolvedValue({ ...base, can_retry: false })
    render(<QuizResult />)
    await screen.findByText('第一章小测')
    expect(screen.queryByRole('link', { name: '再做一次' })).not.toBeInTheDocument()
  })

  it('explains when a legacy result cannot reconstruct analysis', async () => {
    mockGetResult.mockResolvedValue({ ...base, legacy_record: true, analysis_available: false, question_results: [], question_reviews: [] })
    render(<QuizResult />)
    expect(await screen.findByText(/逐题解析无法可靠还原/)).toBeInTheDocument()
  })
})

describe('QuizResult 金色鸡肋装饰', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('user', JSON.stringify({ display_name: '学生' }))
  })

  const withHex = (card, extra = {}) => ({
    ...base,
    hex: { card: { rarity: 'gold', ...card }, ...extra },
  })

  it('金色印章：分数旁多一枚「已完成」金印', async () => {
    mockGetResult.mockResolvedValue(withHex({ id: 'gold_seal', name: '金色印章' }))
    render(<QuizResult />)
    expect(await screen.findByLabelText('已完成印章')).toBeInTheDocument()
  })

  it('交卷礼花：渲染一簇装饰纸片', async () => {
    mockGetResult.mockResolvedValue(withHex({ id: 'confetti', name: '交卷礼花' }))
    const { container } = render(<QuizResult />)
    await screen.findByText('第一章小测')
    expect(container.querySelector('.hex-confetti')).toBeTruthy()
    expect(container.querySelectorAll('.hex-confetti i')).toHaveLength(14)
  })

  it('幸运数字：显示抽卡时定下的数字', async () => {
    mockGetResult.mockResolvedValue(withHex({ id: 'lucky_number', name: '幸运数字' }, { lucky_number: 42 }))
    render(<QuizResult />)
    expect(await screen.findByText(/今日幸运数字/)).toBeInTheDocument()
    expect(screen.getByText('42')).toBeInTheDocument()
  })

  it('其他卡不会渲染这些装饰', async () => {
    mockGetResult.mockResolvedValue(withHex({ id: 'energy_bar', name: '满格能量' }))
    const { container } = render(<QuizResult />)
    await screen.findByText('第一章小测')
    expect(container.querySelector('.hex-confetti')).toBeNull()
    expect(screen.queryByLabelText('已完成印章')).not.toBeInTheDocument()
  })
})
