/**
 * 教师端答题分析的级联筛选：课程 → 年级 → 班级 → 大单元 → 小测。
 *
 * 后端 sessions 接口为每场小测附上 grades（内容年级）与 units（大单元），
 * 这里只做纯函数派生，页面负责请求与状态清理。
 */
import { GRADES } from '../../constants/grades.js'

const UNGROUPED_LABEL = '未分单元'

export function gradeRank(grade) {
  const index = GRADES.indexOf(grade)
  return index === -1 ? GRADES.length : index
}

function sessionGrades(session) {
  const values = Array.isArray(session?.grades) ? session.grades : []
  return values.map(value => String(value ?? '').trim()).filter(Boolean)
}

/** 年级候选：场次内容年级 ∪ 教师可见班级所在年级。 */
export function buildGradeOptions(sessions = [], gradeClasses = {}) {
  const values = new Set()
  ;(Array.isArray(sessions) ? sessions : []).forEach(session => {
    sessionGrades(session).forEach(grade => values.add(grade))
  })
  Object.keys(gradeClasses || {}).forEach(grade => {
    if (String(grade).trim()) values.add(String(grade).trim())
  })
  return [...values]
    .sort((a, b) => gradeRank(a) - gradeRank(b) || a.localeCompare(b, 'zh'))
    .map(value => ({ value, label: value }))
}

/** 某年级下的场次（未选年级时为空，小测必须落在年级之后）。 */
export function sessionsInGrade(sessions, grade) {
  if (!grade) return []
  return (Array.isArray(sessions) ? sessions : []).filter(
    session => sessionGrades(session).includes(grade),
  )
}

/** 大单元候选：该年级场次涉及的大单元，按接口返回顺序去重。 */
export function buildUnitOptions(sessions, grade) {
  const options = new Map()
  sessionsInGrade(sessions, grade).forEach(session => {
    const units = Array.isArray(session?.units) ? session.units : []
    units.forEach(unit => {
      const id = unit?.id
      if (id == null || id === '') return
      const key = String(id)
      if (options.has(key)) return
      options.set(key, { value: key, label: unit.label || `单元 ${key}` })
    })
  })
  return [...options.values()]
}

/** 选定年级 + 大单元后可选的小测；未选大单元时不限制。 */
export function filterSessions(sessions, { grade, unitId } = {}) {
  return sessionsInGrade(sessions, grade).filter(session => {
    if (!unitId) return true
    const units = Array.isArray(session?.units) ? session.units : []
    return units.some(unit => String(unit?.id) === String(unitId))
  })
}

function primaryUnitLabel(session, unitId) {
  const units = Array.isArray(session?.units) ? session.units : []
  const picked = unitId ? units.find(unit => String(unit?.id) === String(unitId)) : null
  const unit = picked || units[0]
  return unit?.label || UNGROUPED_LABEL
}

/** 小测按大单元分组，供 optgroup 展示；一场小测只出现一次。 */
export function buildSessionGroups(sessions, { grade, unitId } = {}) {
  const groups = new Map()
  filterSessions(sessions, { grade, unitId }).forEach(session => {
    const label = primaryUnitLabel(session, unitId)
    if (!groups.has(label)) groups.set(label, [])
    groups.get(label).push(session)
  })
  return [...groups.entries()].map(([label, rows]) => ({ label, sessions: rows }))
}

/** 班级候选：优先用该场小测的真实范围，退回教师可见年级班级。 */
export function buildClassOptions(grades, grade) {
  const rows = Array.isArray(grades) ? grades : []
  const matched = rows.find(item => String(item?.value) === String(grade))
  const classes = Array.isArray(matched?.classes) ? matched.classes : []
  return classes.map(item => ({
    value: String(item.value),
    label: item.label || `${item.value}班`,
  }))
}

/** 还没选定小测时，用年级→班级映射先给出班级候选。 */
export function buildClassOptionsFromMap(gradeClasses, grade) {
  const values = (gradeClasses || {})[grade]
  return (Array.isArray(values) ? values : []).map(value => ({
    value: String(value),
    label: `${value}班`,
  }))
}
