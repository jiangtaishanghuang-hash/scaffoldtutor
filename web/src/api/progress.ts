import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

/** 摘要来自后端重算，前端只做展示与排序，不自行推断等级。 */
interface ProgressNodeDto {
  node_ref: string
  title: string | null
  level: string
  evidence_count: number
  updated_at: string | null
  sources: string[]
  step_status: string | null
  assessment_level: string | null
  hint_count: number
  failed_count: number
  submission_count: number
}

interface ProgressDto {
  turn_id: string
  nodes: ProgressNodeDto[]
  total: number
}

export type ProgressLevel = 'mastered' | 'needs_review' | 'in_progress' | 'not_started' | 'insufficient'

export interface ProgressNode {
  nodeRef: string
  title: string | null
  level: ProgressLevel
  evidenceCount: number
  updatedAt: string | null
  sources: string[]
  stepStatus: string | null
  assessmentLevel: string | null
  hintCount: number
  failedCount: number
  submissionCount: number
}

export interface ProgressSummary {
  turnId: string
  nodes: ProgressNode[]
  total: number
}

const LEVELS: ProgressLevel[] = ['mastered', 'needs_review', 'in_progress', 'not_started', 'insufficient']

export const LEVEL_LABELS: Record<ProgressLevel, string> = {
  mastered: '已掌握',
  needs_review: '需要复习',
  in_progress: '在学',
  not_started: '未开始',
  insufficient: '证据不足'
}

function failure(status: number, code: string): HttpResult<never> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

function asLevel(value: string): ProgressLevel {
  return (LEVELS as string[]).includes(value) ? (value as ProgressLevel) : 'insufficient'
}

export function toProgressSummary(dto: ProgressDto): ProgressSummary {
  return {
    turnId: dto.turn_id,
    total: dto.total,
    nodes: dto.nodes.map((node) => ({
      nodeRef: node.node_ref,
      title: node.title,
      level: asLevel(node.level),
      evidenceCount: node.evidence_count,
      updatedAt: node.updated_at,
      sources: [...node.sources],
      stepStatus: node.step_status,
      assessmentLevel: node.assessment_level,
      hintCount: node.hint_count,
      failedCount: node.failed_count,
      submissionCount: node.submission_count
    }))
  }
}

export async function fetchProgress(turnId: string): Promise<HttpResult<ProgressSummary>> {
  const result = await request<ProgressDto>({
    path: `/api/turns/${turnId}/progress`,
    method: 'GET'
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toProgressSummary(result.data) }
}
