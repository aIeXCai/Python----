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
})
