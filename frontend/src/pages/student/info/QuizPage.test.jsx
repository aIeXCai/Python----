import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

const mockNavigate = vi.fn()
const mockStart = vi.fn()
const mockSave = vi.fn()
const mockSubmit = vi.fn()
const mockProtectQuestion = vi.fn()
const mockUseHex = vi.fn()
const mockSetContext = vi.fn()
const mockSetDisabled = vi.fn()
const mockClose = vi.fn()

vi.mock('react-router-dom', () => ({
  useParams: () => ({ sessionId: '123' }),
  useNavigate: () => mockNavigate,
  Link: ({ children, to }) => <a href={to}>{children}</a>,
}))

vi.mock('../../../api/info.js', () => ({
  startInfoQuizAttempt: (...args) => mockStart(...args),
  saveInfoQuizAnswers: (...args) => mockSave(...args),
  submitInfoQuizAttempt: (...args) => mockSubmit(...args),
  skipInfoQuizHexQuestion: (...args) => mockProtectQuestion(...args),
  useInfoQuizHex: (...args) => mockUseHex(...args),
}))

vi.mock('../../../contexts/ChatContext.jsx', () => ({
  useChat: () => ({ setContext: mockSetContext, setDisabled: mockSetDisabled, close: mockClose }),
}))

vi.mock('../../../components/Navbar.jsx', () => ({ default: () => <div data-testid="navbar" /> }))
vi.mock('lucide-react', () => ({
  Loader: () => <span>loading</span>,
  Clock: () => <span>clock</span>,
  ChevronLeft: () => <span>left</span>,
  ChevronRight: () => <span>right</span>,
}))

import QuizPage from './QuizPage.jsx'

const attemptData = {
  attempt_id: 9,
  status: 'in_progress',
  revision: 2,
  server_time: '2026-09-02T08:00:00Z',
  deadline_at: '2099-09-02T08:20:00Z',
  remaining_seconds: 1200,
  saved_answers: { 'item-1': 'B' },
  quiz: { id: 123, title: '可信小测', num_questions: 2, time_limit: 20 },
  questions: [
    { item_id: 'item-1', position: 1, text: '第一题', options: { A: '选项A1', B: '选项B1', C: '选项C1', D: '选项D1' } },
    { item_id: 'item-2', position: 2, text: '第二题', options: { A: '选项A2', B: '选项B2', C: '选项C2', D: '选项D2' } },
  ],
}

