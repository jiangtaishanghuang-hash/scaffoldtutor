import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

export type UserRole = 'student' | 'teacher'

interface UserDto {
  user_id: string
  username: string
  display_name: string
  role: UserRole
  class_id: string
  class_name: string
}

interface UserEnvelope {
  user: UserDto
}

export interface CurrentUser {
  userId: string
  username: string
  displayName: string
  role: UserRole
  classId: string
  className: string
}

function invalidIdentity(status: number): HttpResult<CurrentUser> {
  return {
    ok: false,
    status,
    error: { code: 'UNKNOWN', message: codeToMessage('UNKNOWN') }
  }
}

function toCurrentUser(dto: UserDto | undefined): CurrentUser | null {
  if (
    !dto ||
    typeof dto.user_id !== 'string' ||
    typeof dto.username !== 'string' ||
    typeof dto.display_name !== 'string' ||
    typeof dto.class_id !== 'string' ||
    typeof dto.class_name !== 'string' ||
    (dto.role !== 'student' && dto.role !== 'teacher')
  ) {
    return null
  }
  return {
    userId: dto.user_id,
    username: dto.username,
    displayName: dto.display_name,
    role: dto.role,
    classId: dto.class_id,
    className: dto.class_name
  }
}

export async function fetchCurrentUser(): Promise<HttpResult<CurrentUser>> {
  const result = await request<UserEnvelope>({
    method: 'GET',
    path: '/api/auth/me'
  })

  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }

  const user = toCurrentUser(result.data?.user)
  if (user === null) {
    return invalidIdentity(result.status)
  }
  return { ok: true, status: result.status, data: user }
}

export async function login(
  username: string,
  password: string
): Promise<HttpResult<CurrentUser>> {
  const result = await request<UserEnvelope>({
    method: 'POST',
    path: '/api/auth/login',
    body: { username, password }
  })

  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }

  const user = toCurrentUser(result.data?.user)
  if (user === null) {
    return invalidIdentity(result.status)
  }
  return { ok: true, status: result.status, data: user }
}

export async function logout(): Promise<HttpResult<void>> {
  const result = await request<{ ok: boolean }>({
    method: 'POST',
    path: '/api/auth/logout'
  })

  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  return { ok: true, status: result.status }
}