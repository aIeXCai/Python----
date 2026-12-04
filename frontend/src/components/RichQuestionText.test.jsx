import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import RichQuestionText from './RichQuestionText.jsx'

describe('RichQuestionText', () => {
  it('保留题干代码块的缩进、换行和特殊字符', () => {
    const { container } = render(<RichQuestionText value={'运行：\n```python\nif x < 3:\n    print("<ok> & done")\n```'} />)
    const code = container.querySelector('.question-code-block code')
    expect(code).toHaveTextContent('if x < 3:')
    expect(code.textContent).toBe('if x < 3:\n    print("<ok> & done")')
    expect(container.querySelector('ok')).toBeNull()
    expect(screen.getByText('python')).toBeInTheDocument()
  })

  it('在选项中正确显示行内代码且不执行 HTML', () => {
    const { container } = render(<RichQuestionText value={'选择 `print("<b>x</b>")` 并保留\n换行'} />)
    expect(container.querySelector('.question-inline-code')).toHaveTextContent('print("<b>x</b>")')
    expect(container.querySelector('b')).toBeNull()
    expect(container.querySelector('.question-text-block').textContent).toContain('\n换行')
  })

  it('把 Markdown 图片渲染成图片并保留说明文字', () => {
    const { container } = render(<RichQuestionText value={'看下图：\n![网络拓扑](/media/quiz-images/202611/a.png)\n选出正确的设备。'} />)
    const img = container.querySelector('.question-image img')
    expect(img).not.toBeNull()
    expect(img.getAttribute('src')).toBe('/media/quiz-images/202611/a.png')
    expect(img.getAttribute('alt')).toBe('网络拓扑')
    expect(img.getAttribute('loading')).toBe('lazy')
    expect(container.querySelector('.question-image-caption')).toHaveTextContent('网络拓扑')
    expect(container.textContent).toContain('看下图：')
    expect(container.textContent).toContain('选出正确的设备。')
  })

  it('拒绝非 http(s) 或站内路径的图片地址', () => {
    const { container } = render(<RichQuestionText value={'![坏图](javascript:alert(1))'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('[图片地址无效]')
  })

  it('代码块里的图片语法按原样展示，不被解析成图片', () => {
    const { container } = render(<RichQuestionText value={'```python\nprint("![x](/media/a.png)")\n```'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('.question-code-block code')).toHaveTextContent('print("![x](/media/a.png)")')
  })

  it('inline 模式让题干跟随「Q1.」等前缀排在同一行', () => {
    const { container } = render(<RichQuestionText value={'题干'} inline />)
    expect(container.firstChild.className).toContain('question-rich-text-inline')
  })

  it('zoomImages 时把配图包成新窗口可打开的大图链接', () => {
    const { container } = render(
      <RichQuestionText value={'![流程图](/media/quiz-images/p.png)'} zoomImages />,
    )
    const link = container.querySelector('.question-image-zoom')
    expect(link).not.toBeNull()
    expect(link.getAttribute('href')).toBe('/media/quiz-images/p.png')
    expect(link.getAttribute('target')).toBe('_blank')
    expect(link.querySelector('img').getAttribute('src')).toBe('/media/quiz-images/p.png')
    expect(link.textContent).toContain('看大图')
  })

  it('默认不包链接，避免出现在按钮等不可嵌套链接的位置', () => {
    const { container } = render(<RichQuestionText value={'![流程图](/media/quiz-images/p.png)'} />)
    expect(container.querySelector('.question-image-zoom')).toBeNull()
    expect(container.querySelector('.question-image img')).not.toBeNull()
  })
})
