import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'

import HexDrawOverlay from './HexDrawOverlay.jsx'

const goldCard = {
  id: 'death_immunity',
  name: '免死金牌',
  rarity: 'gold',
  effect: '错 1 题仍按满分结算',
  params: {},
}

describe('HexDrawOverlay 抽卡揭示', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('四档在亮牌前共用同一张卡背和样式', () => {
    const { rerender } = render(<HexDrawOverlay card={goldCard} revealKey={1} />)
    const initial = screen.getByRole('dialog').innerHTML

    for (const rarity of ['purple', 'gray', 'prismatic']) {
      rerender(<HexDrawOverlay card={{ ...goldCard, rarity }} revealKey={1} />)
      expect(screen.getByRole('dialog').innerHTML).toBe(initial)
    }

    expect(screen.getByText('海克斯')).toBeTruthy()
    expect(screen.getByRole('dialog').querySelector('.hex-stage').className).toBe('hex-stage')
    expect(screen.queryByText('免死金牌')).toBeNull()
    expect(screen.queryByText('接受命运')).toBeNull()
  })

  it('彩色恭喜文案和虹光爆发只在亮牌后出现', () => {
    render(<HexDrawOverlay card={{ ...goldCard, rarity: 'prismatic', name: '千分大奖' }} />)

    act(() => { vi.advanceTimersByTime(3199) })
    expect(screen.queryByRole('status')).toBeNull()
    expect(document.querySelector('.hex-prism-burst')).toBeNull()

    act(() => { vi.advanceTimersByTime(1) })
    expect(screen.getByRole('status')).toHaveTextContent('恭喜你抽中了概率只有1%的彩色海克斯，获得超强强化！')
    expect(screen.getByText('千分大奖')).toBeTruthy()
    expect(document.querySelector('.hex-prism-burst')).toBeTruthy()
  })

  it('旋转结束后揭示卡面与稀有度', () => {
    render(<HexDrawOverlay card={goldCard} revealKey={1} onAccept={() => {}} />)

    act(() => { vi.advanceTimersByTime(3199) })
    expect(screen.queryByText('金色海克斯')).toBeNull()
    act(() => { vi.advanceTimersByTime(1) })

    expect(screen.getByText('免死金牌')).toBeTruthy()
    expect(screen.getByText('金色海克斯')).toBeTruthy()
    expect(screen.getByText('接受命运')).toBeTruthy()
  })

  it('点击卡背可跳过动画', () => {
    render(<HexDrawOverlay card={goldCard} revealKey={1} onAccept={() => {}} />)

    act(() => { screen.getByRole('button', { name: '点击跳过抽卡动画' }).click() })

    expect(screen.getByText('免死金牌')).toBeTruthy()
    expect(screen.getByText('金色海克斯')).toBeTruthy()
  })

  it('积分刷新后的新卡先回到中性卡背', () => {
    const { rerender } = render(<HexDrawOverlay card={goldCard} revealKey={1} />)
    act(() => { vi.advanceTimersByTime(3200) })
    expect(screen.getByText('金色海克斯')).toBeTruthy()

    rerender(<HexDrawOverlay card={{ ...goldCard, rarity: 'purple' }} revealKey={2} />)
    expect(screen.queryByText('金色海克斯')).toBeNull()
    expect(screen.queryByText('紫色海克斯')).toBeNull()
    expect(screen.getByRole('dialog').querySelector('.hex-stage').className).toBe('hex-stage')

    act(() => { vi.advanceTimersByTime(3200) })
    expect(screen.getByText('紫色海克斯')).toBeTruthy()
  })

  it('积分不足时刷新按钮禁用并提示当前余额', () => {
    render(
      <HexDrawOverlay
        card={goldCard}
        revealKey={1}
        onAccept={() => {}}
        redraw={{ cost: 100, available: false, balance: '0.0' }}
      />,
    )
    act(() => { vi.advanceTimersByTime(3200) })

    const redraw = screen.getByRole('button', { name: '花 100 积分刷新' })
    expect(redraw.disabled).toBe(true)
    expect(redraw).toHaveAccessibleDescription('积分余额 0')
  })

  it('积分足够时刷新按钮可用并触发回调', () => {
    const onRedraw = vi.fn()
    render(
      <HexDrawOverlay
        card={goldCard}
        revealKey={1}
        onAccept={() => {}}
        onRedraw={onRedraw}
        redraw={{ cost: 100, available: true, balance: '150.0' }}
      />,
    )
    act(() => { vi.advanceTimersByTime(3200) })

    const redraw = screen.getByRole('button', { name: '花 100 积分刷新' })
    expect(redraw.disabled).toBe(false)
    expect(redraw).toHaveAccessibleDescription('积分余额 150')
    act(() => { redraw.click() })
    expect(onRedraw).toHaveBeenCalledTimes(1)
  })

  it('显示用券后的价格，50 积分足够刷新', () => {
    render(<HexDrawOverlay card={goldCard} redraw={{ cost: 50, available: true, coupon_available: true, balance: '50.0' }} />)
    act(() => { vi.advanceTimersByTime(3200) })
    expect(screen.getByRole('button', { name: '用券，花 50 积分刷新' })).toBeEnabled()
  })
})
