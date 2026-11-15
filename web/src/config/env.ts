import type { ApiConfig } from '@/types'

const DEFAULT_TIMEOUT_MS = 15000
const MAX_TIMEOUT_MS = 15000

function resolveBaseUrl(raw: string | undefined): string {
  const value = (raw ?? '').trim()
  if (value === '') {
    return ''
  }
  let parsed: URL
  try {
    parsed = new URL(value)
  } catch {
    throw new Error(`[env] VITE_API_BASE_URL 非法，必须是合法地址：${value}`)
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error(`[env] VITE_API_BASE_URL 仅支持 http/https：${value}`)
  }
  return value.replace(/\/+$/, '')
}

function resolveTimeout(raw: string | undefined): number {
  if (raw === undefined || raw.trim() === '') {
    return DEFAULT_TIMEOUT_MS
  }
  const value = Number(raw)
  if (!Number.isFinite(value) || value <= 0) {
    throw new Error(`[env] VITE_API_TIMEOUT_MS 必须为正数：${raw}`)
  }
  if (value > MAX_TIMEOUT_MS) {
    throw new Error(`[env] VITE_API_TIMEOUT_MS 超出上限 ${MAX_TIMEOUT_MS}ms：${raw}`)
  }
  return value
}

function resolvePwaEnabled(raw: string | undefined): boolean {
  return raw !== 'false'
}

export const apiConfig: ApiConfig = {
  baseUrl: resolveBaseUrl(import.meta.env.VITE_API_BASE_URL),
  timeoutMs: resolveTimeout(import.meta.env.VITE_API_TIMEOUT_MS),
  pwaEnabled: resolvePwaEnabled(import.meta.env.VITE_PWA_ENABLED)
}