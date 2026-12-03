import { useLayoutEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { getCurrentUser } from '../../api/index.js'
import Navbar from '../../components/Navbar.jsx'
import { typingApi, typingError } from '../../api/typing.js'
import '../../assets/auth/brand.css'
import './StudentTheme.css'

function setCurrentAttempt(id) {
  const url = new URL(window.location.href)
  if (id) url.searchParams.set('attempt', id)
  else url.searchParams.delete('attempt')
  window.history.replaceState(window.history.state, '', url)
}

export default function TypingStudent() {
  const frame = useRef(null)
  const navigate = useNavigate()
  const user = getCurrentUser()

  useLayoutEffect(() => {
    const controller = new AbortController()
    const signal = controller.signal

    async function handle(event) {
      if (event.origin !== window.location.origin || event.source !== frame.current?.contentWindow) return
      if (event.data?.channel !== 'typing-workspace') return

      const { id, action, data } = event.data
      if (action === 'home') {
        navigate('/course-select')
        return
      }
      const send = (value, error) => {
        if (!signal.aborted) {
          event.source.postMessage({ channel: 'typing-response', id, value, error }, event.origin)
        }
      }
      try {
        switch (action) {
          case 'load': {
            const explicit = new URLSearchParams(window.location.search).get('attempt')
            if (explicit && /^\d+$/.test(explicit)) {
              try {
                send({ attempt: await typingApi.attempt(explicit, signal) })
                break
              } catch (error) {
                if (error.status !== 404) throw error
                setCurrentAttempt(null)
              }
            }
            const state = await typingApi.activities(signal)
            if (state.active_attempt_id) {
              const attempt = await typingApi.attempt(state.active_attempt_id, signal)
              setCurrentAttempt(attempt.id)
              send({ attempt })
            } else {
              send({ activity: state.activities[0] ?? null, rotationInMs: state.rotation_in_ms })
            }
            break
          }
          case 'start': {
            const attempt = await typingApi.start(data, signal)
            if (!signal.aborted) setCurrentAttempt(attempt.id)
            send(attempt)
            break
          }
          case 'today-bests':
            send(await typingApi.todayBests(signal))
            break
          case 'summits':
            // 收藏只读本人，仍走同源桥与登录态；iframe 不能自己写「已获得」
            send(await typingApi.summits(signal))
            break
          case 'board':
            send(await typingApi.board(data.activity, data.language, signal))
            break
          case 'sync':
            send(await typingApi.sync(data.attempt, {
              seq: data.seq,
              segments: data.segments,
              complete: Boolean(data.complete),
            }, signal))
            break
          case 'pause':
            send(await typingApi.pause(data.attempt, { seq: data.seq, segments: data.segments }, signal))
            break
          case 'resume':
            send(await typingApi.resume(data.attempt, signal))
            break
          case 'clear':
            setCurrentAttempt(null)
            send(null)
            break
        }
      } catch (error) {
        send(null, typingError(error))
      }
    }

    window.addEventListener('message', handle)
    return () => {
      controller.abort()
      window.removeEventListener('message', handle)
    }
  }, [navigate])

  return (
    <div className="page-bg campus-student campus-typing-shell">
      <Navbar username={user.display_name || user.username || ''} grade={user.grade} class_num={user.class_num} campusTheme />
      <iframe
        className="campus-typing-frame"
        ref={frame}
        title="打字登山"
        src={`${import.meta.env.BASE_URL}typing-workspace/index.html`}
      />
    </div>
  )
}
