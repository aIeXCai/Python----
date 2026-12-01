/**
 * 教师端共用「答题分析」页测试
 * 运行: cd frontend && npm test -- --run src/pages/teacher/AnswerAnalysis.test.jsx
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

const mocks = vi.hoisted(() => {
  const aoaToSheet = (rows) => {
    const sheet = {}
    rows.forEach((row, rowIndex) => {
      row.forEach((value, colIndex) => {
        sheet[`${String.fromCharCode(65 + colIndex)}${rowIndex + 1}`] = { v: value }
      })
    })
    return sheet
  }
  return {
    getSessions: vi.fn(),
    getFilters: vi.fn(),
    getAnalysis: vi.fn(),
    writeFile: vi.fn(),
    utils: {
      aoa_to_sheet: aoaToSheet,
      encode_cell: ({ r, c }) => `${String.fromCharCode(65 + c)}${r + 1}`,
      book_new: () => ({ SheetNames: [], Sheets: {} }),
      book_append_sheet: (workbook, sheet, name) => {
        workbook.SheetNames.push(name)
        workbook.Sheets[name] = sheet
      },
    },
  }
})

vi.mock('../../api/answerAnalysis.js', () => ({
  getAnswerAnalysisSessions: (...args) => mocks.getSessions(...args),
  getAnswerAnalysisFilters: (...args) => mocks.getFilters(...args),
  getAnswerAnalysis: (...args) => mocks.getAnalysis(...args),
}))

// 动态 import('xlsx') 在测试里走这个 mock，断言写入的是真实工作簿结构而不是 CSV。
vi.mock('xlsx', () => ({ utils: mocks.utils, writeFile: mocks.writeFile }))

vi.mock('lucide-react', () => ({
  ArrowLeft: () => null,
  BarChart3: () => null,
  Download: () => null,
}))

import AnswerAnalysis from './AnswerAnalysis.jsx'

const SESSIONS = [
  {
    id: 1, title: '信息科技小测', status: 'closed',
    grades: ['七年级'], units: [{ id: 11, label: '第一单元 数据与编码' }],
  },
  {
    id: 2, title: 'AI 小测', status: 'open',
    grades: ['七年级'], units: [{ id: 21, label: '第二单元 人工智能' }],
  },
]
// 后端新契约：{ sessions, grade_classes }，每场带 grades / units 供级联筛选。
const SESSIONS_PAYLOAD = {
  sessions: SESSIONS,
  gradeClasses: { '七年级': ['1', '2'] },
}
const FILTERS = {
  grades: [{
    value: '七年级', label: '七年级',
    classes: [{ value: '1', label: '1班' }, { value: '2', label: '2班' }],
  }],
}
const TWO_GRADE_FILTERS = {
  grades: [
    { value: '七年级', label: '七年级', classes: [{ value: '1', label: '1班' }, { value: '2', label: '2班' }] },
    { value: '八年级', label: '八年级', classes: [{ value: '3', label: '3班' }] },
  ],
}

function item(ordinal, summary, overrides = {}) {
  return {
    key: `key-${ordinal}`,
    ordinal,
    section_label: ordinal <= 2 ? '第一节' : '第二节',
    scenario_label: '',
    kind: 'choice',
    summary,
    knowledge_point: `知识点${ordinal}`,
    difficulty: 'easy',
    drawn_count: 12,
    correct_count: 6,
    ...overrides,
  }
}

function makeData(overrides = {}) {
  return {
    session_id: 1,
    session_title: '信息科技小测',
    filters: {
      grade: '七年级', grade_label: '七年级',
      class_nums: [], class_labels: [], attempt: 'first',
    },
    selected_count: 40,
    sample_count: 12,
    missing_snapshot_count: 2,
    question_scope: { mode: 'bank', label: '第四单元第一节+第二节', rebuilt: false },
    items: [
      item(1, '第一题'),
      item(2, '第二题', { difficulty: 'medium', correct_count: 12 }),
      item(3, '第三题', { difficulty: 'hard', drawn_count: 10, correct_count: 0 }),
      item(4, '=SUM(A1)', { difficulty: '', drawn_count: 0, correct_count: 0, kind: 'operation', knowledge_point: '' }),
    ],
    ...overrides,
  }
}

const SORT_DATA = makeData({
  items: [
    item(1, 'q1-50', { drawn_count: 12, correct_count: 6 }),
    item(2, 'q2-100', { drawn_count: 12, correct_count: 12 }),
    item(3, 'q3-0', { drawn_count: 10, correct_count: 0 }),
    item(4, 'q4-zero', { drawn_count: 0, correct_count: 0 }),
    item(5, 'q5-50', { drawn_count: 4, correct_count: 2 }),
    item(6, 'q6-33a', { drawn_count: 3, correct_count: 1 }),
    item(7, 'q7-33b', { drawn_count: 91, correct_count: 30 }),
  ],
})

function setSearch(search = '') {
  window.history.replaceState({}, '', `/teacher/answer-analysis${search}`)
}

function rowSummaries() {
  return screen.getAllByTestId('analysis-row')
    .map(row => within(row).getByTestId('summary-text').textContent)
}

async function openClasses(user) {
  await user.click(screen.getByLabelText('班级下拉'))
  return within(screen.getByRole('group', { name: '班级' }))
}

function deferred() {
  let resolve
  const promise = new Promise((done) => { resolve = done })
  return { promise, resolve }
}

describe('AnswerAnalysis（共用答题分析页）', () => {
  afterEach(() => cleanup())
  beforeEach(() => {
    vi.resetAllMocks()
    setSearch()
    mocks.getSessions.mockResolvedValue(SESSIONS_PAYLOAD)
    mocks.getFilters.mockResolvedValue(FILTERS)
    mocks.getAnalysis.mockResolvedValue(makeData())
  })

  it('首页进入按课程→年级→小测级联，切换课程清空小测与统计并加载新课程场次', async () => {
    const user = userEvent.setup()
    render(<AnswerAnalysis />)

    expect(screen.getByLabelText('答卷口径')).toHaveValue('first')
    await waitFor(() => expect(mocks.getSessions).toHaveBeenCalledWith('info'))
    // 只有一个可选年级时自动选中，小测随之可选。
    await waitFor(() => expect(screen.getByLabelText('年级')).toHaveValue('七年级'))
    expect(screen.getByLabelText('大单元')).toBeEnabled()

    await user.selectOptions(screen.getByLabelText('小测'), '1')
    await screen.findAllByTestId('analysis-row')
    expect(mocks.getFilters).toHaveBeenCalledWith('info', '1')

    await user.selectOptions(screen.getByLabelText('课程'), 'ai')
    await waitFor(() => expect(mocks.getSessions).toHaveBeenCalledWith('ai'))
    expect(screen.getByLabelText('小测')).toHaveValue('')
    expect(screen.queryAllByTestId('analysis-row')).toHaveLength(0)
    expect(screen.getByText(/场可选/)).toBeInTheDocument()
  })

  it('深链接恢复课程/小测/年级/多班级/口径，无效值安全降级并提示', async () => {
    const user = userEvent.setup()
    setSearch('?course=info&session=1&grade=%E4%B8%83%E5%B9%B4%E7%BA%A7&class_num=1&class_num=2&attempt=best')
    render(<AnswerAnalysis />)

    await screen.findAllByTestId('analysis-row')
    expect(mocks.getAnalysis).toHaveBeenCalledWith('info', '1', {
      grade: '七年级', classNums: ['1', '2'], attempt: 'best',
    })
    expect(screen.getByLabelText('课程')).toHaveValue('info')
    expect(screen.getByLabelText('小测')).toHaveValue('1')
    expect(screen.getByLabelText('年级')).toHaveValue('七年级')
    expect(screen.getByLabelText('答卷口径')).toHaveValue('best')
    const classes = await openClasses(user)
    expect(classes.getByLabelText('1班')).toBeChecked()
    expect(classes.getByLabelText('2班')).toBeChecked()
    expect(classes.getByLabelText('全年级')).not.toBeChecked()
    expect(window.location.search).not.toContain('asc')

    cleanup()
    vi.clearAllMocks()
    setSearch('?course=bad&session=999&grade=%E9%AB%98%E4%B8%89&class_num=9&attempt=xxx')
    render(<AnswerAnalysis />)
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('课程参数')
    expect(alert).toHaveTextContent('答卷口径参数')
    expect(alert).toHaveTextContent('小测「999」')
    expect(screen.getByLabelText('课程')).toHaveValue('info')
    expect(screen.getByLabelText('答卷口径')).toHaveValue('first')
    expect(mocks.getAnalysis).not.toHaveBeenCalled()
  })

  it('旧请求的响应不得覆盖新筛选结果', async () => {
    const user = userEvent.setup()
    const slow = deferred()
    const fresh = deferred()
    mocks.getAnalysis
      .mockImplementationOnce(() => slow.promise)
      .mockImplementationOnce(() => fresh.promise)
    render(<AnswerAnalysis />)
    await waitFor(() => expect(mocks.getSessions).toHaveBeenCalled())
    await user.selectOptions(screen.getByLabelText('小测'), '1')

    await waitFor(() => expect(mocks.getAnalysis).toHaveBeenCalledTimes(1))
    await user.selectOptions(screen.getByLabelText('答卷口径'), 'best')
    await waitFor(() => expect(mocks.getAnalysis).toHaveBeenCalledTimes(2))

    fresh.resolve(makeData({
      items: [item(1, '新筛选结果')],
    }))
    expect(await screen.findByText('新筛选结果')).toBeInTheDocument()

    slow.resolve(makeData({
      items: [item(1, '旧筛选结果')],
    }))
    await waitFor(() => expect(screen.queryByText('旧筛选结果')).toBeNull())
    expect(screen.getByText('新筛选结果')).toBeInTheDocument()
  })

  it('课程→年级→班级→大单元→小测级联：先选年级，大单元收窄小测，切年级清空后续', async () => {
    const user = userEvent.setup()
    mocks.getSessions.mockResolvedValue({
      sessions: [
        { id: 1, title: '七上小测', status: 'closed', grades: ['七年级'], units: [{ id: 11, label: '第一单元 数据' }] },
        { id: 2, title: '七下小测', status: 'closed', grades: ['七年级'], units: [{ id: 12, label: '第二单元 算法' }] },
        { id: 3, title: '八上小测', status: 'closed', grades: ['八年级'], units: [{ id: 21, label: '第三单元 网络' }] },
      ],
      gradeClasses: { '七年级': ['1', '2'], '八年级': ['3'] },
    })
    mocks.getFilters.mockResolvedValue(TWO_GRADE_FILTERS)
    render(<AnswerAnalysis />)

    // 两个年级可选时必须先选年级，小测在下游保持禁用。
    await screen.findByRole('option', { name: '八年级' })
    expect(screen.getByLabelText('年级')).toHaveValue('')
    expect(screen.getByLabelText('小测')).toBeDisabled()
    expect(screen.getAllByText('请先选择年级').length).toBeGreaterThan(0)

    await user.selectOptions(screen.getByLabelText('年级'), '七年级')
    expect(screen.getByLabelText('小测')).toBeEnabled()
    // 筛选栏顺序固定为 课程 → 年级 → 大单元 → 小测 → 班级 → 答卷口径
    expect(within(screen.getByTestId('answer-analysis-filters')).getAllByRole('combobox')
      .map(control => control.getAttribute('aria-label')))
      .toEqual(['课程', '年级', '大单元', '小测', '答卷口径'])
    expect(screen.getByTestId('answer-analysis-filters').textContent)
      .toMatch(/课程[\s\S]*年级[\s\S]*大单元[\s\S]*小测[\s\S]*班级[\s\S]*答卷口径/)

    // 班级排在小测之后：选完年级即可按年级→班级映射多选。
    let classes = await openClasses(user)
    expect(classes.getByLabelText('全年级')).toBeChecked()
    await user.click(classes.getByLabelText('1班'))
    await user.click(classes.getByLabelText('2班'))
    expect(screen.getByLabelText('班级下拉')).toHaveTextContent('1班、2班')

    // 大单元排在小测之前：选定后小测列表只剩该单元下的场次。
    const quizSelect = () => screen.getByLabelText('小测')
    expect(within(quizSelect()).getAllByRole('option').map(option => option.textContent))
      .toEqual(['请选择小测', '七上小测', '七下小测'])
    await user.selectOptions(screen.getByLabelText('大单元'), '12')
    expect(within(quizSelect()).getAllByRole('option').map(option => option.textContent))
      .toEqual(['请选择小测', '七下小测'])

    await user.selectOptions(quizSelect(), '2')
    await waitFor(() => expect(mocks.getAnalysis).toHaveBeenLastCalledWith('info', '2', {
      grade: '七年级', classNums: ['1', '2'], attempt: 'first',
    }))

    // 切年级要把下游（班级、大单元、小测）一起清空。
    await user.selectOptions(screen.getByLabelText('年级'), '八年级')
    expect(quizSelect()).toHaveValue('')
    expect(screen.getByLabelText('大单元')).toHaveValue('')
    expect(screen.getByLabelText('班级下拉')).toHaveTextContent('全年级')
    classes = await openClasses(user)
    expect(classes.queryByLabelText('1班')).toBeNull()
    expect(classes.getByLabelText('3班')).not.toBeChecked()
  })

  it('首次已结算与历史最高分口径切换重新取数', async () => {
    const user = userEvent.setup()
    setSearch('?course=info&session=1&grade=%E4%B8%83%E5%B9%B4%E7%BA%A7&attempt=first')
    render(<AnswerAnalysis />)
    await screen.findAllByTestId('analysis-row')
    expect(mocks.getAnalysis).toHaveBeenLastCalledWith('info', '1', {
      grade: '七年级', classNums: [], attempt: 'first',
    })

    await user.selectOptions(screen.getByLabelText('答卷口径'), 'best')
    await waitFor(() => expect(mocks.getAnalysis).toHaveBeenLastCalledWith('info', '1', {
      grade: '七年级', classNums: [], attempt: 'best',
    }))
  })

  it('点击全对率表头排序：升序/降序按原始计数、零抽取置底、第三次恢复默认', async () => {
    const user = userEvent.setup()
    mocks.getAnalysis.mockResolvedValue(SORT_DATA)
    setSearch('?course=info&session=1&grade=%E4%B8%83%E5%B9%B4%E7%BA%A7')
    render(<AnswerAnalysis />)

    await screen.findAllByTestId('analysis-row')
    expect(rowSummaries()).toEqual(['q1-50', 'q2-100', 'q3-0', 'q4-zero', 'q5-50', 'q6-33a', 'q7-33b'])
    expect(screen.queryAllByTestId('section-header')).toHaveLength(0)
    expect(screen.getAllByRole('columnheader')).toHaveLength(6)
    expect(screen.getByRole('columnheader', { name: '知识点' })).not.toHaveAttribute('aria-sort')
    expect(screen.getByRole('columnheader', { name: '序号' })).toHaveStyle({ textAlign: 'center' })
    expect(screen.getByRole('columnheader', { name: '题干摘要' })).toHaveStyle({ textAlign: 'left' })

    const rateHeader = screen.getByRole('columnheader', { name: '全对率' })
    await user.click(rateHeader)
    expect(rateHeader).toHaveAttribute('aria-sort', 'ascending')
    // q6=1/3 与 q7=30/91 显示同为 33%，按原始比例 q7 排在 q6 前。
    expect(rowSummaries()).toEqual(['q3-0', 'q7-33b', 'q6-33a', 'q1-50', 'q5-50', 'q2-100', 'q4-zero'])

    await user.click(rateHeader)
    expect(rateHeader).toHaveAttribute('aria-sort', 'descending')
    expect(rowSummaries()).toEqual(['q2-100', 'q1-50', 'q5-50', 'q6-33a', 'q7-33b', 'q3-0', 'q4-zero'])

    await user.click(rateHeader)
    expect(rateHeader).toHaveAttribute('aria-sort', 'none')
    expect(rowSummaries()).toEqual(['q1-50', 'q2-100', 'q3-0', 'q4-zero', 'q5-50', 'q6-33a', 'q7-33b'])
  })

  it('点击难易程度表头排序，未知难度始终置底', async () => {
    const user = userEvent.setup()
    mocks.getAnalysis.mockResolvedValue(makeData({
      items: [
        item(1, '容易题', { difficulty: 'easy' }),
        item(2, '困难题', { difficulty: 'hard' }),
        item(3, '中等题', { difficulty: 'medium' }),
        item(4, '未知难度', { difficulty: '' }),
      ],
    }))
    setSearch('?course=info&session=1&grade=%E4%B8%83%E5%B9%B4%E7%BA%A7')
    render(<AnswerAnalysis />)
    await screen.findAllByTestId('analysis-row')

    const difficultyHeader = screen.getByRole('columnheader', { name: '难易程度' })
    await user.click(difficultyHeader)
    expect(rowSummaries()).toEqual(['容易题', '中等题', '困难题', '未知难度'])
    await user.click(difficultyHeader)
    expect(rowSummaries()).toEqual(['困难题', '中等题', '容易题', '未知难度'])
    await user.click(difficultyHeader)
    expect(rowSummaries()).toEqual(['容易题', '困难题', '中等题', '未知难度'])
  })

  it('全对率按 80/60 阈值分色，知识点与详细数据各自成列', async () => {
    mocks.getAnalysis.mockResolvedValue(makeData({
      items: [
        item(1, '绿色题', { correct_count: 8, drawn_count: 10, knowledge_point: '传感器' }),
        item(2, '黄色题', { correct_count: 6, drawn_count: 10 }),
        item(3, '红色题', { correct_count: 5, drawn_count: 10 }),
        item(4, '无样本题', { correct_count: 0, drawn_count: 0, knowledge_point: '' }),
      ],
    }))
    setSearch('?course=info&session=1&grade=%E4%B8%83%E5%B9%B4%E7%BA%A7')
    render(<AnswerAnalysis />)
    await screen.findAllByTestId('analysis-row')

    const rowFor = name => screen.getByText(name).closest('tr')
    expect(within(rowFor('绿色题')).getByTestId('rate-text')).toHaveAttribute('data-tone', 'green')
    expect(within(rowFor('黄色题')).getByTestId('rate-text')).toHaveAttribute('data-tone', 'yellow')
    expect(within(rowFor('红色题')).getByTestId('rate-text')).toHaveAttribute('data-tone', 'red')
    expect(within(rowFor('无样本题')).getByTestId('rate-text')).toHaveAttribute('data-tone', 'none')
    expect(within(rowFor('绿色题')).getByTestId('knowledge-cell')).toHaveTextContent('传感器')
    expect(within(rowFor('无样本题')).getByTestId('knowledge-cell')).toHaveTextContent('—')
    expect(within(rowFor('绿色题')).getByTestId('fraction-cell')).toHaveTextContent('8/10')
    expect(within(rowFor('无样本题')).getByTestId('fraction-cell')).toHaveTextContent('0/0')
    expect(screen.getByRole('columnheader', { name: '详细数据' })).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: '几分之几' })).not.toBeInTheDocument()
  })

  it('区分无题、无有效答卷、缺快照和请求失败状态', async () => {
    setSearch('?course=info&session=1&grade=%E4%B8%83%E5%B9%B4%E7%BA%A7')
    mocks.getAnalysis.mockResolvedValueOnce(makeData({
      sample_count: 0, missing_snapshot_count: 3,
    }))
    const { unmount } = render(<AnswerAnalysis />)
    await screen.findAllByTestId('analysis-row')
    expect(screen.getByText(/暂无有效答卷/)).toBeInTheDocument()
    expect(screen.getByText(/缺少快照/)).toBeInTheDocument()
    expect(screen.getByText(/题库范围：第四单元第一节\+第二节/)).toBeInTheDocument()
    const zeroRow = screen.getByText('=SUM(A1)').closest('tr')
    expect(within(zeroRow).getByTestId('rate-text')).toHaveTextContent('—')
    expect(within(zeroRow).getByTestId('fraction-cell')).toHaveTextContent('0/0')
    expect(screen.getByLabelText('导出 Excel')).toBeEnabled()
    unmount()

    mocks.getAnalysis.mockResolvedValueOnce(makeData({ items: [] }))
    const empty = render(<AnswerAnalysis />)
    expect(await screen.findByText('本场暂无题目')).toBeInTheDocument()
    expect(screen.getByLabelText('导出 Excel')).toBeEnabled()
    empty.unmount()

    mocks.getAnalysis.mockRejectedValueOnce(new Error('无权查看该小测'))
    render(<AnswerAnalysis />)
    expect(await screen.findByRole('alert')).toHaveTextContent('无权查看该小测')
    expect(screen.getByLabelText('导出 Excel')).toBeDisabled()
  })

  it('导出生成 xlsx：复用当前排序数据、百分比数值与格式、筛选信息', async () => {
    const user = userEvent.setup()
    setSearch('?course=info&session=1&grade=%E4%B8%83%E5%B9%B4%E7%BA%A7')
    render(<AnswerAnalysis />)
    await screen.findAllByTestId('analysis-row')
    await user.click(screen.getByRole('columnheader', { name: '全对率' }))
    await user.click(screen.getByLabelText('导出 Excel'))

    await waitFor(() => expect(mocks.writeFile).toHaveBeenCalled())
    const [workbook, filename] = mocks.writeFile.mock.calls.at(-1)
    expect(filename).toMatch(/^信息科技-信息科技小测-\d{4}-\d{2}-\d{2}\.xlsx$/)
    const sheet = workbook.Sheets['题目分析']
    expect([sheet.A1.v, sheet.B1.v, sheet.C1.v, sheet.D1.v, sheet.E1.v, sheet.F1.v])
      .toEqual(['序号', '题干摘要', '知识点', '难易程度', '全对率', '详细数据'])
    expect(sheet.A2.v).toBe(3)
    expect(sheet.B2.v).toBe('第三题')
    expect(sheet.C2.v).toBe('知识点3')
    expect(sheet.D2.v).toBe('困难')
    // 全对率在第 5 列：0/10 写数值 0，括号内人数用双引号固定成文本。
    expect(sheet.E2.v).toBe(0)
    expect(sheet.E2.z).toBe('0% "(0/10)"')
    expect(sheet.F2.v).toBe('0/10')
    expect(sheet.D2.z).toBeUndefined()
    expect(sheet.F2.z).toBeUndefined()
    expect(sheet.B3.v).toBe('第一题')
    expect(sheet.E3.v).toBeCloseTo(6 / 12)
    expect(sheet.E3.z).toBe('0% "(6/12)"')
    expect(sheet.F3.v).toBe('6/12')
    expect(sheet.E4.v).toBe(1)
    expect(sheet.E4.z).toBe('0% "(12/12)"')
    expect(sheet.B5.v).toBe("'=SUM(A1)")
    expect(sheet.C5.v).toBe('—')
    // 无人抽到写「—」，且不套百分比格式。
    expect(sheet.E5.v).toBe('—')
    expect(sheet.E5.z).toBeUndefined()
    expect(sheet.F5.v).toBe('0/0')
    const info = workbook.Sheets['筛选信息']
    expect(info.B2.v).toBe('信息科技')
    expect(info.B4.v).toBe('七年级')
    expect(info.B5.v).toBe('全年级')
    expect(info.B6.v).toBe('首次已结算')
    expect(info.B7.v).toBe(12)

    // 切换口径后再次导出，工作簿使用新数据而不是旧快照。
    mocks.getAnalysis.mockResolvedValueOnce(makeData({
      items: [item(1, '新口径题目', { drawn_count: 8, correct_count: 2 })],
    }))
    await user.selectOptions(screen.getByLabelText('答卷口径'), 'best')
    await screen.findByText('新口径题目')
    await user.click(screen.getByLabelText('导出 Excel'))
    await waitFor(() => expect(mocks.writeFile).toHaveBeenCalledTimes(2))
    const [nextWorkbook] = mocks.writeFile.mock.calls.at(-1)
    expect(nextWorkbook.Sheets['题目分析'].B2.v).toBe('新口径题目')
    expect(nextWorkbook.Sheets['筛选信息'].B6.v).toBe('历史最高分那次')
  })
})
