/**
 * 「白省夏尔巴」图标与说明弹窗：积分卡 + 班级风云榜。
 * 运行: cd frontend && npx vitest run src/components/AchievementBadge.test.jsx
 */
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

vi.mock('lucide-react', () => {
  const Stub = () => <span />
  return {
    Star: Stub, Sparkles: Stub, Trophy: Stub, Crown: Stub, RefreshCw: Stub,
    ChevronRight: Stub, Receipt: Stub, Compass: Stub, Sword: Stub, Flame: Stub,
    Wand2: Stub, Gem: Stub,
  }
})

import PointsCard from './PointsCard.jsx'
import PointsBoard from './PointsBoard.jsx'

const TITLE = {
  level: 3, name: '格物修士', icon: 'sparkles', color: '#3b82f6',
  path: { key: 'dual', label: '双修', color: '#967735' },
  next: { level: 4, name: '南山行者', threshold: 300, remaining: '13.9' },
}
const SHERPA = [{ key: 'baisheng_sherpa', name: '白省夏尔巴', awarded_at: '2026-12-02T10:00:00+08:00' }]

describe('积分卡上的金色成就图标', () => {
  it('没获得成就时不显示图标', () => {
    render(<PointsCard data={{ balance: '286.1', title: TITLE, achievements: [] }} />)
    expect(screen.queryByRole('button', { name: /白省夏尔巴/ })).toBeNull()
  })

  it('获得后在称号右边显示独立按钮，不与称号按钮嵌套', () => {
    render(<PointsCard data={{ balance: '286.1', title: TITLE, achievements: SHERPA }} />)
    const icon = screen.getByRole('button', { name: /查看白省夏尔巴成就说明/ })
    const ladder = screen.getByRole('button', { name: /查看进阶天梯/ })
    expect(icon).toBeInTheDocument()
    expect(ladder.contains(icon)).toBe(false)
    expect(icon.contains(ladder)).toBe(false)
  })

  it('点图标弹出说明，带条件与完成进度', () => {
    render(<PointsCard data={{ balance: '286.1', title: TITLE, achievements: SHERPA }} />)
    fireEvent.click(screen.getByRole('button', { name: /查看白省夏尔巴成就说明/ }))
    expect(screen.getByText('在打字登山中登顶全部 14 座 8000 米雪山。')).toBeInTheDocument()
    // 本人的卡片附带 14/14 完成度
    expect(screen.getByText(/已完成 14 \/ 14/)).toBeInTheDocument()
  })
})

describe('风云榜上的金色成就图标', () => {
  const entries = [
    {
      student_id: 1, label: '王雨桐', points: '729.0', typing_points: '457.0',
      quiz_points: '272.0', rank: 1, self: false, title: TITLE, achievements: SHERPA,
    },
    {
      student_id: 2, label: '李承泽', points: '500.0', typing_points: '300.0',
      quiz_points: '200.0', rank: 2, self: false, title: TITLE, achievements: [],
    },
  ]

  it('只有获得者的第二行显示图标', () => {
    render(<PointsBoard data={{ entries, me: null }} />)
    expect(screen.getAllByRole('button', { name: /查看白省夏尔巴成就说明/ })).toHaveLength(1)
  })

  it('点图标只显示通用说明，不展示他人收藏明细', () => {
    render(<PointsBoard data={{ entries, me: null }} />)
    fireEvent.click(screen.getByRole('button', { name: /查看白省夏尔巴成就说明/ }))
    expect(screen.getByText('在打字登山中登顶全部 14 座 8000 米雪山。')).toBeInTheDocument()
    expect(screen.queryByText(/已完成/)).toBeNull()
  })

  it('旧数据没有 achievements 字段时不影响渲染', () => {
    render(<PointsBoard data={{ entries: [{ ...entries[1], achievements: undefined }], me: null }} />)
    expect(screen.getByText('李承泽')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /白省夏尔巴/ })).toBeNull()
  })
})
