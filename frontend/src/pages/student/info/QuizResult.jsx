import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import Navbar from '../../../components/Navbar.jsx'
import RichQuestionText from '../../../components/RichQuestionText.jsx'
import ReviewGroupCard from '../../../components/ReviewGroupCard.jsx'
import groupReviews from '../../../components/reviewGroups.js'
import { getInfoQuizResult } from '../../../api/info.js'
import { Loader, ArrowLeft, Award } from 'lucide-react'
import { RARITY_META } from './hexEffects.js'

async function copyText(text) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch { /* 降级到 execCommand */ }
  const area = document.createElement('textarea')
  area.value = text
  area.style.position = 'fixed'
  area.style.opacity = '0'
  document.body.appendChild(area)
  area.select()
  let ok = false
  try { ok = document.execCommand('copy') } catch { ok = false }
  document.body.removeChild(area)
  return ok
}

export default function QuizResult() {
  const { sessionId } = useParams()

  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [username, setUsername] = useState('')
  const [grade, setGrade] = useState('')
  const [classNum, setClassNum] = useState('')
  const [copyTip, setCopyTip] = useState('')

  useEffect(() => {
    const raw = localStorage.getItem('user')
    if (raw) {
      try {
        const u = JSON.parse(raw)
        setUsername(u.display_name || u.username || '')
        setGrade(u.grade || '')
        setClassNum(u.class_num || '')
      } catch {}
    }
    loadResult()
  }, [sessionId])

  const loadResult = async () => {
    setLoading(true)
    setError('')
    try {
      const data = await getInfoQuizResult(sessionId)
      setResult(data)
    } catch (err) {
      setError('加载成绩失败：' + (err.message || String(err)))
    } finally {
      setLoading(false)
    }
  }

  const getScoreClass = (score) => {
    if (score >= 90) return '#38ef7d'
    if (score >= 70) return '#f6c90e'
    return '#e53e3e'
  }

  if (loading) {
    return (
      <div className="page-bg" style={{ '--bg-gradient': 'linear-gradient(135deg, #11998e 0%, #38ef7d 100%)' }}>
        <Navbar username={username} grade={grade} class_num={classNum} />
        <div className="loading-state" style={{ marginTop: 80 }}>
          <Loader size={40} className="spin" />
          <p>加载成绩中...</p>
        </div>
      </div>
    )
  }

  if (error || !result || result.error) {
    return (
      <div className="page-bg" style={{ '--bg-gradient': 'linear-gradient(135deg, #11998e 0%, #38ef7d 100%)' }}>
        <Navbar username={username} grade={grade} class_num={classNum} />
        <div style={{ textAlign: 'center', marginTop: 80, padding: '40px' }}>
          <p style={{ color: '#e53e3e', marginBottom: 16 }}>{error}</p>
          <Link to="/student/dashboard?course=info" className="btn btn-secondary">返回主页</Link>
        </div>
      </div>
    )
  }

  const { quiz_title, score, total_count, correct_count, submitted_at, question_results = [], can_retry = false, hex } = result
  // 后端已把分数收敛在 0–100，这里再兜一层，防止历史脏数据把圆环画崩
  const safeScore = Math.min(100, Math.max(0, Number(score) || 0))
  const hexCard = hex?.card || null
  const hexMeta = hexCard ? RARITY_META[hexCard.rarity] || RARITY_META.gray : null
  const skipPositions = hex?.skip_positions || []
  const quizPoints = Number(result.quiz_points) || 0
  const reviews = result.legacy_record ? [] : (result.question_reviews || [])

  return (
    <div className="page-bg" style={{ '--bg-gradient': 'linear-gradient(135deg, #11998e 0%, #38ef7d 100%)' }}>
      <Navbar username={username} grade={grade} class_num={classNum} />

      <main className="main-content" style={{ maxWidth: 680 }}>
        {/* 成绩总览 */}
        <div style={{
          background: '#fff',
          borderRadius: 16,
          padding: '32px',
          textAlign: 'center',
          boxShadow: '0 4px 20px rgba(0,0,0,0.1)',
          marginBottom: 24,
        }}>
          <h2 style={{ margin: '0 0 8px', fontSize: '1.2rem', color: '#333' }}>{quiz_title}</h2>
          <p style={{ margin: '0 0 24px', color: '#888', fontSize: '0.85rem' }}>
            提交时间：{submitted_at ? new Date(submitted_at).toLocaleString('zh-CN') : '-'}
          </p>

          <div style={{ display: 'flex', justifyContent: 'center', gap: 32, marginBottom: 24 }}>
            {/* 分数圆环 */}
            <div style={{ position: 'relative', width: 120, height: 120 }}>
              <svg width="120" height="120" viewBox="0 0 120 120">
                <circle cx="60" cy="60" r="52" fill="none" stroke="#e0e0e0" strokeWidth="10" />
                <circle
                  cx="60" cy="60" r="52" fill="none"
                  stroke={getScoreClass(safeScore)}
                  strokeWidth="10"
                  strokeLinecap="round"
                  strokeDasharray={`${(safeScore / 100) * 327} 327`}
                  transform="rotate(-90 60 60)"
                  style={{ transition: 'stroke-dasharray 1s ease' }}
                />
              </svg>
              <div style={{
                position: 'absolute',
                inset: 0,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
              }}>
                <span style={{ fontSize: '2rem', fontWeight: 800, color: getScoreClass(safeScore) }}>{safeScore}</span>
                <span style={{ fontSize: '0.75rem', color: '#888' }}>分</span>
              </div>
            </div>

            {/* 统计数字 */}
            <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 10, textAlign: 'left' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: '1rem', color: '#38ef7d' }}>✓ 正确 {correct_count} 题</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: '1rem', color: '#e53e3e' }}>✗ 错误 {total_count - correct_count} 题</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Award size={20} color="#f6c90e" />
                <span style={{ fontSize: '1rem' }}>
                  {Number(result.max_points) > 0
                    ? `卷面 ${Number(result.points) || 0} / ${Number(result.max_points)} 分`
                    : '总分 100 分'}
                </span>
              </div>
              {hexCard && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <span
                    style={{
                      fontSize: 12,
                      padding: '3px 9px',
                      borderRadius: 999,
                      background: hexMeta.bg,
                      color: hexMeta.text,
                      border: `1px solid ${hexMeta.border}`,
                    }}
                  >
                    {hexMeta.label}海克斯 · {hexCard.name}
                  </span>
                </div>
              )}
            </div>
          </div>

          <div style={{
            fontSize: '1.1rem',
            fontWeight: 700,
            color: getScoreClass(safeScore),
          }}>
            {safeScore >= 90 ? '🌟 优秀！' : safeScore >= 70 ? '👍 良好，继续加油！' : '💪 继续努力！'}
          </div>
          <div style={{ background: '#eaf8f4', color: '#12604b', borderRadius: 10, margin: '16px auto 0', padding: '10px 12px' }}>
            <p style={{ margin: 0, fontSize: 15, fontWeight: 700 }}>本次小测积分 +{quizPoints}</p>
            <p style={{ margin: '4px 0 0', fontSize: 12 }}>完成小测可获得积分。同一场按最高分累计，重做提分只补差额。</p>
          </div>
          {hexCard && (
            <p style={{ margin: '10px 0 0', fontSize: 12, color: '#7a828a' }}>
              本场海克斯：{hexCard.name}；上方为最终成绩
            </p>
          )}
          {hex?.full_score_awarded && (
            <p style={{ margin: '6px 0 0', fontSize: 13, color: '#53388d' }}>
              满分通行证已生效。本次按 100 分结算，答题统计保留实际答对题数。
            </p>
          )}
          {hex?.rescued_count > 0 && (
            <p style={{ margin: '6px 0 0', fontSize: 13, color: '#53388d' }}>
              奇迹逆转挽救了 {hex.rescued_count} 道错题。
            </p>
          )}
          {Number(hex?.bonus_points) > 0 && (
            <p style={{ margin: '6px 0 0', fontSize: 14, fontWeight: 700, color: '#53388d' }}>
              彩色海克斯奖励已到账：+{Number(hex.bonus_points)} 积分
            </p>
          )}
          {Number(hex?.purple_bonus_points) > 0 && (
            <p style={{ margin: '6px 0 0', fontSize: 14, fontWeight: 700, color: '#53388d' }}>
              紫色海克斯奖励已到账：+{Number(hex.purple_bonus_points)} 积分
            </p>
          )}
          {hex?.redraw_coupon_awarded && (
            <p style={{ margin: '6px 0 0', fontSize: 14, fontWeight: 700, color: '#53388d' }}>
              已获得一张换运券，下次积分换卡自动抵扣 50 积分。
            </p>
          )}
          {hex?.protected_position != null && (
            <p style={{ margin: '6px 0 0', fontSize: 13, color: '#53388d' }}>
              第 {hex.protected_position} 题按答对计分，仍按整卷 {total_count} 题结算。
            </p>
          )}
          {Number(hex?.score_bonus) > 0 && (
            <p style={{ margin: '6px 0 0', fontSize: 13, color: '#53388d' }}>
              海克斯额外加 {Number(hex.score_bonus)} 分。
            </p>
          )}
          {Number(hex?.classmate_points) > 0 && (
            <p style={{ margin: '6px 0 0', fontSize: 14, fontWeight: 700, color: '#53388d' }}>
              全班同喜奖励已到账：+{Number(hex.classmate_points)} 积分
            </p>
          )}
          {skipPositions.length > 0 && (
            <p style={{ margin: '6px 0 0', fontSize: 12, color: '#0f6e56' }}>
              第 {skipPositions.join('、')} 题已跳过，不计入总分（按 {total_count} 题计分）
            </p>
          )}
        </div>

        {/* 错题解析：只列做错的题，同一场景的错题合成一张卡 */}
        {result.legacy_record && !result.analysis_available && (
          <div style={{ marginBottom: 24, padding: '14px 16px', background: '#fff8e1', borderRadius: 8, color: '#8a6300' }}>
            这是一条历史成绩，题库内容已变化，逐题解析无法可靠还原。
          </div>
        )}
        {(() => {
          const wrongReviews = reviews.filter(review => !review.is_correct)
          // 海克斯的各种"救回来的题"仍按题号挂回对应小题，避免合并卡片后提示丢失
          const hexById = new Map((question_results || []).map(row => [row.question_id, row]))
          const withNotes = wrongReviews.map(review => {
            const flag = hexById.get(review.item_id)
            if (!flag) return review
            const notes = []
            if (flag.rescued) notes.push('奇迹逆转已挽救此题，计入最终得分。')
            if (flag.backup_hit) notes.push('备选答案命中，本题按答对计分。')
            else if (flag.protected) notes.push('本题已保护，按答对计分。')
            else if (flag.partial_credit) notes.push('本题计入部分抵扣。')
            if (flag.exempted) notes.push('本题已被免死金牌豁免，仍按得分计入')
            return notes.length ? { ...review, notes } : review
          })

          const copyWrongCards = async () => {
            const plain = value => String(value || '').replace(/<[^>]+>/g, '').trim()
            const lines = [`【错题卡】${quiz_title}`]
            withNotes.forEach((review, index) => {
              const tag = review.scenario?.name ? `［${review.scenario.name}］` : ''
              lines.push(`${index + 1}. ${tag}${plain(review.text)}`)
              ;(review.rows || [])
                .filter(row => !row.ok && row.picked !== false)
                .forEach(row => lines.push(`   你的：${row.your || '未作答'}｜正确：${row.correct}`))
              if (review.explanation) lines.push(`   解析：${plain(review.explanation)}`)
            })
            const ok = await copyText(lines.join('\n'))
            setCopyTip(ok ? '已复制到剪贴板' : '复制失败，请手动选中')
            window.setTimeout(() => setCopyTip(''), 2500)
          }

          if (withNotes.length === 0) {
            if (reviews.length === 0) return null
            return (
              <div style={{
                marginBottom: 24, padding: '18px 20px', background: '#fff', borderRadius: 12,
                borderLeft: '4px solid #11998e', color: '#12604b', fontWeight: 700, fontSize: 14,
              }}>
                🎉 本次小测全部答对，没有错题。
              </div>
            )
          }

          const groups = groupReviews(withNotes)
          return (
            <div style={{ marginBottom: 24 }}>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, marginBottom: 12, flexWrap: 'wrap' }}>
                <h3 style={{ margin: 0, fontSize: '1rem', color: '#333' }}>错题解析</h3>
                <span style={{ fontSize: 12, color: '#888' }}>
                  共 {withNotes.length} 道错题，按场景归类；操作题按小项给分，连线一对、匹配一空、排序一位各算一项
                </span>
                {hexCard?.id === 'wrong_collector' && (
                  <>
                    <button type="button" className="btn btn-secondary" style={{ fontSize: 12, padding: '4px 10px' }} onClick={copyWrongCards}>
                      复制错题卡
                    </button>
                    {copyTip && <span style={{ fontSize: 12, color: '#0f6e56' }}>{copyTip}</span>}
                  </>
                )}
              </div>
              {groups.map(group => (
                <ReviewGroupCard key={group.key} group={group} mode="student" />
              ))}
            </div>
          )
        })()}

        {/* 返回列表；开放中的小测可以直接开始新一轮作答 */}
        <div style={{ display: 'flex', justifyContent: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 40 }}>
          <Link
            to="/student/dashboard?course=info"
            className="btn btn-secondary"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 8, padding: '12px 28px', fontSize: '1rem' }}
          >
            <ArrowLeft size={18} /> 返回列表
          </Link>
          {can_retry && (
            <Link
              to={`/student/quiz/${sessionId}`}
              className="btn btn-primary"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 8, padding: '12px 28px', fontSize: '1rem' }}
            >
              再做一次
            </Link>
          )}
        </div>
      </main>
    </div>
  )
}
