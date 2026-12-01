import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within, act } from '@testing-library/react'

const mockNavigate = vi.fn()
const mockStart = vi.fn()
const mockSave = vi.fn()
const mockSubmit = vi.fn()
const mockProtectQuestion = vi.fn()
const mockUseHex = vi.fn()
const mockDrawHex = vi.fn()
const mockShuffleHex = vi.fn()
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
  clearInfoQuizHexSkip: vi.fn(),
  useInfoQuizHex: (...args) => mockUseHex(...args),
  drawInfoQuizHex: (...args) => mockDrawHex(...args),
  shuffleInfoQuizHex: (...args) => mockShuffleHex(...args),
  optInInfoQuizHex: vi.fn(),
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


const mehAttempt = (cardId, extra = {}) => ({
  ...attemptData,
  saved_answers: {},
  questions: [
    {
      item_id: 'item-1', position: 1, text: '第一题',
      options: { A: '短', B: '很长的选项文字', C: '中', D: '中等' },
    },
  ],
  hex: {
    enabled: true, opted_in: true, effects: {},
    card: { id: cardId, name: cardId, rarity: 'gold', effect: '' },
    ...extra,
  },
})

describe('QuizPage 金色鸡肋装饰', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('user', JSON.stringify({ display_name: '学生', grade: '七年级', class_num: '1' }))
  })

  it('语感提示：给最长的选项挂一枚标记', async () => {
    mockStart.mockResolvedValue(mehAttempt('gut_feeling'))
    render(<QuizPage />)
    await screen.findByText('可信小测')
    const longest = screen.getByRole('button', { name: /B.*很长的选项文字/ })
    expect(within(longest).getByText('语感标')).toBeInTheDocument()
    // 只有最长的那个带标记
    expect(screen.getAllByText('语感标')).toHaveLength(1)
  })

  it('金边题号：题号带上金色描边', async () => {
    mockStart.mockResolvedValue(mehAttempt('gold_numbers'))
    render(<QuizPage />)
    await screen.findByText('可信小测')
    const number = screen.getByText('Q1.')
    expect(number.style.border).toContain('1.5px solid')
  })

  it('满格能量：进度条换成金色能量条', async () => {
    mockStart.mockResolvedValue(mehAttempt('energy_bar'))
    const { container } = render(<QuizPage />)
    await screen.findByText('可信小测')
    expect(container.querySelector('.hex-energy-fill')).toBeTruthy()
  })

  it('普通场次不渲染这些装饰', async () => {
    mockStart.mockResolvedValue({ ...attemptData, saved_answers: {} })
    const { container } = render(<QuizPage />)
    await screen.findByText('可信小测')
    expect(container.querySelector('.hex-energy-fill')).toBeNull()
    expect(screen.queryByText('语感标')).not.toBeInTheDocument()
    expect(screen.getByText('Q1.').style.border).toBe('')
  })
})


const grayAttempt = (cardId, params = {}, extra = {}) => ({
  ...attemptData,
  saved_answers: {},
  questions: [
    {
      item_id: 'item-1', position: 1, text: '第一题',
      options: { A: '选项A1', B: '选项B1', C: '选项C1', D: '选项D1' },
    },
  ],
  hex: {
    enabled: true, opted_in: true, effects: {},
    card: { id: cardId, name: cardId, rarity: 'gray', effect: '', params },
    ...extra,
  },
})

