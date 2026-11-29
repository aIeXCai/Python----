import { describe, expect, it } from 'vitest'
import { plainQuestionPreview } from './questionText.js'

describe('plainQuestionPreview', () => {
  it('把图片和代码块折叠成占位标记', () => {
    const text = '看下图：\n![拓扑](/media/quiz-images/202611/a.png)\n```python\nprint(1)\n```\n选出正确设备'
    expect(plainQuestionPreview(text)).toBe('看下图： [图] [代码] 选出正确设备')
  })

  it('行内代码去掉反引号，纯文本原样返回', () => {
    expect(plainQuestionPreview('执行 `print(1)` 输出什么')).toBe('执行 print(1) 输出什么')
    expect(plainQuestionPreview('')).toBe('')
    expect(plainQuestionPreview(null)).toBe('')
  })
})
