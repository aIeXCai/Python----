import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext.jsx'
import { register } from '../../api/index.js'
import { gradeOptions } from '../../constants/grades.js'
import AuthLayout, { AuthErrorDialog, AuthField, AuthPassword } from './AuthLayout.jsx'

const emptyForm = {
  grade: '', class_num: '', display_name: '', student_number: '', password: '', confirmPassword: '',
}

const classOptions = Array.from({ length: 20 }, (_, i) => ({ value: String(i + 1), label: `${i + 1}班` }))
const studentNumberOptions = Array.from({ length: 50 }, (_, i) => ({ value: String(i + 1), label: i + 1 }))

function StudentSelect({ label, name, placeholder, options, error, value, onChange }) {
  return (
    <AuthField label={label} error={error}>
      {(input) => (
        <select {...input} name={name} value={value} onChange={onChange}>
          <option value="">{placeholder}</option>
          {options.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
        </select>
      )}
    </AuthField>
  )
}

export default function Login() {
  const [isRegister, setIsRegister] = useState(false)
  const [loading, setLoading] = useState(false)
  const [dialog, setDialog] = useState(null)
  const [fieldErrors, setFieldErrors] = useState({})
  const [loginForm, setLoginForm] = useState(emptyForm)
  const [regForm, setRegForm] = useState(emptyForm)
  const formRef = useRef(null)
  const { login: authLogin } = useAuth()
  const navigate = useNavigate()

  const form = isRegister ? regForm : loginForm
  const setForm = isRegister ? setRegForm : setLoginForm

  function field(name) {
    return {
      value: form[name],
      error: fieldErrors[name],
      onChange: (event) => {
        const value = event.target.value
        setForm((current) => ({ ...current, [name]: value }))
        if (fieldErrors[name]) setFieldErrors((current) => ({ ...current, [name]: undefined }))
      },
    }
  }

  function switchMode(registerMode) {
    if (loading) return
    setIsRegister(registerMode)
    setFieldErrors({})
    setDialog(null)
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (loading || dialog) return

    const errors = {}
    if (!form.grade) errors.grade = '请选择年级'
    if (!form.class_num) errors.class_num = '请选择班级'
    if (!form.display_name.trim()) errors.display_name = '请输入姓名'
    if (!form.student_number) errors.student_number = '请选择学号'
    if (!form.password) errors.password = '请输入密码'
    if (isRegister) {
      if (!form.confirmPassword) errors.confirmPassword = '请再次输入密码'
      else if (form.password !== form.confirmPassword) errors.confirmPassword = '两次输入的密码不一致'
    }
    setFieldErrors(errors)
    if (Object.keys(errors).length) return

    setLoading(true)
    try {
      const { grade, class_num, display_name, student_number, password } = form
      if (isRegister) {
        const data = await register({ grade, class_num, display_name: display_name.trim(), student_number, password, role: 'student' })
        localStorage.setItem('token', data.token)
        localStorage.setItem('user', JSON.stringify(data.user))
      } else {
        await authLogin('', password, grade, class_num, student_number)
      }
      navigate('/course-select')
    } catch (error) {
      const message = error.message || ''
      if (!isRegister && /找不到|不存在/.test(message)) {
        setDialog({ message: '找不到该年级班级学号的学生，请检查或先注册', field: 'student_number' })
      } else if (!isRegister && message.includes('密码')) {
        setDialog({ message: '密码错误，请重新输入', field: 'password' })
      } else {
        setDialog({ message: message || '暂时无法提交，请稍后重试' })
      }
    } finally {
      setLoading(false)
    }
  }

  function dismissError() {
    const target = dialog.field || 'submit'
    setDialog(null)
    requestAnimationFrame(() => formRef.current?.elements.namedItem(target)?.focus())
  }

  return (
    <AuthLayout
      title={isRegister ? '学生注册' : '入门登录'}
      description={isRegister ? '填写班级与学号，创建你的学生账号' : '填写真实信息，继续你的修炼旅程'}
      footer={<button type="button" onClick={() => navigate('/teacher-login')}>教师登录</button>}
    >
      <div className="auth-mode" role="group" aria-label="学生账号">
        <button type="button" aria-pressed={!isRegister} onClick={() => switchMode(false)} disabled={loading}>学生登录</button>
        <button type="button" aria-pressed={isRegister} onClick={() => switchMode(true)} disabled={loading}>学生注册</button>
      </div>
      <form ref={formRef} onSubmit={handleSubmit} noValidate>
        <div className="auth-field-grid">
          <StudentSelect label="年级" placeholder="请选择年级" options={gradeOptions} {...field('grade')} />
          <StudentSelect label="班级" placeholder="请选择班级" options={classOptions} {...field('class_num')} />
          <AuthField label="真实姓名" error={fieldErrors.display_name}>
            {(input) => {
              const { value, onChange } = field('display_name')
              return <input {...input} name="display_name" placeholder="请输入真实姓名" value={value} onChange={onChange} autoComplete="name" />
            }}
          </AuthField>
          <StudentSelect label="学号" name="student_number" placeholder="请选择学号" options={studentNumberOptions} {...field('student_number')} />
        </div>
        <AuthPassword
          key={isRegister ? 'register-password' : 'login-password'}
          name="password"
          placeholder={isRegister ? '请设置登录密码' : '请输入登录密码'}
          autoComplete={isRegister ? 'new-password' : 'current-password'}
          {...field('password')}
        />
        {isRegister && <AuthPassword label="确认密码" placeholder="请再次输入密码" autoComplete="new-password" {...field('confirmPassword')} />}
        <button className="auth-primary" name="submit" type="submit" disabled={loading}>
          {isRegister ? (loading ? '注册中…' : '注册并进入') : (loading ? '登录中…' : '进入修炼')}
        </button>
      </form>
      {dialog && <AuthErrorDialog title={isRegister ? '注册失败' : '登录失败'} message={dialog.message} onDismiss={dismissError} />}
    </AuthLayout>
  )
}
