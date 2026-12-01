import { describe, expect, it } from 'vitest'
import {
  buildClassOptions,
  buildClassOptionsFromMap,
  buildGradeOptions,
  buildSessionGroups,
  buildUnitOptions,
  filterSessions,
  gradeRank,
  sessionsInGrade,
} from './answerAnalysisFilters.js'

const SESSIONS = [
  {
    id: 1, title: '七上小测', status: 'closed',
    grades: ['七年级'], units: [{ id: 11, label: '第一单元 数据' }],
  },
  {
    id: 2, title: '七下小测', status: 'closed',
    grades: ['七年级'], units: [{ id: 12, label: '第二单元 算法' }, { id: 11, label: '第一单元 数据' }],
  },
  {
    id: 3, title: '八上小测', status: 'closed',
    grades: ['八年级'], units: [{ id: 21, label: '第三单元 网络' }],
  },
  { id: 4, title: '纯操作题', status: 'open', grades: [], units: [] },
]

describe('答题分析级联筛选', () => {
  it('年级按 GRADES 顺序排列，并并入教师可见班级所在年级', () => {
    expect(buildGradeOptions(SESSIONS, { 八年级: ['3'], 九年级: ['9'] }))
      .toEqual([
        { value: '七年级', label: '七年级' },
        { value: '八年级', label: '八年级' },
        { value: '九年级', label: '九年级' },
      ])
    expect(gradeRank('七年级')).toBeLessThan(gradeRank('八年级'))
    expect(gradeRank('未知年级')).toBe(6)
  })

  it('未选年级时下游一律为空，不把全课程小测摊平', () => {
    expect(sessionsInGrade(SESSIONS, '')).toEqual([])
    expect(buildUnitOptions(SESSIONS, '')).toEqual([])
    expect(filterSessions(SESSIONS, { grade: '' })).toEqual([])
    expect(buildSessionGroups(SESSIONS, { grade: '' })).toEqual([])
  })

  it('大单元按年级去重并保持接口顺序', () => {
    expect(buildUnitOptions(SESSIONS, '七年级')).toEqual([
      { value: '11', label: '第一单元 数据' },
      { value: '12', label: '第二单元 算法' },
    ])
    expect(buildUnitOptions(SESSIONS, '八年级')).toEqual([
      { value: '21', label: '第三单元 网络' },
    ])
  })

  it('选定大单元后只留该单元下的小测', () => {
    expect(filterSessions(SESSIONS, { grade: '七年级' }).map(row => row.id)).toEqual([1, 2])
    expect(filterSessions(SESSIONS, { grade: '七年级', unitId: '11' }).map(row => row.id)).toEqual([1, 2])
    expect(filterSessions(SESSIONS, { grade: '七年级', unitId: '12' }).map(row => row.id)).toEqual([2])
    expect(filterSessions(SESSIONS, { grade: '八年级', unitId: '12' })).toEqual([])
  })

  it('小测按大单元分组，一场只出现一次，没挂单元归到未分单元', () => {
    const groups = buildSessionGroups(SESSIONS, { grade: '七年级' })
    expect(groups.map(group => group.label)).toEqual(['第一单元 数据', '第二单元 算法'])
    expect(groups.flatMap(group => group.sessions.map(row => row.id))).toEqual([1, 2])

    const picked = buildSessionGroups(SESSIONS, { grade: '七年级', unitId: '12' })
    expect(picked).toEqual([{ label: '第二单元 算法', sessions: [SESSIONS[1]] }])

    const ungrouped = buildSessionGroups(
      [{ id: 9, title: '无单元', status: 'open', grades: ['七年级'], units: [] }],
      { grade: '七年级' },
    )
    expect(ungrouped).toEqual([{ label: '未分单元', sessions: [expect.objectContaining({ id: 9 })] }])
  })

  it('班级候选：本场范围优先，未选小测回落年级映射', () => {
    const grades = [{
      value: '七年级', label: '七年级',
      classes: [{ value: 1, label: '1班' }, { value: 2, label: '2班' }],
    }]
    expect(buildClassOptions(grades, '七年级')).toEqual([
      { value: '1', label: '1班' },
      { value: '2', label: '2班' },
    ])
    expect(buildClassOptions(grades, '八年级')).toEqual([])
    expect(buildClassOptionsFromMap({ 七年级: ['1', '3'] }, '七年级')).toEqual([
      { value: '1', label: '1班' },
      { value: '3', label: '3班' },
    ])
    expect(buildClassOptionsFromMap({}, '七年级')).toEqual([])
  })
})