describe('QuizPage stage 4 attempt flow', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('user', JSON.stringify({ display_name: '学生', grade: '七年级', class_num: '1' }))
    mockStart.mockResolvedValue(attemptData)
    mockSave.mockResolvedValue({ revision: 3, saved_answers: { 'item-1': 'A' } })
    mockSubmit.mockResolvedValue({ score: 50, total_count: 2, correct_count: 1 })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('starts/resumes a server attempt and restores saved answers', async () => {
    render(<QuizPage />)
    expect(await screen.findByText('可信小测')).toBeInTheDocument()
    expect(mockStart).toHaveBeenCalledWith('123')
    const optionB = screen.getByRole('button', { name: /B.*选项B1/ })
    expect(optionB.style.background).not.toBe('rgb(255, 255, 255)')
  })

  it('autosaves display letters without sending answer mappings', async () => {
    render(<QuizPage />)
    await screen.findByText('可信小测')
    fireEvent.click(screen.getByRole('button', { name: /A.*选项A1/ }))
    await waitFor(() => expect(mockSave).toHaveBeenCalled(), { timeout: 1500 })
    const [, payload] = mockSave.mock.calls[0]
    expect(payload).toEqual(expect.objectContaining({ attempt_id: 9, revision: 2 }))
    expect(payload.answers['item-1']).toBe('A')
    expect(payload).not.toHaveProperty('shuffled_orders')
    expect(payload).not.toHaveProperty('correct_answer')
  })

  it('submits the fixed attempt then immediately navigates to the existing result page', async () => {
    render(<QuizPage />)
    await screen.findByText('可信小测')
    fireEvent.click(screen.getByRole('button', { name: /下一题/ }))
    fireEvent.click(screen.getByRole('button', { name: /C.*选项C2/ }))
    fireEvent.click(screen.getByRole('button', { name: '提交小测' }))
    await waitFor(() => expect(mockSubmit).toHaveBeenCalled())
    const [, payload] = mockSubmit.mock.calls[0]
    expect(payload.attempt_id).toBe(9)
    expect(payload.answers).toEqual(expect.objectContaining({ 'item-1': 'B', 'item-2': 'C' }))
    expect(mockNavigate).toHaveBeenCalledWith('/student/quiz-result/123')
  })

  it('uses a keepalive save when the page is being left', async () => {
    render(<QuizPage />)
    await screen.findByText('可信小测')
    fireEvent.click(screen.getByRole('button', { name: /A.*选项A1/ }))
    window.dispatchEvent(new Event('pagehide'))
    await waitFor(() => expect(mockSave).toHaveBeenCalled())
    expect(mockSave.mock.calls[0][2]).toEqual({ keepalive: true })
  })

  it('lets a protected question stay blank without an unanswered warning', async () => {
    mockStart.mockResolvedValue({
      ...attemptData,
      hex: { card: { id: 'skip_one', name: '跳过一题', rarity: 'purple' }, effects: {} },
    })
    mockProtectQuestion.mockResolvedValue({ skip_positions: [2] })
    render(<QuizPage />)
    await screen.findByText('可信小测')
    fireEvent.click(screen.getByRole('button', { name: /下一题/ }))
    fireEvent.click(screen.getByRole('button', { name: '保护第 2 题' }))
    expect(await screen.findByRole('button', { name: '第 2 题，已保护' })).toBeInTheDocument()
    expect(mockProtectQuestion).toHaveBeenCalledWith('123', 2)
    fireEvent.click(screen.getByRole('button', { name: '提交小测' }))
    await waitFor(() => expect(mockSubmit).toHaveBeenCalled())
    expect(window.confirm).not.toHaveBeenCalled()
    expect(mockSubmit.mock.calls[0][1].answers).toEqual({ 'item-1': 'B' })
  })

  it('restores a backup, clears it when it becomes the main answer, and saves another', async () => {
    mockStart.mockResolvedValue({
      ...attemptData,
      hex: {
        card: { id: 'double_insurance', name: '双选保险', rarity: 'purple' },
        effects: { backup_answers: { 'item-1': 'C' } },
      },
    })
    render(<QuizPage />)
    await screen.findByRole('button', { name: '第 1 题，已保险' })
    fireEvent.click(screen.getByRole('button', { name: /选项C1.*备选/ }))
    expect(screen.queryByText('备选', { exact: true })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '添加备选' }))
    fireEvent.click(screen.getByRole('button', { name: /选项D1/ }))
    expect(screen.getByRole('button', { name: /选项D1.*备选/ })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /下一题/ }))
    fireEvent.click(screen.getByRole('button', { name: '提交小测' }))
    await waitFor(() => expect(mockSubmit).toHaveBeenCalled())
    expect(mockSave.mock.calls[0][1]).toMatchObject({
      answers: { 'item-1': 'C' }, backup_answers: { 'item-1': 'D' },
    })
    expect(mockSubmit.mock.calls[0][1].backup_answers).toEqual({ 'item-1': 'D' })
  })

  it('saves pending answers before checking and marks the returned question', async () => {
    mockStart.mockResolvedValue({
      ...attemptData,
      hex: { card: { id: 'red_alert', name: '红色警报', rarity: 'purple' }, effects: {} },
    })
    mockUseHex.mockResolvedValue({
      revision: 4, hex: { effects: { interaction: { review: { item_id: 'item-1', answered_count: 1 } } } },
    })
    render(<QuizPage />)
    await screen.findByText('可信小测')
    fireEvent.click(screen.getByRole('button', { name: /选项A1/ }))
    fireEvent.click(screen.getByRole('button', { name: '检查已答题目' }))
    expect(await screen.findByRole('button', { name: '第 1 题，待复查' })).toBeInTheDocument()
    expect(mockUseHex).toHaveBeenCalledWith('123', { attempt_id: 9, revision: 3, item_ids: [] })
    expect(mockSave.mock.invocationCallOrder[0]).toBeLessThan(mockUseHex.mock.invocationCallOrder[0])
  })

  it('updates the paper and clears only the replaced answer after a confirmed swap', async () => {
    mockStart.mockResolvedValue({
      ...attemptData,
      saved_answers: { 'item-1': 'B', 'item-2': 'C' },
      hex: {
        card: { id: 'same_tier_swap', name: '换题令', rarity: 'purple' },
        swap_offer: { item_ids: ['item-1'], max_count: 1 },
      },
    })
    mockUseHex.mockResolvedValue({
      revision: 3,
      hex: { effects: { interaction: { replaced_positions: [1] } }, swap_offer: null },
      questions: [{ ...attemptData.questions[0], item_id: 'spare', text: '新的备用题' }, attemptData.questions[1]],
      saved_answers: { 'item-2': 'C' },
    })
    render(<QuizPage />)
    fireEvent.click(await screen.findByRole('button', { name: '选本题换题' }))
    fireEvent.click(screen.getByRole('button', { name: '确认换题' }))
    expect(await screen.findByText('新的备用题')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '第 1 题，已换题' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /下一题/ }))
    fireEvent.click(screen.getByRole('button', { name: '提交小测' }))
    await waitFor(() => expect(mockSubmit).toHaveBeenCalled())
    expect(mockSubmit.mock.calls[0][1]).toMatchObject({ revision: 3, answers: { 'item-2': 'C' } })
    expect(mockSubmit.mock.calls[0][1].answers).not.toHaveProperty('item-1')
  })

  it('uses the last stand reserve instead of submitting at the original deadline', async () => {
    const now = Date.now()
    mockStart.mockResolvedValue({
      ...attemptData,
      server_time: new Date(now).toISOString(),
      deadline_at: new Date(now + 90500).toISOString(),
      hex: {
        card: { id: 'last_stand', name: '最后一搏', rarity: 'purple' },
        effects: { original_deadline_at: new Date(now + 500).toISOString(), extra_seconds: 90 },
      },
    })
    render(<QuizPage />)
    expect(await screen.findByText('倒计时归零时自动续 90 秒。')).toBeInTheDocument()
    expect(await screen.findByText('最后一搏已触发，当前为续时倒计时。', {}, { timeout: 2000 })).toBeInTheDocument()
    expect(mockSubmit).not.toHaveBeenCalled()
  })

  it('disables the in-platform AI while mounted and restores it on unmount', async () => {
    const { unmount } = render(<QuizPage />)
    await screen.findByText('可信小测')
    expect(mockSetContext).toHaveBeenCalledWith(null)
    expect(mockSetDisabled).toHaveBeenCalledWith(true, expect.stringContaining('正式小测'))
    expect(mockClose).toHaveBeenCalled()
    unmount()
    expect(mockSetDisabled).toHaveBeenLastCalledWith(false)
  })

  it('redirects completed attempts to the result page', async () => {
    const error = Object.assign(new Error('已完成'), {
      code: 'attempt_completed', data: { result_available: true },
    })
    mockStart.mockRejectedValue(error)
    render(<QuizPage />)
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('/student/quiz-result/123', { replace: true }))
  })
})
