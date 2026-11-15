import { apiConfig } from '@/config/env'
import { normalizeError } from '@/api/errors'
import type { HttpResult, RequestOptions } from '@/types'

function buildUrl(opts: RequestOptions): string {
  const path = opts.path.startsWith('/') ? opts.path : `/${opts.path}`
  const query = opts.query
    ? Object.entries(opts.query)
        .map(
          ([key, value]) =>
            `${encodeURIComponent(key)}=${encodeURIComponent(value)}`
        )
        .join('&')
    : ''
  return `${apiConfig.baseUrl}${path}${query ? `?${query}` : ''}`
}

async function readJson(response: Response): Promise<unknown> {
  try {
    const text = await response.text()
    if (text === '') {
      return undefined
    }
    return JSON.parse(text) as unknown
  } catch {
    return undefined
  }
}

/**
 * 请求底座：拼接基地址、施加统一超时、解析 JSON 并归一化错误。
 * 永不抛出原始技术错误，所有失败路径返回携带 NormalizedError 的 HttpResult。
 */
export async function request<T>(
  opts: RequestOptions
): Promise<HttpResult<T>> {
  const controller = new AbortController()
  let timedOut = false
  let cancelled = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, apiConfig.timeoutMs)

  const externalSignal = opts.signal
  const onExternalAbort = (): void => {
    cancelled = true
    controller.abort()
  }
  externalSignal?.addEventListener('abort', onExternalAbort)

  try {
    const hasBody = opts.body !== undefined
    const response = await fetch(buildUrl(opts), {
      method: opts.method,
      credentials: 'include',
      headers: {
        Accept: 'application/json',
        ...(hasBody ? { 'Content-Type': 'application/json' } : {}),
        ...opts.headers
      },
      body: hasBody ? JSON.stringify(opts.body) : undefined,
      signal: controller.signal
    })

    const body = await readJson(response)

    if (!response.ok) {
      return {
        ok: false,
        status: response.status,
        error: normalizeError(body ?? `HTTP_${response.status}`)
      }
    }

    return { ok: true, status: response.status, data: body as T }
  } catch (error) {
    // 主动取消与超时都会抛 AbortError，必须用触发来源区分，否则用户点"取消"
    // 会看到"请求超时"这种误导提示。
    if (cancelled) {
      return { ok: false, status: 0, error: normalizeError('CANCELLED') }
    }
    if (timedOut) {
      return { ok: false, status: 0, error: normalizeError('TIMEOUT') }
    }
    return { ok: false, status: 0, error: normalizeError(error) }
  } finally {
    clearTimeout(timer)
    externalSignal?.removeEventListener('abort', onExternalAbort)
  }
}