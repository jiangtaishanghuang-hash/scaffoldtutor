import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

export type ExplanationStyle = 'examples_first' | 'step_by_step' | 'concise'

export interface StudentPreferences {
  explanationStyle: ExplanationStyle
  sessionMinutes: 15 | 30 | 45
  learningGoal: string
  updatedAt: string | null
}

interface PreferencesDto {
  explanation_style: ExplanationStyle
  session_minutes: 15 | 30 | 45
  learning_goal: string
  updated_at: string | null
}

export interface StudentPreferencesInput {
  explanationStyle: ExplanationStyle
  sessionMinutes: 15 | 30 | 45
  learningGoal: string
}

function mapPreferences(dto: PreferencesDto): StudentPreferences {
  return {
    explanationStyle: dto.explanation_style,
    sessionMinutes: dto.session_minutes,
    learningGoal: dto.learning_goal,
    updatedAt: dto.updated_at
  }
}

function failure(status: number, code: string): HttpResult<never> {
  return { ok: false, status, error: { code, message: codeToMessage(code) } }
}

export async function fetchMyPreferences(): Promise<HttpResult<StudentPreferences>> {
  const result = await request<PreferencesDto>({
    path: '/api/preferences',
    method: 'GET'
  })
  if (!result.ok) return { ok: false, status: result.status, error: result.error }
  if (!result.data) return failure(result.status, 'UNKNOWN')
  return { ok: true, status: result.status, data: mapPreferences(result.data) }
}

export async function saveMyPreferences(
  input: StudentPreferencesInput
): Promise<HttpResult<StudentPreferences>> {
  const result = await request<PreferencesDto>({
    path: '/api/preferences',
    method: 'PUT',
    body: {
      explanation_style: input.explanationStyle,
      session_minutes: input.sessionMinutes,
      learning_goal: input.learningGoal
    }
  })
  if (!result.ok) return { ok: false, status: result.status, error: result.error }
  if (!result.data) return failure(result.status, 'UNKNOWN')
  return { ok: true, status: result.status, data: mapPreferences(result.data) }
}

export async function resetMyPreferences(): Promise<HttpResult<StudentPreferences>> {
  const result = await request<PreferencesDto>({
    path: '/api/preferences',
    method: 'DELETE'
  })
  if (!result.ok) return { ok: false, status: result.status, error: result.error }
  if (!result.data) return failure(result.status, 'UNKNOWN')
  return { ok: true, status: result.status, data: mapPreferences(result.data) }
}
