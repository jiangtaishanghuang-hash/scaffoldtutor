import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

/** 后端下发的表单：题目与选项都在后端，前端不硬编码题库（改题不该改前端）。 */
interface AssessmentFormQuestionDto {
  id: string
  node_ref: string
  prompt: string
  options: Record<string, string>
}

interface AssessmentFormNodeDto {
  ref: string
  title: string
  prerequisites: string[]
}

interface AssessmentFormDto {
  course_id: string
  course_title: string
  nodes: AssessmentFormNodeDto[]
  questions: AssessmentFormQuestionDto[]
}

interface AssessmentDto {
  assessment_id: string
  node_ref: string
  level: string
  correct_count: number
  total_count: number
  created_at: string
}

interface AssessmentQuestionDto {
  question_id: string
  answer: string
  expected: string
  verdict: string
}

interface AssessmentJudgementDto {
  node_ref: string
  level: string
  correct: number
  total: number
  questions: AssessmentQuestionDto[]
}

interface AssessmentSubmitDto {
  items: AssessmentDto[]
  judgements: AssessmentJudgementDto[]
}

interface AssessmentListDto {
  items: AssessmentDto[]
  total: number
}

export type AssessmentLevel = 'mastered' | 'needs_review' | 'unknown'

export interface AssessmentFormQuestion {
  id: string
  nodeRef: string
  prompt: string
  options: Record<string, string>
}

export interface AssessmentFormNode {
  ref: string
  title: string
  prerequisites: string[]
}

export interface AssessmentForm {
  courseId: string
  courseTitle: string
  nodes: AssessmentFormNode[]
  questions: AssessmentFormQuestion[]
}

export interface AssessmentQuestionResult {
  questionId: string
  answer: string
  expected: string
  verdict: string
}

export interface AssessmentJudgement {
  nodeRef: string
  level: AssessmentLevel
  correct: number
  total: number
  questions: AssessmentQuestionResult[]
}

export interface Assessment {
  assessmentId: string
  nodeRef: string
  level: AssessmentLevel
  correctCount: number
  totalCount: number
  createdAt: string
}

function failure(status: number, code: string): HttpResult<never> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

function asLevel(value: string): AssessmentLevel {
  if (value === 'mastered' || value === 'needs_review') {
    return value
  }
  return 'unknown'
}

function toAssessment(dto: AssessmentDto): Assessment {
  return {
    assessmentId: dto.assessment_id,
    nodeRef: dto.node_ref,
    level: asLevel(dto.level),
    correctCount: dto.correct_count,
    totalCount: dto.total_count,
    createdAt: dto.created_at
  }
}

export async function fetchAssessmentForm(turnId?: string): Promise<HttpResult<AssessmentForm>> {
  const query = turnId ? `?turn_id=${encodeURIComponent(turnId)}` : ''
  const result = await request<AssessmentFormDto>({
    method: 'GET',
    path: `/api/path/assessment${query}`
  })
  if (!result.ok || !result.data) {
    const code = result.error?.code ?? 'UNKNOWN'
    return failure(result.status, code)
  }
  const data = result.data
  return {
    ok: true,
    status: result.status,
    data: {
      courseId: data.course_id,
      courseTitle: data.course_title,
      nodes: (data.nodes ?? []).map((node) => ({
        ref: node.ref,
        title: node.title,
        prerequisites: node.prerequisites ?? []
      })),
      questions: (data.questions ?? []).map((question) => ({
        id: question.id,
        nodeRef: question.node_ref,
        prompt: question.prompt,
        options: question.options ?? {}
      }))
    }
  }
}

export async function fetchAssessments(
  turnId: string
): Promise<HttpResult<{ items: Assessment[]; total: number }>> {
  const result = await request<AssessmentListDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/assessments`
  })
  if (!result.ok || !result.data) {
    const code = result.error?.code ?? 'UNKNOWN'
    return failure(result.status, code)
  }
  const data = result.data
  return {
    ok: true,
    status: result.status,
    data: {
      items: (data.items ?? []).map(toAssessment),
      total: data.total ?? 0
    }
  }
}

export async function submitAssessment(
  turnId: string,
  answers: Record<string, string>
): Promise<HttpResult<{ items: Assessment[]; judgements: AssessmentJudgement[] }>> {
  const result = await request<AssessmentSubmitDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/assessments`,
    body: { answers }
  })
  if (!result.ok || !result.data) {
    const code = result.error?.code ?? 'UNKNOWN'
    return failure(result.status, code)
  }
  const data = result.data
  return {
    ok: true,
    status: result.status,
    data: {
      items: (data.items ?? []).map(toAssessment),
      judgements: (data.judgements ?? []).map((judgement) => ({
        nodeRef: judgement.node_ref,
        level: asLevel(judgement.level),
        correct: judgement.correct,
        total: judgement.total,
        questions: (judgement.questions ?? []).map((question) => ({
          questionId: question.question_id,
          answer: question.answer,
          expected: question.expected,
          verdict: question.verdict
        }))
      }))
    }
  }
}
