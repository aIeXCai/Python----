import { describe, it, expect, vi, beforeEach } from 'vitest'

const request = vi.fn()
vi.mock('./index.js', () => ({ request: (...args) => request(...args) }))

import {
  getAnswerAnalysis,
  getAnswerAnalysisFilters,
  getAnswerAnalysisSessions,
} from './answerAnalysis.js'

describe('答题分析 API 适配', () => {
  beforeEach(() => {
    request.mockReset()
  })

  it('解包后端 { sessions, grade_classes } 响应', async () => {
    const sessions = [{ id: 1, title: '演示小测', status: 'open', grades: ['七年级'], units: [{ id: 9, label: '第一单元' }] }]
    request.mockResolvedValue({ sessions, grade_classes: { 七年级: ['1', '2'] } })
    await expect(getAnswerAnalysisSessions('info')).resolves.toEqual({
      sessions,
      gradeClasses: { 七年级: ['1', '2'] },
    })
    expect(request).toHaveBeenCalledWith('/admin/info/answer-analysis/sessions/')
  })

  it('兼容裸数组响应', async () => {
    request.mockResolvedValue([{ id: 2, title: 'AI 小测', status: 'closed' }])
    await expect(getAnswerAnalysisSessions('ai')).resolves.toEqual({
      sessions: [{ id: 2, title: 'AI 小测', status: 'closed' }],
      gradeClasses: {},
    })
  })

  it('课程白名单校验', async () => {
    await expect(getAnswerAnalysisSessions('other')).rejects.toThrow('不支持的课程')
    expect(request).not.toHaveBeenCalled()
  })

  it('filters 与详情请求路径正确', async () => {
    request.mockResolvedValue({ grades: [] })
    await getAnswerAnalysisFilters('ai', 12)
    expect(request).toHaveBeenCalledWith('/ai/admin/answer-analysis/sessions/12/filters/')

    request.mockResolvedValue({ items: [] })
    await getAnswerAnalysis('info', 3, { grade: '七年级', classNums: ['1', '2'], attempt: 'best' })
    expect(request).toHaveBeenCalledWith('/admin/info/answer-analysis/sessions/3/?grade=%E4%B8%83%E5%B9%B4%E7%BA%A7&class_num=1&class_num=2&attempt=best')
  })
})
