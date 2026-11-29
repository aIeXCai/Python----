import { useRef, useState } from 'react'
import { ImagePlus, Loader } from 'lucide-react'
import { uploadQuestionImageMarkdown } from '../api/info.js'

export default function QuestionImageButton({ onInsert, label = '插入图片', disabled = false }) {
  const inputRef = useRef(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const pick = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setBusy(true)
    setError('')
    try {
      onInsert(await uploadQuestionImageMarkdown(file))
    } catch (err) {
      setError(err?.message || '图片上传失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
      <input
        ref={inputRef}
        type="file"
        accept="image/png,image/jpeg,image/gif,image/webp"
        onChange={pick}
        style={{ display: 'none' }}
      />
      <button
        type="button"
        disabled={disabled || busy}
        onClick={() => inputRef.current?.click()}
        style={{
          display: 'inline-flex', alignItems: 'center', gap: 5,
          padding: '4px 10px', borderRadius: 6, fontSize: 12, fontWeight: 600,
          border: '1.5px solid #11998e', background: busy ? '#f2f7f7' : 'white',
          color: '#0f6e6a', cursor: disabled || busy ? 'not-allowed' : 'pointer',
        }}
      >
        {busy ? <><Loader size={13} className="spin" /> 上传中…</> : <><ImagePlus size={13} /> {label}</>}
      </button>
      {error && <span role="alert" style={{ color: '#c53030', fontSize: 12 }}>{error}</span>}
    </span>
  )
}
