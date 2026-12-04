import './RichQuestionText.css'

// ![说明](地址) —— 题干配图走 Markdown 图片语法，题目正文仍是纯文本字段
const IMAGE_PATTERN = /!\[([^\]]*)\]\(([^)\s]+)\)/g
// 只放行站内路径和 http(s)：挡住 javascript: / data: / file: 这类地址
const SAFE_IMAGE_SRC = /^(?:\/|https?:\/\/)/i

function InlineText({ value }) {
  const parts = String(value).split(/(`[^`\n]+`)/g)
  return parts.map((part, index) => part.startsWith('`') && part.endsWith('`')
    ? <code className="question-inline-code" key={index}>{part.slice(1, -1)}</code>
    : <span key={index}>{part}</span>)
}

function InlineContent({ value, zoomImages = false }) {
  const pieces = []
  let cursor = 0
  let match
  IMAGE_PATTERN.lastIndex = 0
  while ((match = IMAGE_PATTERN.exec(value)) !== null) {
    if (match.index > cursor) pieces.push({ type: 'text', value: value.slice(cursor, match.index) })
    pieces.push({ type: 'image', alt: match[1], src: match[2] })
    cursor = match.index + match[0].length
  }
  if (cursor < value.length) pieces.push({ type: 'text', value: value.slice(cursor) })

  return pieces.map((piece, index) => {
    if (piece.type === 'text') {
      return piece.value ? <InlineText value={piece.value} key={index} /> : null
    }
    if (!SAFE_IMAGE_SRC.test(piece.src)) {
      return <span className="question-image-invalid" key={index}>[图片地址无效]</span>
    }
    const image = <img src={piece.src} alt={piece.alt || ''} loading="lazy" decoding="async" />
    return <span className="question-image" key={index}>
      {/* 作答页配图会被压小以免挤掉选项，这里给一个「看大图」的入口 */}
      {zoomImages
        ? <a className="question-image-zoom" href={piece.src} target="_blank" rel="noreferrer" title="点击查看大图">
            {image}
            <span className="question-image-zoom-hint">看大图</span>
          </a>
        : image}
      {piece.alt && <span className="question-image-caption">{piece.alt}</span>}
    </span>
  })
}

/**
 * Safe question renderer for plain text plus Markdown-style inline code,
 * fenced code blocks and `![alt](url)` images.
 * React escapes every text value; question content is never injected as HTML.
 */
export default function RichQuestionText({ value = '', className = '', inline = false, zoomImages = false }) {
  const source = String(value).replace(/\r\n?/g, '\n')
  const blocks = []
  const fence = /```([^\n`]*)\n([\s\S]*?)```/g
  let cursor = 0
  let match
  while ((match = fence.exec(source)) !== null) {
    if (match.index > cursor) blocks.push({ type: 'text', value: source.slice(cursor, match.index) })
    blocks.push({ type: 'code', language: match[1].trim(), value: match[2].replace(/\n$/, '') })
    cursor = match.index + match[0].length
  }
  if (cursor < source.length || blocks.length === 0) blocks.push({ type: 'text', value: source.slice(cursor) })

  const classes = ['question-rich-text', inline ? 'question-rich-text-inline' : '', className]
    .filter(Boolean).join(' ')

  return <div className={classes}>{blocks.map((block, index) => block.type === 'code'
    ? <div className="question-code-block" key={index}>
        {block.language && <span className="question-code-language">{block.language}</span>}
        <pre><code>{block.value}</code></pre>
      </div>
    : block.value && <span className="question-text-block" key={index}><InlineContent value={block.value} zoomImages={zoomImages} /></span>)}</div>
}