describe('QuizPage 灰色干扰卡', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('user', JSON.stringify({ display_name: '学生', grade: '七年级', class_num: '1' }))
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('手滑：前三次点击被躲开，第四次才选中', async () => {
    mockStart.mockResolvedValue(grayAttempt('slip', { dodges: 3 }))
    render(<QuizPage />)
    await screen.findByText('可信小测')
    const option = screen.getByRole('button', { name: /A.*选项A1/ })

    for (let index = 0; index < 3; index += 1) {
      fireEvent.pointerDown(option)
      fireEvent.click(option)
      expect(option).toHaveAttribute('aria-pressed', 'false')
      // 躲闪之间有 450ms 节流窗口，等过去才能再躲一次
      await act(async () => {
        await new Promise(resolve => { setTimeout(resolve, 520) })
      })
    }

    fireEvent.pointerDown(option)
    fireEvent.click(option)
    expect(option).toHaveAttribute('aria-pressed', 'true')
  }, 10000)

  it('错题洗牌：到点自动换题、清空该题答案并给出提示', async () => {
    mockStart.mockResolvedValue(grayAttempt('wrong_shuffle', { interval: 0.05 }))
    mockShuffleHex.mockResolvedValue({
      shuffle: { replaced: true, position: 1, item_id: 'item-9', used: 1, remaining: 7 },
      revision: 3,
      questions: [
        {
          item_id: 'item-9', position: 1, text: '换进来的新题',
          options: { A: '新A', B: '新B', C: '新C', D: '新D' },
        },
      ],
      saved_answers: {},
    })
    render(<QuizPage />)
    await screen.findByText('第一题')
    await waitFor(() => expect(mockShuffleHex).toHaveBeenCalled(), { timeout: 2000 })
    expect(mockShuffleHex.mock.calls[0][1]).toEqual(
      expect.objectContaining({ attempt_id: 9, position: 1 }),
    )
    expect(await screen.findByText('换进来的新题')).toBeInTheDocument()
    expect(screen.queryByText('第一题')).not.toBeInTheDocument()
    expect(await screen.findByText(/第 1 题被换成了一道新题/)).toBeInTheDocument()
  })

  it('错题洗牌：后端判定换不了时保持原题不动', async () => {
    mockStart.mockResolvedValue(grayAttempt('wrong_shuffle', { interval: 0.05 }))
    mockShuffleHex.mockResolvedValue({
      shuffle: { replaced: false, reason: 'cooldown', used: 1, limit: 8 },
      revision: 2,
      hex: { card: { id: 'wrong_shuffle' }, effects: {} },
    })
    render(<QuizPage />)
    await screen.findByText('第一题')
    await waitFor(() => expect(mockShuffleHex).toHaveBeenCalled(), { timeout: 2000 })
    expect(screen.getByText('第一题')).toBeInTheDocument()
    expect(screen.queryByText(/被换成了一道新题/)).not.toBeInTheDocument()
  })

  // ── 2026-12-01 新增 7 张灰卡 ────────────────────────────────────────────

  it('长按解锁：轻点不选中，按住满时长才生效', async () => {
    mockStart.mockResolvedValue(grayAttempt('hold_unlock', { hold_ms: 80 }))
    render(<QuizPage />)
    const option = await screen.findByRole('button', { name: /A.*选项A1/ })

    fireEvent.click(option, { detail: 1 })
    expect(option).toHaveAttribute('aria-pressed', 'false')

    fireEvent.pointerDown(option)
    expect(option.querySelector('.hex-hold-ring')).toBeTruthy()
    await waitFor(() => expect(option).toHaveAttribute('aria-pressed', 'true'), { timeout: 2000 })
  })

  it('题号迷雾：题号栏显示 0–99 假数字，仍按真实题号跳转', async () => {
    mockStart.mockResolvedValue({
      ...grayAttempt('number_fog', { interval: 10 }),
      questions: [
        { item_id: 'item-1', position: 1, text: '第一题', options: { A: '选项A1', B: '选项B1' } },
        { item_id: 'item-2', position: 2, text: '第二题', options: { A: '选项A2', B: '选项B2' } },
      ],
    })
    render(<QuizPage />)
    const first = await screen.findByRole('button', { name: '第 1 题' })
    const shown = Number(first.textContent.trim())
    expect(Number.isInteger(shown)).toBe(true)
    expect(shown).toBeGreaterThanOrEqual(0)
    expect(shown).toBeLessThanOrEqual(99)
    expect(first.getAttribute('title')).toContain('第 1 题')

    fireEvent.click(screen.getByRole('button', { name: '第 2 题' }))
    expect(await screen.findByText('第二题')).toBeInTheDocument()
  })

  it('进度迷雾：进度条走假进度，不按翻到第几页算', async () => {
    mockStart.mockResolvedValue({
      ...grayAttempt('progress_fog', { interval: 60 }),
      questions: [
        { item_id: 'item-1', position: 1, text: '第一题', options: { A: '选项A1', B: '选项B1' } },
        { item_id: 'item-2', position: 2, text: '第二题', options: { A: '选项A2', B: '选项B2' } },
      ],
    })
    const { container } = render(<QuizPage />)
    await screen.findByText('可信小测')
    const fill = container.querySelector('.hex-progress-fill')
    expect(fill).toBeTruthy()
    // 真实进度在第 1/2 页是 50%，假进度从 30% 起
    expect(fill.style.width).toBe('30%')
  })

  it('进度迷雾：题号栏、页数、已答数、Q几、共几题全部藏掉', async () => {
    mockStart.mockResolvedValue({
      ...grayAttempt('progress_fog', { interval: 60 }),
      questions: [
        { item_id: 'item-1', position: 1, text: '第一题', options: { A: '选项A1', B: '选项B1' } },
        { item_id: 'item-2', position: 2, text: '第二题', options: { A: '选项A2', B: '选项B2' } },
      ],
    })
    const { container } = render(<QuizPage />)
    await screen.findByText('可信小测')

    // 页数 / 已答数
    expect(screen.queryByText(/第 1 \/ 2 页/)).toBeNull()
    expect(screen.queryByText(/已答/)).toBeNull()
    // 标题下的「共 N 题」
    expect(screen.queryByText(/2 题 ·/)).toBeNull()
    // 题前 Q 几
    expect(container.textContent).not.toMatch(/Q1\./)
    // 题号栏整条不渲染（连「第 1 题」这种可点圆点也没有）
    expect(screen.queryByRole('button', { name: /^第 \d+ 题$/ })).toBeNull()
    // 但导航还在
    expect(screen.getByRole('button', { name: /下一题/ })).toBeTruthy()
  })

  it('手滑：每道题各躲 3 次，翻页后回满', async () => {
    mockStart.mockResolvedValue({
      ...grayAttempt('slip', { dodges: 3 }),
      questions: [
        { item_id: 'item-1', position: 1, text: '第一题', options: { A: '选项A1', B: '选项B1' } },
        { item_id: 'item-2', position: 2, text: '第二题', options: { A: '选项A2', B: '选项B2' } },
      ],
    })
    render(<QuizPage />)
    await screen.findByText('可信小测')

    // 第 1 题：躲满 3 次后第 4 次能选中
    const first = screen.getByRole('button', { name: /A.*选项A1/ })
    for (let index = 0; index < 3; index += 1) {
      fireEvent.pointerDown(first)
      fireEvent.click(first)
      expect(first).toHaveAttribute('aria-pressed', 'false')
      await act(async () => {
        await new Promise(resolve => { setTimeout(resolve, 520) })
      })
    }
    fireEvent.pointerDown(first)
    fireEvent.click(first)
    expect(first).toHaveAttribute('aria-pressed', 'true')

    // 翻到第 2 题，次数应已回满，前 3 次仍然躲开
    fireEvent.click(screen.getByRole('button', { name: /下一题/ }))
    const second = await screen.findByRole('button', { name: /A.*选项A2/ })
    for (let index = 0; index < 3; index += 1) {
      fireEvent.pointerDown(second)
      fireEvent.click(second)
      expect(second).toHaveAttribute('aria-pressed', 'false')
      await act(async () => {
        await new Promise(resolve => { setTimeout(resolve, 520) })
      })
    }
    fireEvent.pointerDown(second)
    fireEvent.click(second)
    expect(second).toHaveAttribute('aria-pressed', 'true')
  }, 20000)

  it('墨点遮字：到点在题干上盖一团墨，随后自己消失', async () => {
    mockStart.mockResolvedValue(grayAttempt('ink_blot', { first_delay_ms: 40, hold_ms: 150 }))
    const { container } = render(<QuizPage />)
    await screen.findByText('可信小测')

    await waitFor(() => expect(container.querySelector('.hex-ink')).toBeTruthy(), { timeout: 2000 })
    await waitFor(() => expect(container.querySelector('.hex-ink')).toBeNull(), { timeout: 3000 })
  })

  it('字迹脱落：一个选项被逐字拆开、隐身，再长回来', async () => {
    mockStart.mockResolvedValue(grayAttempt('text_shed', {
      delay_ms: 40, hidden_ms: 200, fade_ms: 40,
    }))
    const { container } = render(<QuizPage />)
    await screen.findByText('可信小测')

    await waitFor(
      () => expect(container.querySelectorAll('.hex-shed-char').length).toBeGreaterThan(0),
      { timeout: 2000 },
    )
    await waitFor(() => {
      const chars = [...container.querySelectorAll('.hex-shed-char')]
      expect(chars.some(char => char.style.opacity === '0')).toBe(true)
    }, { timeout: 2000 })

    await waitFor(() => {
      const chars = [...container.querySelectorAll('.hex-shed-char')]
      expect(chars.every(char => char.style.opacity !== '0')).toBe(true)
    }, { timeout: 3000 })
    await waitFor(
      () => expect(container.querySelectorAll('.hex-shed-char').length).toBe(0),
      { timeout: 3000 },
    )
  })
})

