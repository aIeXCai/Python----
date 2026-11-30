import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { login } from '../../api/index.js'
import AuthLayout, { AuthErrorDialog, AuthField, AuthPassword } from './AuthLayout.jsx'

export default function TeacherLogin() {
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [validation, setValidation] = useState(false)
  const [error, setError] = useState('')
  const passwordRef = useRef(null)

  async function handleLogin(event) {
    event.preventDefault()
    if (loading || error) return
    if (!username.trim() || !password) {
      setValidation(true)
      return
    }
    setValidation(false)
    setLoading(true)
    try {
      await login(username.trim(), password)
      navigate('/teacher/dashboard')
    } catch (failure) {
      setError(failure.message || '暂时无法登录，请稍后重试')
    } finally {
      setLoading(false)
    }
  }

  function dismissError() {
    setError('')
    requestAnimationFrame(() => passwordRef.current?.focus())
  }

  return (
    <AuthLayout
      title="教师登录"
      description="使用教师账号进入课程管理"
      footer={<button type="button" onClick={() => navigate('/login')}><ArrowLeft size={15} /> 返回学生登录</button>}
    >
      <form onSubmit={handleLogin} noValidate>
        {validation && <p className="auth-field-error auth-form-error" role="alert">请填写用户名和密码</p>}
        <AuthField label="用户名">
          {(input) => (
            <input
              {...input}
              name="username"
              placeholder="请输入用户名"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="username"
            />
          )}
        </AuthField>
        <AuthPassword
          ref={passwordRef}
          name="password"
          placeholder="请输入密码"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          autoComplete="current-password"
        />
        <button className="auth-primary" type="submit" disabled={loading}>{loading ? '登录中…' : '教师登录'}</button>
      </form>
      {error && <AuthErrorDialog title="登录失败" message={error} onDismiss={dismissError} />}
    </AuthLayout>
  )
}
