/**
 * InfoAdmin 新建大单元回归测试
 * 背景：弹窗只收一个「名称」输入框（绑 display_name），后端却要求 name 必填，
 * 曾因请求体里 name 为空串而报 {"error":"name 不能为空"}。
 * 运行: cd frontend && npx vitest run src/pages/teacher/InfoAdmin.bigUnit.test.jsx
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('react-router-dom', () => ({
  useNavigate: () => vi.fn(),
}))

const localStorageMock = { getItem: vi.fn(() => 'fake-token') }
Object.defineProperty(globalThis, 'localStorage', { value: localStorageMock })

const mockFetch = vi.fn()
vi.stubGlobal('fetch', mockFetch)

// 只 mock 掉与本题无关的重面板，保留真实 Tab0Units 以便走完整表单流程
vi.mock('./tabs/Tab1Questions', () => ({ default: () => <div data-testid="tab-questions" /> }))
vi.mock('./tabs/OperationQuestionsTab', () => ({ default: () => <div data-testid="tab-operations" /> }))
vi.mock('./tabs/Tab2Sessions', () => ({ default: () => <div data-testid="tab-sessions" /> }))
vi.mock('./tabs/Tab3Stats', () => ({ default: () => <div data-testid="tab-stats" /> }))

import InfoAdmin from './InfoAdmin.jsx'

describe('InfoAdmin 新建大单元', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockFetch.mockResolvedValue({ ok: true, json: async () => [] })
  })

  it('提交时把名称同时写进 name 与 display_name', async () => {
    const user = userEvent.setup()
    render(<InfoAdmin />)

    await user.click(await screen.findByText('新建大单元'))
    const input = await screen.findByPlaceholderText('如：第一章 算法基础')
    await user.type(input, '第一章 互联网应用')
    await user.click(screen.getByRole('button', { name: '创建' }))

    const postCall = mockFetch.mock.calls.find(
      ([url, options]) => String(url).includes('/admin/info/units/') && options?.method === 'POST'
    )
    expect(postCall).toBeTruthy()
    const body = JSON.parse(postCall[1].body)
    expect(body.name).toBe('第一章 互联网应用')
    expect(body.display_name).toBe('第一章 互联网应用')
    expect(body.name).not.toBe('')
  })

  it('名称为空时不发请求，只提示', async () => {
    const user = userEvent.setup()
    render(<InfoAdmin />)

    await user.click(await screen.findByText('新建大单元'))
    await screen.findByPlaceholderText('如：第一章 算法基础')
    // 输入纯空格，trim 后为空
    await user.type(screen.getByPlaceholderText('如：第一章 算法基础'), '   ')
    await user.click(screen.getByRole('button', { name: '创建' }))

    const postCall = mockFetch.mock.calls.find(
      ([url, options]) => String(url).includes('/admin/info/units/') && options?.method === 'POST'
    )
    expect(postCall).toBeUndefined()
    expect(await screen.findByText('请填写大单元名称')).toBeInTheDocument()
  })
})