describe('QuizPage 换卡', () => {
  const makeQuestions = (count) => Array.from({ length: count }, (_, index) => ({
    item_id: `item-${index + 1}`,
    position: index + 1,
    text: `第${index + 1}题`,
    options: { A: '选项A', B: '选项B', C: '选项C', D: '选项D' },
  }))

  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('user', JSON.stringify({ display_name: '学生', grade: '七年级', class_num: '1' }))
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('换掉题海无边后题面回到原来的长度', async () => {
    // 首次进入还没抽卡：runHexDraw 会自动抽，「题海无边」把 10 题撑到 15 题
    mockStart.mockResolvedValue({
      ...grayAttempt('question_sea'),
      questions: makeQuestions(10),
      hex: { enabled: true, opted_in: true, effects: {} },
    })
    mockDrawHex.mockResolvedValueOnce({
      hex: {
        card: { id: 'question_sea', name: '题海无边', rarity: 'gray', effect: '', params: {} },
        effects: {},
        redraw: { available: true, free_available: true, cost: 0, balance: 0 },
      },
      questions: makeQuestions(15),
      saved_answers: {},
    })
    // 换卡到小字诅咒：后端回滚了追加题，卷面回到 10 题
    mockDrawHex.mockResolvedValueOnce({
      hex: {
        card: { id: 'tiny_font', name: '小字诅咒', rarity: 'gray', effect: '', params: {} },
        effects: {},
        redraw: { available: false, free_available: false, cost: 100 },
      },
      questions: makeQuestions(10),
      saved_answers: {},
    })

    render(<QuizPage />)
    await screen.findByText('可信小测')

    // 抽卡揭示动画 3.2s，测试里直接点卡片跳过
    fireEvent.click(await screen.findByRole('button', { name: '点击跳过抽卡动画' }))
    fireEvent.click(await screen.findByRole('button', { name: /免费刷新一次/ }))
    await waitFor(() => expect(mockDrawHex).toHaveBeenCalledTimes(2))
    fireEvent.click(await screen.findByRole('button', { name: '点击跳过抽卡动画' }))
    fireEvent.click(await screen.findByRole('button', { name: '接受命运' }))

    // 卡面换成了小字诅咒，卷面也必须回到 10 题，不能再挂着 15 题
    await waitFor(() => expect(screen.getByText(/第 1 \/ 10 页/)).toBeTruthy())
    expect(screen.queryByText(/第 1 \/ 15 页/)).toBeNull()
  })
})
