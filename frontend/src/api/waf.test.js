import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { encodeBase64Utf8, looksLikeHtml, fetchJsonResilient } from './waf.js'

const decodeBase64Utf8 = value => {
  const binary = atob(value)
  const bytes = Uint8Array.from(binary, ch => ch.charCodeAt(0))
  return new TextDecoder().decode(bytes)
}

describe('api/waf', () => {
  const originalFetch = globalThis.fetch

  beforeEach(() => { vi.restoreAllMocks() })
  afterEach(() => { globalThis.fetch = originalFetch })

  it('encodeBase64Utf8 能编码中文且可还原', () => {
    const text = JSON.stringify({ text: '温度大于40℃时`alert=1`' })
    expect(decodeBase64Utf8(encodeBase64Utf8(text))).toBe(text)
  })

  it('looksLikeHtml 识别 WAF 拦截页与普通 JSON', () => {
    expect(looksLikeHtml('<!DOCTYPE html><html>...')).toBe(true)
    expect(looksLikeHtml('  <html lang="en">')).toBe(true)
    expect(looksLikeHtml('{"detail":"ok"}')).toBe(false)
    expect(looksLikeHtml('')).toBe(false)
  })

  it('正常 JSON 响应不会重发', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      status: 201,
      headers: { get: () => 'application/json' },
      text: async () => '{"imported":2}',
    })
    globalThis.fetch = fetchMock

    const result = await fetchJsonResilient('/api/x/', { body: '{"a":1}' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(result.retried).toBe(false)
    expect(result.data).toEqual({ imported: 2 })
  })

  it('业务 400（JSON）不会重发，错误照常抛给页面', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      status: 400,
      headers: { get: () => 'application/json' },
      text: async () => '{"questions":["题目列表不能为空"]}',
    })
    globalThis.fetch = fetchMock

    const result = await fetchJsonResilient('/api/x/', { body: '{"a":1}' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(result.retried).toBe(false)
    expect(result.data.questions).toEqual(['题目列表不能为空'])
  })

  it('被 WAF 拦成 403 HTML 时改用 __waf_b64 重发一次', async () => {
    const originalBody = JSON.stringify({ questions: [{ text: '`alert=1`，`alert`' }] })
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({
        status: 403,
        headers: { get: () => 'text/html' },
        text: async () => '<!DOCTYPE html><html><title>WAF拦截页面</title></html>',
      })
      .mockResolvedValueOnce({
        status: 201,
        headers: { get: () => 'application/json' },
        text: async () => '{"imported":1}',
      })
    globalThis.fetch = fetchMock

    const result = await fetchJsonResilient('/api/admin/info/questions/import/', { body: originalBody })

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(result.retried).toBe(true)
    expect(result.response.status).toBe(201)
    expect(result.data).toEqual({ imported: 1 })

    const secondBody = JSON.parse(fetchMock.mock.calls[1][1].body)
    expect(Object.keys(secondBody)).toEqual(['__waf_b64'])
    expect(decodeBase64Utf8(secondBody.__waf_b64)).toBe(originalBody)
  })
})
