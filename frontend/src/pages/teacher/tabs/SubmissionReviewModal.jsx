import { useEffect, useState } from 'react'
import { Download, Loader, X } from 'lucide-react'
import ReviewGroupCard from '../../../components/ReviewGroupCard.jsx'
import groupReviews from '../../../components/reviewGroups.js'
import { downloadInfoSubmissionHtmlFile, getAdminSubmissionReview } from '../../../api/info.js'

/**
 * 教师端「看答卷」：展示某位学生某次提交的逐题解析。
 *
 * 结构与学生在成绩页看到的完全一致（同一份 build_question_reviews），
 * 老师据此可以直接对着小项讲评。HTML 编程题额外提供原件下载，
 * 方便当面打开学生交的网页核对效果。
 */
export default function SubmissionReviewModal({ attemptId, studentName, onClose }) {
  const [state, setState] = useState({ loading: true, data: null, error: '' })
  const [downloading, setDownloading] = useState('')
  const [downloadError, setDownloadError] = useState('')

  useEffect(() => {
    let alive = true
    getAdminSubmissionReview(attemptId)
      .then(payload => { if (alive) setState({ loading: false, data: payload, error: '' }) })
      .catch(err => { if (alive) setState({ loading: false, data: null, error: err.message || '加载答卷失败' }) })
    return () => { alive = false }
  }, [attemptId])

  useEffect(() => {
    const onKey = event => { if (event.key === 'Escape') onClose?.() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const { loading, data, error } = state

  const reviews = data?.question_reviews || []
  const maxPoints = Number(data?.max_points) || 0
  const points = Number(data?.points) || 0
  const htmlReviews = reviews.filter(review => review.kind === 'html_programming')

  const downloadOriginal = async (review) => {
    setDownloading(review.item_id)
    setDownloadError('')
    try {
      const blob = await downloadInfoSubmissionHtmlFile(attemptId, review.item_id)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      // 学生可能改名，优先用存档里的原始文件名
      const saved = review.user_answer?.filename || `第${review.position}题.html`
      link.download = saved
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 10000)
    } catch (err) {
      setDownloadError(err?.message || '下载原件失败')
    } finally {
      setDownloading('')
    }
  }

  return (
    <div
      role="dialog"
      aria-label="答卷详情"
      onClick={event => { if (event.target === event.currentTarget) onClose?.() }}
      style={{
        position: 'fixed', inset: 0, zIndex: 60,
        background: 'rgba(15,23,42,0.45)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        padding: 20,
      }}
    >
      <div style={{
        width: '100%', maxWidth: 780, maxHeight: '88vh',
        background: '#f5f7fa', borderRadius: 14, overflow: 'hidden',
        display: 'flex', flexDirection: 'column',
        boxShadow: '0 20px 50px rgba(0,0,0,0.25)',
      }}>
        <div style={{
          display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
          padding: '14px 18px', background: '#fff', borderBottom: '1px solid #e8ecf3',
        }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <strong style={{ fontSize: 15, color: '#1f2937' }}>
              {studentName || data?.student?.display_name || '学生'} 的答卷
            </strong>
            <span style={{ fontSize: 12, color: '#7a8596' }}>
              {data?.session_title || ''}
              {data?.student ? ` · ${data.student.class_num || '—'}班 · 学号 ${data.student.student_number || '—'}` : ''}
              {data?.submitted_at ? ` · ${new Date(data.submitted_at).toLocaleString('zh-CN')}` : ''}
            </span>
          </div>
          {data && (
            <span style={{
              marginLeft: 'auto', fontSize: 13, fontWeight: 700, color: '#0f6e56',
              background: '#e8f8f5', borderRadius: 999, padding: '4px 12px',
            }}>
              卷面 {points} / {maxPoints} 分
              {data.score != null ? ` · 百分制 ${Number(data.score).toFixed(1)}` : ''}
            </span>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭答卷"
            style={{
              border: '1px solid #e2e6ee', background: '#fff', color: '#555',
              borderRadius: 8, width: 30, height: 30, cursor: 'pointer',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}
          >
            <X size={16} />
          </button>
        </div>

        <div style={{ flex: 1, overflow: 'auto', padding: 18 }}>
          {loading && (
            <div style={{ textAlign: 'center', padding: 40, color: '#7a8596' }}>
              <Loader size={28} className="spin" />
              <p style={{ marginTop: 10 }}>加载答卷中…</p>
            </div>
          )}
          {!loading && error && (
            <div style={{
              padding: 14, borderRadius: 10, background: '#fff5f5',
              color: '#b42318', border: '1px solid #f3c1c1', fontSize: 13,
            }}>
              {error}
            </div>
          )}
          {!loading && !error && reviews.length === 0 && (
            <p style={{ textAlign: 'center', color: '#7a8596', fontSize: 13 }}>这份答卷没有可展示的题目。</p>
          )}
          {!loading && !error && htmlReviews.length > 0 && (
            <div style={{
              display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap',
              padding: '10px 12px', marginBottom: 12, borderRadius: 10,
              background: '#fff', border: '1px solid #e2e6ee',
            }}>
              <span style={{ fontSize: 12, color: '#7a8596' }}>HTML 原件</span>
              {htmlReviews.map(review => (
                <button
                  key={review.item_id}
                  type="button"
                  onClick={() => downloadOriginal(review)}
                  disabled={downloading === review.item_id}
                  style={{
                    display: 'inline-flex', alignItems: 'center', gap: 5,
                    padding: '5px 10px', borderRadius: 7, cursor: 'pointer',
                    border: '1px solid #0f6e56', background: '#f2faf7',
                    color: '#0f6e56', fontSize: 12, fontWeight: 700,
                    opacity: downloading === review.item_id ? 0.6 : 1,
                  }}
                >
                  {downloading === review.item_id
                    ? <Loader size={12} className="spin" />
                    : <Download size={12} />}
                  第 {review.position} 题
                </button>
              ))}
              {downloadError && (
                <span style={{ fontSize: 12, color: '#b42318' }}>{downloadError}</span>
              )}
            </div>
          )}
          {!loading && !error && groupReviews(reviews).map(group => (
            <ReviewGroupCard key={group.key} group={group} mode="teacher" />
          ))}
        </div>
      </div>
    </div>
  )
}
