export const LOGIN_PATH = '/login'

export interface LoginLocation {
  path: string
  query: { redirect: string }
}

export function buildLoginRedirect(target: string): LoginLocation {
  return { path: LOGIN_PATH, query: { redirect: target } }
}

export function resolveRedirect(raw: unknown): string | null {
  if (typeof raw !== 'string') {
    return null
  }
  const value = raw.trim()
  if (value === '') {
    return null
  }
  if (
    value.includes('://') ||
    value.startsWith('//') ||
    value.includes('\\') ||
    value.includes('..')
  ) {
    return null
  }
  if (value !== '/teacher' && !value.startsWith('/teacher/')) {
    return null
  }
  return value
}