/**
 * 请求体编码兜底。
 *
 * 线上域名前面挂着云 WAF，它按内容特征拦截 JSON 请求体：教学题库里的
 * Markdown 行内代码（例如 `alert=1`、`siot/alert`）会命中「脚本注入」规则，
 * 直接返回 403 的 HTML 拦截页。前端对 HTML 调 res.json() 只会抛
 * `Unexpected token '<'`，看不出真正原因。
 *
 * 这里的做法是：先按原样发；如果被拦（4xx 且响应是 HTML），把同一份 JSON
 * 包成 {"__waf_b64": base64} 再发一次。后端 EncodedJsonBodyMiddleware 会
 * 在视图之前解包还原，视图收到的仍是原始 JSON，题目内容一个字符都不改。
 */

/** UTF-8 安全的 base64：btoa 只吃 latin1，中文直接塞会抛异常。 */
export function encodeBase64Utf8(value) {
  const bytes = new TextEncoder().encode(String(value ?? ''))
  let binary = ''
  const chunkSize = 0x8000
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize))
  }
  return btoa(binary)
}

/** 响应体是不是 HTML（WAF 拦截页、网关错误页都是 HTML）。 */
export function looksLikeHtml(text) {
  const head = String(text ?? '').trimStart().slice(0, 40).toLowerCase()
  return head.startsWith('<!doctype') || head.startsWith('<html')
}

/**
 * 发一个 JSON 请求，必要时自动改用编码传输。
 * 返回 { response, data, text, retried }；data 解析失败时为 null。
 */
export async function fetchJsonResilient(url, { method = 'POST', headers, body, signal } = {}) {
  const send = payload => fetch(url, { method, headers, body: payload, signal })
  const parse = raw => {
    if (!raw) return null
    try { return JSON.parse(raw) } catch { return null }
  }

  let response = await send(body)
  let text = await response.text()

  // 只有带包体、状态码为失败、且响应是 HTML 时才重试，避免误伤真正的业务错误
  const blockedByWaf = Boolean(body) && response.status >= 400 && looksLikeHtml(text)
  if (!blockedByWaf) {
    return { response, data: parse(text), text, retried: false }
  }

  const wrapped = JSON.stringify({ __waf_b64: encodeBase64Utf8(body) })
  response = await send(wrapped)
  text = await response.text()
  return { response, data: parse(text), text, retried: true }
}
