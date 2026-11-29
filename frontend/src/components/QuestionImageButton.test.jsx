import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

vi.mock('../api/info.js', () => ({ uploadQuestionImageMarkdown: vi.fn() }))
vi.mock('lucide-react', () => ({
  ImagePlus: () => <span data-testid="icon-image" />,
  Loader: () => <span data-testid="icon-loader" />,
}))

import { uploadQuestionImageMarkdown } from '../api/info.js'
import QuestionImageButton from './QuestionImageButton.jsx'

const pickFile = (container, file) => {
  const input = container.querySelector('input[type="file"]')
  fireEvent.change(input, { target: { files: [file] } })
  return input
}

describe('QuestionImageButton', () => {
  beforeEach(() => {
    uploadQuestionImageMarkdown.mockReset()
  })

  it('上传成功后把 Markdown 插到光标处', async () => {
    uploadQuestionImageMarkdown.mockResolvedValue('![拓扑](/media/quiz-images/202611/a.png)')
    const onInsert = vi.fn()
    const { container } = render(<QuestionImageButton onInsert={onInsert} />)

    const file = new File(['x'], 'shot.png', { type: 'image/png' })
    pickFile(container, file)

    await waitFor(() => expect(onInsert).toHaveBeenCalledWith('![拓扑](/media/quiz-images/202611/a.png)'))
    expect(uploadQuestionImageMarkdown).toHaveBeenCalledWith(file)
    expect(container.querySelector('input[type="file"]').accept).toContain('image/png')
  })

  it('上传失败时提示错误且不插入内容', async () => {
    uploadQuestionImageMarkdown.mockRejectedValue(new Error('只支持 PNG / JPG / GIF / WEBP 格式的图片。'))
    const onInsert = vi.fn()
    const { container } = render(<QuestionImageButton onInsert={onInsert} />)

    pickFile(container, new File(['x'], 'shot.png', { type: 'image/png' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('只支持')
    expect(onInsert).not.toHaveBeenCalled()
  })

  it('按钮可点击并带上自定义文案', () => {
    render(<QuestionImageButton onInsert={vi.fn()} label="插入配图" />)
    expect(screen.getByRole('button', { name: /插入配图/ })).toBeInTheDocument()
  })
})
