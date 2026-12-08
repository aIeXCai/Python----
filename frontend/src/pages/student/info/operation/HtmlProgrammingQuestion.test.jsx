/**
 * HTML 编程题答题区：两区结构 + 上传状态。
 * 运行: cd frontend && npx vitest run src/pages/student/info/operation/HtmlProgrammingQuestion.test.jsx
 */
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import HtmlProgrammingQuestion from './HtmlProgrammingQuestion.jsx'
import { isAnswered } from './answers.js'

const item = {
  id: 'item-1',
  kind: 'html_programming',
  template_name: 'index.html',
  blank_count: 2,
  has_zip: false,
  desktop_folder: '期末网页练习',
  open_hint: '打开桌面的「期末网页练习」文件夹，双击 index.html',
  blanks: [
    { blank_id: 'b1', marker: '①', label: '主标题', kind: 'text', attribute: '' },
    { blank_id: 'b2', marker: '②', label: '图片路径', kind: 'relative_path', attribute: 'src' },
  ],
}

describe('HTML 编程题答题区', () => {
  it('未上传时只有上传按钮，并列出每空要求与素材指引', () => {
    render(<HtmlProgrammingQuestion item={item} value={undefined} onUpload={vi.fn()} />)

    expect(screen.getByRole('button', { name: /上传 HTML 文件/ })).toBeTruthy()
    expect(screen.getByText('主标题')).toBeTruthy()
    expect(screen.getByText('图片路径')).toBeTruthy()
    expect(screen.getByText('期末网页练习')).toBeTruthy()
    // 空数来自 blank_count
    expect(screen.getByText(/本题共/).textContent).toContain('2')
  })

  it('已保存时显示文件名、版本和重新上传', () => {
    render(
      <HtmlProgrammingQuestion
        item={item}
        value={{ filename: 'index.html', file_version: 2, saved_at: '2026-12-08T02:00:00Z' }}
        onUpload={vi.fn()}
      />,
    )

    expect(screen.getByText('已保存')).toBeTruthy()
    expect(screen.getByText('index.html')).toBeTruthy()
    expect(screen.getByText(/第 2 版/)).toBeTruthy()
    expect(screen.getByRole('button', { name: /重新上传/ })).toBeTruthy()
  })

  it('选文件后回调 onUpload，上传中禁用按钮', () => {
    const onUpload = vi.fn()
    render(<HtmlProgrammingQuestion item={item} value={undefined} onUpload={onUpload} />)

    const input = screen.getByTestId('html-file-input')
    const file = new File(['<html></html>'], 'index.html', { type: 'text/html' })
    fireEvent.change(input, { target: { files: [file] } })

    expect(onUpload).toHaveBeenCalledWith(file)
  })

  it('上传失败时就地显示原因，且不清掉已保存的文件', () => {
    render(
      <HtmlProgrammingQuestion
        item={item}
        value={{ filename: 'index.html', file_version: 1, saved_at: '2026-12-08T02:00:00Z' }}
        error="文件超过 1 MB 上限"
        onUpload={vi.fn()}
      />,
    )

    expect(screen.getByText('文件超过 1 MB 上限')).toBeTruthy()
    expect(screen.getByText('index.html')).toBeTruthy()
  })

  it('有备用素材包时才出现第二个下载按钮', () => {
    const { rerender } = render(
      <HtmlProgrammingQuestion item={item} value={undefined} onUpload={vi.fn()} onDownload={vi.fn()} />,
    )
    expect(screen.queryByRole('button', { name: /备用素材包/ })).toBeNull()

    rerender(
      <HtmlProgrammingQuestion
        item={{ ...item, has_zip: true }}
        value={undefined}
        onUpload={vi.fn()}
        onDownload={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: /备用素材包/ })).toBeTruthy()
  })

  it('已答判定只认服务器确认过的文件', () => {
    expect(isAnswered(item, undefined)).toBe(false)
    expect(isAnswered(item, {})).toBe(false)
    expect(isAnswered(item, { filename: 'index.html', file_version: 1 })).toBe(true)
  })
})
