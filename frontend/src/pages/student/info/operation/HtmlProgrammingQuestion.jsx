import { useRef } from 'react'
import { CheckCircle2, Download, FileCode2, Loader, Upload } from 'lucide-react'

/**
 * HTML 编程题的答题区（PRD 2026-12-08 第 5 节）。
 *
 * 只有两块内容，顺序固定：
 * 1. 题目描述补充 —— 每空要求、素材位置、模板/素材包下载；
 * 2. 文件上传 —— 按钮、上传中、失败、已保存（文件名 + 版本 + 时间）都在这一块。
 *
 * 刻意不做在线编辑器和网页预览：学生要在机房本地改文件、用浏览器自己验证效果，
 * 站点只负责收文件并在服务端判分。整卷仍走页面底部的交卷按钮。
 */

const CHECK_LABEL = {
  text: '填元素文字',
  attribute: '填属性值',
  relative_path: '填相对路径',
  css: '填样式值',
}

const panelStyle = {
  border: '1px solid #e2e8f0',
  borderRadius: 10,
  padding: 14,
  marginBottom: 12,
  background: '#fbfcfe',
}

const actionBtn = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 6,
  padding: '7px 12px',
  borderRadius: 8,
  border: '1px solid #cbd5e1',
  background: '#fff',
  color: '#334155',
  fontSize: 13,
  cursor: 'pointer',
}

function formatSavedAt(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (num) => String(num).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export default function HtmlProgrammingQuestion({
  item,
  value,
  uploading = false,
  error = '',
  disabled = false,
  onUpload,
  onDownload,
}) {
  const fileRef = useRef(null)
  const blanks = item?.blanks || []
  const saved = value?.filename ? value : null
  const blankCount = item?.blank_count ?? blanks.length

  const pickFile = (event) => {
    const file = event.target.files?.[0]
    // 清空 value：否则连续两次选同一个文件不会再触发 change
    event.target.value = ''
    if (file) onUpload?.(file)
  }

  const choose = () => {
    if (uploading || disabled) return
    fileRef.current?.click()
  }

  return (
    <div data-testid={`html-programming-${item?.id || ''}`}>
      {/* 区域一：题目描述补充 */}
      <section style={panelStyle}>
        <p style={{ margin: '0 0 8px', fontSize: 13, color: '#475569' }}>
          本题共 <b>{blankCount}</b> 空，每空独立给分。请在本地打开模板并修改，
          保存后在下面上传这个 HTML 文件。
        </p>

        {blanks.length > 0 && (
          <ol style={{ margin: '0 0 10px', paddingLeft: 20, fontSize: 13, color: '#334155', lineHeight: 1.8 }}>
            {blanks.map((blank) => (
              <li key={blank.blank_id}>
                <b style={{ color: '#0f6e56' }}>{blank.marker}</b>{' '}
                {blank.label || '未命名空位'}
                <span style={{ marginLeft: 6, fontSize: 12, color: '#7a828a' }}>
                  {CHECK_LABEL[blank.kind] || blank.kind}
                  {blank.attribute && blank.kind !== 'text' ? `（${blank.attribute}）` : ''}
                </span>
              </li>
            ))}
          </ol>
        )}

        {(item?.desktop_folder || item?.open_hint) && (
          <div style={{ fontSize: 13, color: '#475569', lineHeight: 1.7, marginBottom: 10 }}>
            {item?.desktop_folder && (
              <p style={{ margin: 0 }}>
                作业文件夹：<code style={{ background: '#eef2f7', borderRadius: 4, padding: '1px 5px' }}>{item.desktop_folder}</code>
              </p>
            )}
            {item?.open_hint && <p style={{ margin: '4px 0 0' }}>{item.open_hint}</p>}
          </div>
        )}

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" style={actionBtn} onClick={() => onDownload?.('template')}>
            <Download size={14} /> 下载 HTML 模板
          </button>
          {item?.has_zip && (
            <button type="button" style={actionBtn} onClick={() => onDownload?.('zip')}>
              <Download size={14} /> 下载备用素材包
            </button>
          )}
        </div>
      </section>

      {/* 区域二：文件上传 */}
      <section style={{ ...panelStyle, marginBottom: 0 }}>
        <input
          ref={fileRef}
          type="file"
          accept=".html,.htm,text/html"
          onChange={pickFile}
          style={{ display: 'none' }}
          data-testid="html-file-input"
        />

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          {saved ? (
            <>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: '#11998e', fontWeight: 700, fontSize: 13 }}>
                <CheckCircle2 size={16} /> 已保存
              </span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13, color: '#334155' }}>
                <FileCode2 size={15} /> {saved.filename}
              </span>
              <span style={{ fontSize: 12, color: '#7a828a' }}>
                第 {saved.file_version} 版{saved.saved_at ? ` · ${formatSavedAt(saved.saved_at)}` : ''}
              </span>
              <button
                type="button"
                style={{ ...actionBtn, marginLeft: 'auto' }}
                onClick={choose}
                disabled={uploading || disabled}
              >
                <Upload size={14} /> {uploading ? '上传中…' : '重新上传'}
              </button>
            </>
          ) : (
            <button
              type="button"
              style={{ ...actionBtn, background: uploading ? '#f1f5f9' : '#11998e', color: uploading ? '#64748b' : '#fff', borderColor: uploading ? '#e2e8f0' : '#11998e' }}
              onClick={choose}
              disabled={uploading || disabled}
            >
              {uploading ? <Loader size={14} className="spin" /> : <Upload size={14} />}
              {uploading ? '上传中…' : '上传 HTML 文件'}
            </button>
          )}
        </div>

        <p style={{ margin: '10px 0 0', fontSize: 12, color: '#7a828a' }}>
          只接收单个 <code>.html</code> / <code>.htm</code> 文件，最大 1 MB，编码需为 UTF-8。
          交卷前可以随时替换，系统按最后一次成功保存的文件判分。
        </p>

        {error && (
          <p style={{ margin: '8px 0 0', fontSize: 13, color: '#e53e3e', lineHeight: 1.5 }}>
            {error}
          </p>
        )}
      </section>
    </div>
  )
}
