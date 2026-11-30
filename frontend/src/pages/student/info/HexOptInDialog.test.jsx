import { render, screen, fireEvent } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import HexOptInDialog from './HexOptInDialog.jsx'

describe('HexOptInDialog', () => {
  it('提供「注入」和「老实答题」两个选项', () => {
    render(<HexOptInDialog onChoose={() => {}} />)
    expect(screen.getByRole('button', { name: '注入！赌一把！' })).toBeTruthy()
    expect(screen.getByRole('button', { name: '不了，老实答题' })).toBeTruthy()
    expect(screen.getByText('注入海克斯能量？')).toBeTruthy()
  })

  it('点击注入回传 true，点击老实答题回传 false', () => {
    const onChoose = vi.fn()
    render(<HexOptInDialog onChoose={onChoose} />)
    fireEvent.click(screen.getByRole('button', { name: '注入！赌一把！' }))
    expect(onChoose).toHaveBeenLastCalledWith(true)
    fireEvent.click(screen.getByRole('button', { name: '不了，老实答题' }))
    expect(onChoose).toHaveBeenLastCalledWith(false)
  })

  it('请求进行中时两个按钮都禁用，避免重复提交', () => {
    const onChoose = vi.fn()
    render(<HexOptInDialog busy onChoose={onChoose} />)
    const inject = screen.getByRole('button', { name: '正在注入…' })
    const decline = screen.getByRole('button', { name: '不了，老实答题' })
    expect(inject.disabled).toBe(true)
    expect(decline.disabled).toBe(true)
    fireEvent.click(inject)
    expect(onChoose).not.toHaveBeenCalled()
  })

  it('展示服务端返回的错误', () => {
    render(<HexOptInDialog error="选择失败，请重试" onChoose={() => {}} />)
    expect(screen.getByText('选择失败，请重试')).toBeTruthy()
  })
})
