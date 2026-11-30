import '../../assets/auth/brand.css'
import './StudentTheme.css'

const courseTitles = { ai: '人工智能课', info: '信息科技课' }

export default function StudentWelcome({ username, course, description }) {
  const courseTitle = courseTitles[course]
  return (
    <section className={`campus-welcome campus-welcome--${course || 'select'}`} aria-labelledby="campus-welcome-title">
      <div className="campus-welcome-copy">
        {courseTitle && <p className="campus-welcome-course">{courseTitle}</p>}
        <h1 id="campus-welcome-title">欢迎回来{username && `，${username}`}！</h1>
        <p>{description}</p>
      </div>
    </section>
  )
}
