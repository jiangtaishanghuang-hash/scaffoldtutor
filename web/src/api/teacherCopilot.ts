import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

export type CopilotSource = 'model' | 'rule'

export interface CopilotFocusStudent {
  displayName: string
  reason: string
}

export interface CopilotFocusNode {
  nodeRef: string
  title: string
  reason: string
}

export interface ClassReportAi {
  classId: string
  days: number
  source: CopilotSource
  modelId: string
  summary: string
  findings: string[]
  actions: string[]
  focusStudents: CopilotFocusStudent[]
  focusNodes: CopilotFocusNode[]
  generatedAt: string
}

export interface InterventionHintLevel {
  level: number
  count: number
}

export interface InterventionStatusCount {
  status: string
  count: number
}

export interface InterventionStudent {
  studentId: string
  displayName: string
  status: string
  hints: number
}

export interface InterventionAi {
  classId: string
  nodeRef: string
  title: string
  source: CopilotSource
  modelId: string
  summary: string
  hintLevels: InterventionHintLevel[]
  statusCounts: InterventionStatusCount[]
  studentCount: number
  students: InterventionStudent[]
  actions: string[]
  generatedAt: string
}

export interface LessonDraft {
  classId: string
  topic: string
  source: CopilotSource
  modelId: string
  classSummary: string
  objectives: string[]
  keyPoints: string[]
  questions: string[]
  differentiation: string[]
  exitTicket: string
  evidence: string
  generatedAt: string
}

interface ClassReportAiDto {
  class_id: string
  days: number
  source: CopilotSource
  model_id: string
  summary: string
  findings: string[]
  actions: string[]
  focus_students: { display_name: string; reason: string }[]
  focus_nodes: { node_ref: string; title: string; reason: string }[]
  generated_at: string
}

interface InterventionAiDto {
  class_id: string
  node_ref: string
  title: string
  source: CopilotSource
  model_id: string
  summary: string
  hint_levels: { level: number; count: number }[]
  status_counts: { status: string; count: number }[]
  student_count: number
  students: { student_id: string; display_name: string; status: string; hints: number }[]
  actions: string[]
  generated_at: string
}

interface LessonDraftDto {
  class_id: string
  topic: string
  source: CopilotSource
  model_id: string
  class_summary: string
  objectives: string[]
  key_points: string[]
  questions: string[]
  differentiation: string[]
  exit_ticket: string
  evidence: string
  generated_at: string
}

function fail<T>(status: number, code: string): HttpResult<T> {
  return { ok: false, status, error: { code, message: codeToMessage(code) } }
}

export async function fetchClassReportAi(
  classId: string,
  days: number
): Promise<HttpResult<ClassReportAi>> {
  const result = await request<ClassReportAiDto>({
    path: `/api/classes/${encodeURIComponent(classId)}/report/ai`,
    method: 'GET',
    query: { days: String(days) }
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || typeof data.summary !== 'string') {
    return fail(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      classId: data.class_id,
      days: data.days,
      source: data.source,
      modelId: data.model_id,
      summary: data.summary,
      findings: data.findings ?? [],
      actions: data.actions ?? [],
      focusStudents: (data.focus_students ?? []).map((x) => ({
        displayName: x.display_name,
        reason: x.reason
      })),
      focusNodes: (data.focus_nodes ?? []).map((x) => ({
        nodeRef: x.node_ref,
        title: x.title,
        reason: x.reason
      })),
      generatedAt: data.generated_at
    }
  }
}

export async function fetchInterventionAi(
  classId: string,
  nodeRef: string
): Promise<HttpResult<InterventionAi>> {
  const result = await request<InterventionAiDto>({
    path: `/api/classes/${encodeURIComponent(classId)}/intervention/${encodeURIComponent(nodeRef)}`,
    method: 'GET'
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || typeof data.summary !== 'string') {
    return fail(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      classId: data.class_id,
      nodeRef: data.node_ref,
      title: data.title,
      source: data.source,
      modelId: data.model_id,
      summary: data.summary,
      hintLevels: data.hint_levels ?? [],
      statusCounts: data.status_counts ?? [],
      studentCount: data.student_count,
      students: (data.students ?? []).map((x) => ({
        studentId: x.student_id,
        displayName: x.display_name,
        status: x.status,
        hints: x.hints
      })),
      actions: data.actions ?? [],
      generatedAt: data.generated_at
    }
  }
}

export async function fetchLessonDraft(
  classId: string,
  topic: string
): Promise<HttpResult<LessonDraft>> {
  const result = await request<LessonDraftDto>({
    path: `/api/classes/${encodeURIComponent(classId)}/lesson-draft`,
    method: 'GET',
    query: { topic }
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || typeof data.class_summary !== 'string') {
    return fail(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      classId: data.class_id,
      topic: data.topic,
      source: data.source,
      modelId: data.model_id,
      classSummary: data.class_summary,
      objectives: data.objectives ?? [],
      keyPoints: data.key_points ?? [],
      questions: data.questions ?? [],
      differentiation: data.differentiation ?? [],
      exitTicket: data.exit_ticket,
      evidence: data.evidence,
      generatedAt: data.generated_at
    }
  }
}
