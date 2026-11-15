import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

interface ClassDto {
  class_id: string
  name: string
}

interface ClassListResponse {
  classes: ClassDto[]
}

export interface ClassSummary {
  classId: string
  name: string
}

export interface ClassStudent {
  userId: string
  username: string
  displayName: string
}

interface StudentDto {
  user_id: string
  username: string
  display_name: string
}

interface StudentListResponse {
  students: StudentDto[]
}

export async function fetchClasses(): Promise<
  HttpResult<ClassSummary[]>
> {
  const result = await request<ClassListResponse>({
    method: 'GET',
    path: '/api/classes'
  })

  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }

  const rows = result.data?.classes
  if (!Array.isArray(rows)) {
    return {
      ok: false,
      status: result.status,
      error: { code: 'UNKNOWN', message: codeToMessage('UNKNOWN') }
    }
  }

  const classes: ClassSummary[] = []
  for (const row of rows) {
    if (
      typeof row?.class_id === 'string' &&
      typeof row?.name === 'string'
    ) {
      classes.push({ classId: row.class_id, name: row.name })
    }
  }
  return { ok: true, status: result.status, data: classes }
}

export async function fetchClassStudents(
  classId: string
): Promise<HttpResult<ClassStudent[]>> {
  const result = await request<StudentListResponse>({
    method: 'GET',
    path: `/api/classes/${encodeURIComponent(classId)}/students`
  })

  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }

  const rows = result.data?.students
  if (!Array.isArray(rows)) {
    return {
      ok: false,
      status: result.status,
      error: { code: 'UNKNOWN', message: codeToMessage('UNKNOWN') }
    }
  }

  const students: ClassStudent[] = []
  for (const row of rows) {
    if (
      typeof row?.user_id === 'string' &&
      typeof row?.username === 'string' &&
      typeof row?.display_name === 'string'
    ) {
      students.push({
        userId: row.user_id,
        username: row.username,
        displayName: row.display_name
      })
    }
  }
  return { ok: true, status: result.status, data: students }
}