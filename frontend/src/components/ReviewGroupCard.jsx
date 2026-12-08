import RichQuestionText from './RichQuestionText.jsx'
import { KIND_LABEL } from '../pages/student/info/operation/answers.js'

/**
 * 逐题解析的「一大题」卡片：一个场景 = 一张卡，卡里放该场景的若干小题。
 *
 * group 由 `reviewGroups.js#groupReviews` 产出：
 * {key, scenario, items[], points, earned, lost, correctCount, wrongCount, allCorrect, allWrong}
 * 小题由后端 `info_tech/result_review.py` 产出：
 * {position, kind, text, scenario, points, earned, ratio, is_correct, explanation,
 *  explanation_hidden, rows[]}
 *
 * 两种用法：
 * - mode="student"：卡里只放错题，卡头显示「共 n 小题 · 错 m 题」和「失 x 分」；
 * - mode="teacher"：卡里放整组小题（含做对的），卡头显示「得分 x / y 分」。
 */

const TONE = {
  correct: '#11998e',
  partial: '#b7791f',
  wrong: '#e53e3e',
  neutral: '#bbb',
}

function statusOf(review) {
  if (review.is_correct) return { tone: TONE.correct, label: '全对' }
  if (Number(review.ratio) > 0) return { tone: TONE.partial, label: '部分正确' }
  return { tone: TONE.wrong, label: '答错' }
}

function ItemBlock({ review, showScenarioIndex, showTitle = true }) {
  const rows = review.rows || []
  const status = statusOf(review)
  const total = Number(review.points) || 0
  const earned = Number(review.earned) || 0
  const scenario = review.scenario
  // 选择题的对照行是"一个选项一行"，标注方式与连线/排序不同
  const isChoice = review.kind === 'choice' || review.kind === 'single_choice'
  // HTML 编程题一空一行，学生要照着每个空把答案填回文件里，所以做对的空也要给参考答案
  const isHtml = review.kind === 'html_programming'

  return (
    <div data-testid={`review-item-${review.position}`} style={{ marginTop: 14 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 8, fontSize: 12 }}>
        {showTitle && (
          <>
            <span style={{ fontWeight: 800, color: '#333' }}>第 {review.position} 题</span>
            <span style={{ color: '#666' }}>{KIND_LABEL[review.kind] || '操作题'}</span>
            {showScenarioIndex && scenario?.index ? (
              <span style={{ color: '#0f6e56', background: '#e8f8f5', borderRadius: 999, padding: '2px 8px' }}>
                第 {scenario.index}/{scenario.question_count} 小题
              </span>
            ) : null}
          </>
        )}
        <span style={{ marginLeft: 'auto', color: status.tone, fontWeight: 700 }}>
          {status.label} · {earned} / {total} 分
        </span>
      </div>

      {(review.notes || []).length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginBottom: 8 }}>
          {review.notes.map((note, i) => (
            <div key={i} style={{ fontSize: 12, color: '#53388d', background: '#f5eafa', borderRadius: 6, padding: '4px 8px' }}>
              {note}
            </div>
          ))}
        </div>
      )}

      <div style={{ fontSize: '0.9rem', color: '#333', lineHeight: 1.7, marginBottom: 10 }}>
        <RichQuestionText value={review.text || ''} inline />
      </div>

      {rows.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 10 }}>
          {rows.map((row, index) => {
            // 选择题的干扰项既没选中也不是答案，不该打叉
            const neutral = !row.ok && row.picked === false
            const bg = row.ok ? '#e8f8f5' : neutral ? '#f7f8fa' : '#fff5f5'
            return (
              <div
                key={`${review.item_id}-${index}`}
                style={{
                  display: 'flex',
                  gap: 8,
                  alignItems: 'flex-start',
                  padding: '6px 10px',
                  borderRadius: 6,
                  background: bg,
                  fontSize: '0.83rem',
                  lineHeight: 1.5,
                }}
              >
                <span style={{ color: row.ok ? TONE.correct : neutral ? TONE.neutral : TONE.wrong, fontWeight: 800, flexShrink: 0 }}>
                  {row.ok ? '✓' : neutral ? '·' : '✗'}
                </span>
                <span style={{ color: neutral ? '#888' : '#333', flex: 1 }}>
                  <RichQuestionText value={row.label || ''} inline />
                  {isChoice ? (
                    <>
                      {row.ok && (
                        <span style={{ marginLeft: 6, color: TONE.correct, fontSize: '0.78rem', fontWeight: 700 }}>
                          ✓ 正确答案
                        </span>
                      )}
                      {!row.ok && row.picked && (
                        <span style={{ marginLeft: 6, color: TONE.wrong, fontSize: '0.78rem', fontWeight: 700 }}>
                          （你的选择）
                        </span>
                      )}
                    </>
                  ) : null}
                  {!isChoice && isHtml && (
                    <span style={{
                      display: 'block',
                      marginTop: 3,
                      fontSize: '0.78rem',
                      color: row.ok ? '#2f7d6d' : '#8a3b3b',
                    }}>
                      {row.ok ? '应填 ' : `你填 ${row.your || '未作答'} → 应填 `}
                      <code style={{
                        background: '#eef2f7',
                        borderRadius: 3,
                        padding: '1px 5px',
                        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
                        color: '#1b2a4a',
                      }}>
                        {row.correct}
                      </code>
                      {/* HTML 题会给出未命中原因（定位失败 / 标签被改 / 用了绝对路径） */}
                      {!row.ok && row.reason ? ` · ${row.reason}` : ''}
                    </span>
                  )}
                  {!isChoice && !isHtml && !row.ok && !neutral && (
                    <span style={{ display: 'block', color: '#8a3b3b', fontSize: '0.78rem' }}>
                      你的：{row.your || '未作答'} 正确：{row.correct}
                    </span>
                  )}
                </span>
              </div>
            )
          })}
        </div>
      )}

      {review.explanation ? (
        <div style={{
          padding: '10px 12px',
          background: '#f3f9ff',
          borderRadius: 6,
          fontSize: '0.82rem',
          color: '#2c5282',
          lineHeight: 1.65,
        }}>
          💡 <RichQuestionText value={review.explanation} inline />
        </div>
      ) : review.explanation_hidden ? null : (
        <p style={{ margin: 0, fontSize: '0.78rem', color: '#999' }}>本题题库里还没有写解析。</p>
      )}
    </div>
  )
}

