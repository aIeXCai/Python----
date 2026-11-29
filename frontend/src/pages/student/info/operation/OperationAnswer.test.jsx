import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import MatchQuestion from './MatchQuestion.jsx'
import ChoiceMatchQuestion from './ChoiceMatchQuestion.jsx'
import OrderQuestion from './OrderQuestion.jsx'
import ScenarioBanner from './ScenarioBanner.jsx'
import { answeredCount, isAnswered } from './answers.js'

const matchItem = {
  kind: 'match',
  left: [{ id: 'L1', text: '交通运输部官网政策文件' }, { id: 'L2', text: '某博主观点文章' }],
  right: [{ id: 'R1', text: 'A. 可信度高' }, { id: 'R2', text: 'B. 可信度一般' }],
}

const choiceMatchItem = {
  kind: 'choice_match',
  groups: [
    { id: 'G1', stem: '学生人脸特征', options: [{ id: 'A', text: '本地' }, { id: 'B', text: '云端' }] },
    { id: 'G2', stem: '实时温湿度', options: [{ id: 'A', text: '本地' }, { id: 'B', text: '云端' }] },
  ],
}

const orderItem = {
  kind: 'order',
  steps: [{ id: 'S1', text: '刷卡' }, { id: 'S2', text: '上传' }, { id: 'S3', text: '放行' }],
}

describe('操作题作答组件', () => {
  it('连线：点左项再点右项生成配对，再点左项取消', () => {
    const onChange = vi.fn()
    render(<MatchQuestion item={matchItem} value={{}} onChange={onChange} />)

    fireEvent.click(screen.getByRole('button', { name: /交通运输部官网政策文件/ }))
    fireEvent.click(screen.getByRole('button', { name: /B\. 可信度一般/ }))
    expect(onChange).toHaveBeenCalledWith({ L1: 'R2' })
  })

  it('连线：同一个右项被另一左项占用时，旧配对自动解除', () => {
    const onChange = vi.fn()
    render(<MatchQuestion item={matchItem} value={{ L1: 'R2' }} onChange={onChange} />)

    fireEvent.click(screen.getByRole('button', { name: /某博主观点文章/ }))
    fireEvent.click(screen.getByRole('button', { name: /B\. 可信度一般/ }))
    expect(onChange).toHaveBeenCalledWith({ L2: 'R2' })
  })

  it('连线：点已连的左项会断开该配对', () => {
    const onChange = vi.fn()
    render(<MatchQuestion item={matchItem} value={{ L1: 'R2' }} onChange={onChange} />)

    fireEvent.click(screen.getByRole('button', { name: /交通运输部官网政策文件/ }))
    expect(onChange).toHaveBeenCalledWith({})
  })

  it('匹配：每个空独立选择，再点一次取消', () => {
    const onChange = vi.fn()
    const { rerender } = render(
      <ChoiceMatchQuestion item={choiceMatchItem} value={{}} onChange={onChange} />,
    )
    fireEvent.click(screen.getAllByRole('button', { name: /云端/ })[0])
    expect(onChange).toHaveBeenCalledWith({ G1: 'B' })

    rerender(<ChoiceMatchQuestion item={choiceMatchItem} value={{ G1: 'B' }} onChange={onChange} />)
    fireEvent.click(screen.getAllByRole('button', { name: /云端/ })[0])
    expect(onChange).toHaveBeenLastCalledWith({})
  })

  it('排序：没有答案时按快照顺序展示，调序后上报新顺序', () => {
    const onChange = vi.fn()
    render(<OrderQuestion item={orderItem} value={undefined} onChange={onChange} />)
    expect(screen.getByText('刷卡')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '第 1 项下移' }))
    expect(onChange).toHaveBeenCalledWith(['S2', 'S1', 'S3'])
  })

  it('排序：外部答案变化时直接按新顺序渲染', () => {
    const { rerender } = render(
      <OrderQuestion item={orderItem} value={['S1', 'S2', 'S3']} onChange={vi.fn()} />,
    )
    expect(screen.getAllByRole('listitem')[0]).toHaveTextContent('刷卡')
    rerender(<OrderQuestion item={orderItem} value={['S3', 'S2', 'S1']} onChange={vi.fn()} />)
    expect(screen.getAllByRole('listitem')[0]).toHaveTextContent('放行')
  })

  it('场景抬头显示第几小题与题型分值', () => {
    render(
      <ScenarioBanner
        scenario={{ id: 1, name: '智慧校园', intro: '学校要做智慧校园改造。', index: 2, question_count: 4 }}
        kindLabel="连线题"
        points={7.3}
      />,
    )
    expect(screen.getByText('场景 2/4')).toBeInTheDocument()
    expect(screen.getByText('智慧校园')).toBeInTheDocument()
    expect(screen.getByText('连线题 · 7.3 分')).toBeInTheDocument()
    expect(screen.getByText(/学校要做智慧校园改造/)).toBeInTheDocument()
  })
})

describe('isAnswered 与判分小项口径一致', () => {
  it('连线要连满才算已答', () => {
    expect(isAnswered(matchItem, { L1: 'R2' })).toBe(false)
    expect(isAnswered(matchItem, { L1: 'R2', L2: 'R1' })).toBe(true)
  })

  it('匹配要填满所有空', () => {
    expect(isAnswered(choiceMatchItem, { G1: 'A' })).toBe(false)
    expect(isAnswered(choiceMatchItem, { G1: 'A', G2: 'B' })).toBe(true)
  })

  it('排序长度必须等于步骤数', () => {
    expect(isAnswered(orderItem, ['S1', 'S2'])).toBe(false)
    expect(isAnswered(orderItem, ['S1', 'S2', 'S3'])).toBe(true)
  })

  it('统计已答数量时按题型判断', () => {
    const questions = [
      { id: 'a', kind: 'choice' },
      { id: 'b', ...matchItem },
      { id: 'c', ...orderItem },
    ]
    expect(answeredCount(questions, { a: 'B', b: { L1: 'R2' }, c: ['S1', 'S2', 'S3'] })).toBe(2)
  })
})
