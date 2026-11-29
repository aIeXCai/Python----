/**
 * 题干列表摘要：把 Markdown 语法折叠成占位标记，避免表格里出现一长串 ![](...)。
 * 只用于列表/摘要展示，真实渲染仍走 RichQuestionText。
 */
export function plainQuestionPreview(text, { codeLabel = ' [代码] ', imageLabel = ' [图] ' } = {}) {
  return String(text || '')
    .replace(/```[^\n]*\n([\s\S]*?)```/g, codeLabel)
    .replace(/!\[[^\]]*\]\([^)]*\)/g, imageLabel)
    .replace(/`([^`]*)`/g, '$1')
    .replace(/\s+/g, ' ')
    .trim()
}
