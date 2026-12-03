import { useEffect, useRef } from 'react'
import { SHERPA_ART, SHERPA_CONDITION, SHERPA_NAME } from './achievement.js'

/**
 * 「白省夏尔巴」永久成就：金色登山者图标 + 说明弹窗。
 *
 * 两处展示（积分卡、班级风云榜）共用同一个按钮与弹窗，
 * 由父组件持有 open 状态，避免榜单每一行各挂一个 dialog。
 */
export function SherpaButton({ size = 'card', onClick }) {
  const board = size === 'board'
  return (
    <button
      type="button"
      className={`sherpa-button${board ? ' sherpa-button--board' : ''}`}
      onClick={onClick}
      aria-label={`查看${SHERPA_NAME}成就说明`}
      aria-haspopup="dialog"
      title={SHERPA_NAME}
    >
      <img
        src={SHERPA_ART}
        alt=""
        width={board ? 25 : 29}
        height={board ? 25 : 29}
        loading="lazy"
        decoding="async"
      />
    </button>
  )
}

/**
 * 成就说明弹窗。`count` 只在本人页面从收藏册拿到，他人榜单不传，
 * 因此别人的弹窗只显示「已获得」，不泄露对方的收集明细。
 */
export function SherpaDialog({ open, count = null, onClose }) {
  const ref = useRef(null)

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) {
      // 老 WebView 没有 showModal：退化成普通打开，内容仍然可读。
      if (typeof dialog.showModal === 'function') dialog.showModal()
      else dialog.setAttribute('open', '')
      dialog.querySelector('.sherpa-dialog-ok')?.focus()
    }
    if (!open && dialog.open) {
      if (typeof dialog.close === 'function') dialog.close()
      else dialog.removeAttribute('open')
    }
  }, [open])

  return (
    <dialog
      ref={ref}
      className="sherpa-dialog"
      aria-labelledby="sherpa-dialog-title"
      aria-describedby="sherpa-dialog-desc"
      onClose={onClose}
      onCancel={onClose}
      onClick={event => { if (event.target === ref.current) onClose?.() }}
    >
      <div className="sherpa-dialog-top">
        <button type="button" className="sherpa-dialog-close" onClick={onClose} aria-label="关闭成就说明">
          ×
        </button>
        <img src={SHERPA_ART} alt="" width="90" height="90" />
        <p>永久登山成就</p>
        <h2 id="sherpa-dialog-title">{SHERPA_NAME}</h2>
      </div>
      <div className="sherpa-dialog-body">
        <p id="sherpa-dialog-desc">{SHERPA_CONDITION}。</p>
        <p>
          {typeof count === 'number'
            ? `已完成 ${count} / 14 · 获得后持续展示`
            : '已获得 · 永久称号，持续展示'}
        </p>
        <button type="button" className="sherpa-dialog-ok" onClick={onClose}>知道了</button>
      </div>
    </dialog>
  )
}