export default function ReviewGroupCard({ group, mode = 'teacher' }) {
  if (!group) return null
  const items = group.items || []
  if (items.length === 0) return null

  const scenario = group.scenario
  const isStudent = mode === 'student'
  const tone = group.allCorrect ? TONE.correct : group.allWrong ? TONE.wrong : TONE.partial
  const questionCount = Number(scenario?.question_count) || items.length

  return (
    <section
      data-testid={scenario ? `review-group-${scenario.id}` : `review-solo-${items[0].position}`}
      style={{
        background: '#fff',
        borderRadius: 12,
        padding: '16px',
        borderLeft: `4px solid ${tone}`,
        marginBottom: 16,
      }}
    >
      <header style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        {scenario ? (
          <>
            <span style={{
              fontSize: 14, fontWeight: 800, color: '#0f3d33',
              background: '#e8f8f5', borderRadius: 6, padding: '3px 10px',
            }}>
              {scenario.name}
            </span>
            <span style={{ fontSize: 12, color: '#7a828a' }}>
              共 {questionCount} 小题
              {isStudent ? ` · 错 ${items.length} 题` : ''}
            </span>
          </>
        ) : (
          <>
            <span style={{ fontSize: 14, fontWeight: 800, color: '#333' }}>第 {items[0].position} 题</span>
            <span style={{ fontSize: 12, color: '#7a828a' }}>{KIND_LABEL[items[0].kind] || '操作题'}</span>
          </>
        )}
        <span style={{ marginLeft: 'auto', fontSize: 12, fontWeight: 700, color: tone }}>
          {isStudent
            ? `失 ${group.lost} 分`
            : `得分 ${group.earned} / ${group.points} 分`}
        </span>
      </header>

      {items.map((review, index) => (
        <div
          key={review.item_id}
          style={index > 0 ? { borderTop: '1px dashed #e8ecf3', paddingTop: 4 } : undefined}
        >
          <ItemBlock
            review={review}
            showScenarioIndex={Boolean(scenario)}
            showTitle={Boolean(scenario)}
          />
        </div>
      ))}
    </section>
  )
}
