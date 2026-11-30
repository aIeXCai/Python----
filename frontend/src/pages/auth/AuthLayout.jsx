import { useEffect, useId, useRef, useState } from 'react'
import { AlertCircle, Eye, EyeOff } from 'lucide-react'
import schoolLogo from '../../assets/auth/school-logo.webp'
import '../../assets/auth/brand.css'
import './auth.css'

const fontOptions = [
  ['mashan', 'A · 马善政楷书'],
  ['zhimang', 'B · 志莽行书'],
  ['longcang', 'C · 龙藏体'],
]
const fontKey = 'baisheng-auth-font'
const defaultFont = 'longcang'

export default function AuthLayout({ title, description, footer, children }) {
  const [font, setFont] = useState(() => {
    const saved = import.meta.env.DEV ? sessionStorage.getItem(fontKey) : null
    return fontOptions.some(([id]) => id === saved) ? saved : defaultFont
  })

  function changeFont(event) {
    const next = event.target.value
    setFont(next)
    sessionStorage.setItem(fontKey, next)
  }

  return (
    <main className="auth-page" data-font={font}>
      <header className="auth-brand">
        <img src={schoolLogo} width="82" height="82" alt="白云实验学校校徽" />
        <div>
          <div className="auth-brush auth-brand-title">白省修仙传</div>
          <p>白云实验学校 · 信息课修炼场</p>
        </div>
      </header>
      <div className="auth-tagline">
        <p className="auth-brush">以代码为诀，赴白省之约。</p>
        <p>从打字入门，一路修到校史留名。</p>
      </div>
      <section className="auth-card" aria-labelledby="auth-title">
        <h1 id="auth-title">{title}</h1>
        <p className="auth-description">{description}</p>
        {children}
        {footer && <footer className="auth-footer">{footer}</footer>}
      </section>
      {import.meta.env.DEV && (
        <label className="auth-font-picker">
          字体预览
          <select value={font} onChange={changeFont}>
            {fontOptions.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
      )}
    </main>
  )
}

export function AuthField({ label, error, children }) {
  const id = useId()
  const input = {
    id,
    'aria-invalid': error ? true : undefined,
    'aria-describedby': error ? `${id}-error` : undefined,
  }
  return (
    <div className="auth-field">
      <label htmlFor={id}>{label}</label>
      {children(input)}
      {error && <p id={`${id}-error`} className="auth-field-error">{error}</p>}
    </div>
  )
}

export function AuthPassword({ label = '密码', error, ...props }) {
  const [visible, setVisible] = useState(false)
  return (
    <AuthField label={label} error={error}>
      {(input) => (
        <div className="auth-password">
          <input {...input} {...props} type={visible ? 'text' : 'password'} />
          <button
            type="button"
            aria-label={visible ? `隐藏${label}` : `显示${label}`}
            onClick={() => setVisible(!visible)}
          >
            {visible ? <EyeOff size={17} /> : <Eye size={17} />}
          </button>
        </div>
      )}
    </AuthField>
  )
}

export function AuthErrorDialog({ title, message, onDismiss }) {
  const ref = useRef(null)
  const titleId = useId()
  const messageId = useId()
  useEffect(() => {
    const dialog = ref.current
    if (typeof dialog.showModal === 'function') {
      if (!dialog.open) dialog.showModal()
    } else {
      dialog.setAttribute('open', '')
    }
    return () => {
      if (dialog.open && typeof dialog.close === 'function') dialog.close()
    }
  }, [])

  return (
    <dialog
      className="auth-error-dialog"
      ref={ref}
      role="alertdialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={messageId}
      onCancel={(event) => {
        event.preventDefault()
        onDismiss()
      }}
    >
      <AlertCircle className="auth-error-icon" size={26} aria-hidden="true" />
      <h2 id={titleId}>{title}</h2>
      <p id={messageId}>{message}</p>
      <button type="button" className="auth-primary" onClick={onDismiss}>返回修改</button>
    </dialog>
  )
}
