import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import ReviewGroupCard from './ReviewGroupCard.jsx'
import groupReviews from './reviewGroups.js'

const base = {
  kind: 'order',
  text: '按刷卡流程排序。',
  scenario: { id: 1, name: '智慧校园', index: 1, question_count: 2 },
  points: 10,
  earned: 10,
  ratio: 1,
  is_correct: true,
  explanation: '',
  explanation_hidden: true,
  rows: [{ label: '第 1 步', your: '刷卡', correct: '刷卡', ok: true, picked: true }],
}

describe('ReviewGroupCard', () => {
  it('教师模式只看整组，全对题不渲染解析块', () => {
    const group = groupReviews([
      { ...base, item_id: 'a', position: 1 },
      { ...base, item_id: 'b', position: 2, scenario: { id: 1, name: '智慧校园', index: 2, question_count: 2 } },
    ])[0]
    render(<ReviewGroupCard group={group} mode="teacher" />)

    expect(screen.getByText('智慧校园')).toBeInTheDocument()
    expect(screen.getByText('共 2 小题')).toBeInTheDocument()
    expect(screen.getByText('得分 20 / 20 分')).toBeInTheDocument()
    // 全对且 explanation_hidden，不该冒出"题库还没写解析"
    expect(screen.queryByText('本题题库里还没有写解析。')).not.toBeInTheDocument()
  })

  it('学生模式显示失分与错题数', () => {
    const group = groupReviews([
      {
        ...base,
        item_id: 'a',
        position: 1,
        earned: 5,
        ratio: 0.5,
        is_correct: false,
        explanation: '先校验再放行。',
        explanation_hidden: false,
        notes: ['本题已保护，按答对计分。'],
      },
    ])[0]
    render(<ReviewGroupCard group={group} mode="student" />)

    expect(screen.getByText(/共 2 小题 · 错 1 题/)).toBeInTheDocument()
    expect(screen.getByText('失 5 分')).toBeInTheDocument()
    expect(screen.getByText('部分正确 · 5 / 10 分')).toBeInTheDocument()
    expect(screen.getByText('先校验再放行。')).toBeInTheDocument()
    expect(screen.getByText('本题已保护，按答对计分。')).toBeInTheDocument()
  })

  it('散题卡头显示题号与题型，不显示场景名', () => {
    const group = groupReviews([
      { ...base, item_id: 'z', position: 7, scenario: null, kind: 'choice', points: 4, earned: 0, is_correct: false, ratio: 0 },
    ])[0]
    render(<ReviewGroupCard group={group} mode="student" />)

    expect(screen.getByText('第 7 题')).toBeInTheDocument()
    expect(screen.getByText('单选题')).toBeInTheDocument()
    expect(screen.getByTestId('review-solo-7')).toBeInTheDocument()
  })

  it('选择题逐选项标注，不显示"你的/正确"这类对照', () => {
    const group = groupReviews([
      {
        ...base,
        item_id: 'c',
        position: 3,
        kind: 'choice',
        scenario: null,
        text: '错误的单选题',
        is_correct: false,
        ratio: 0,
        earned: 0,
        explanation: '选 C。',
        explanation_hidden: false,
        rows: [
          { label: 'A. 甲', your: '', correct: '', ok: false, picked: false },
          { label: 'B. 乙', your: 'B', correct: '', ok: false, picked: true },
          { label: 'C. 丙', your: '', correct: 'C', ok: true, picked: false },
        ],
      },
    ])[0]
    render(<ReviewGroupCard group={group} mode="student" />)

    expect(screen.getByText('B. 乙')).toBeInTheDocument()
    expect(screen.getByText('（你的选择）')).toBeInTheDocument()
    expect(screen.getByText('✓ 正确答案')).toBeInTheDocument()
    expect(screen.queryByText(/你的：/)).not.toBeInTheDocument()
  })

  it('HTML 题每个空都给参考答案，做对的空也显示应填内容', () => {
    const group = groupReviews([
      {
        ...base,
        item_id: 'h',
        position: 5,
        kind: 'html_programming',
        scenario: null,
        text: '补完 index.html 的 ①—⑤。',
        is_correct: false,
        ratio: 0.6,
        earned: 6,
        rows: [
          { label: '① 标签页标题', your: '走近中国非遗', correct: '走近中国非遗', ok: true, picked: true, reason: '' },
          { label: '② 网页背景颜色', your: '#ffffff', correct: '#f5f7fb', ok: false, picked: true, reason: 'background-color 的值与参考答案不一致' },
        ],
      },
    ])[0]
    render(<ReviewGroupCard group={group} mode="student" />)

    // 做对的空也要给出应填值，学生才能照着核对自己的文件
    expect(screen.getByText('应填')).toBeInTheDocument()
    expect(screen.getByText('走近中国非遗', { selector: 'code' })).toBeInTheDocument()
    // 做错的空：你填 → 应填 + 原因
    expect(screen.getByText(/你填 #ffffff → 应填/)).toBeInTheDocument()
    expect(screen.getByText('#f5f7fb', { selector: 'code' })).toBeInTheDocument()
    expect(screen.getByText(/background-color 的值与参考答案不一致/)).toBeInTheDocument()
  })
})
