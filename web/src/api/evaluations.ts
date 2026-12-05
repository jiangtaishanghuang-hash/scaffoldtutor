import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

export type EvaluationState = 'draft' | 'confirmed' | 'invalidated'
export type BreakerState = 'CLOSED' | 'HALF_OPEN' | 'OPEN' | 'UNKNOWN'

/** 降级成因：与后端 DegradeReason 枚举一一对应。 */
export type DegradeReason =
  | 'breaker_open'
  | 'evidence_invalid'
  | 'material_insufficient'
  | 'breaker_unreadable'

interface EvaluationEvidenceDto {
  code: string
  kind: string
  ref_id: string
  label: string
  occurred_at: string
  content: string | null
  node_ref: string | null
  char_count: number | null
  event_type: string | null
  event_seq: number | null
  pin_missing: boolean
}

interface EvaluationDto {
  evaluation_id: string
  turn_id: string
  state: EvaluationState
  source: 'ai' | 'teacher'
  score: number | null
  comment: string | null
  feedback: string | null
  evidence_refs: string[]
  evidence_items: EvaluationEvidenceDto[]
  pin_missing: boolean
  invalidated_reason: string | null
  degraded: boolean
  degrade_reason: string | null
  evidence_hit_rate: number | null
  ai_score: number | null
  created_at: string
  updated_at: string
  confirmed_at: string | null
}

interface EvaluationListDto {
  items: EvaluationDto[]
  total: number
}

interface BreakerDto {
  scope_id: string
  state: BreakerState
  failure_count: number
  success_count: number
  opened_at: string | null
  updated_at: string
}

interface DraftDto {
  evaluation: EvaluationDto
  breaker: BreakerDto
  invalid_refs: string[]
}

interface HeatmapNodeDto {
  node_ref: string
  title: string
  student_count: number
  started_count: number
  done_count: number
  hint_count: number
  heat: number
  median_minutes: number | null
}

interface HeatmapDto {
  class_id: string
  total_students: number
  nodes: HeatmapNodeDto[]
}

interface HeatmapStudentDto {
  student_id: string
  display_name: string
  status: string
  hint_count: number
  minutes: number | null
}

interface HeatmapDrilldownDto {
  class_id: string
  node_ref: string
  students: HeatmapStudentDto[]
}

export interface EvaluationSummary {
  evaluationId: string
  turnId: string
  state: EvaluationState
  source: 'ai' | 'teacher'
  score: number | null
  comment: string | null
  feedback: string | null
  evidenceRefs: string[]
  evidenceItems: EvaluationEvidence[]
  pinMissing: boolean
  invalidatedReason: string | null
  /** 熔断/证据失败时产出的降级草稿：评分留空，需人工终审。 */
  degraded: boolean
  degradeReason: DegradeReason | null
  evidenceHitRate: number | null
  /** AI 起草时的分数快照；与终审分对比即"批改差异率"的原始数据。 */
  aiScore: number | null
  createdAt: string
  updatedAt: string
  confirmedAt: string | null
}

export interface EvaluationEvidence {
  code: string
  kind: string
  refId: string
  label: string
  occurredAt: string
  content: string | null
  nodeRef: string | null
  charCount: number | null
  eventType: string | null
  eventSeq: number | null
  pinMissing: boolean
}

export interface BreakerSnapshot {
  scopeId: string
  state: BreakerState
  failureCount: number
  successCount: number
  openedAt: string | null
  updatedAt: string
}

export interface DraftOutcome {
  evaluation: EvaluationSummary
  breaker: BreakerSnapshot
  /** 熔断命中的伪造编号；非空时该草稿整份作废。 */
  invalidRefs: string[]
}

export interface HeatmapNodeSummary {
  nodeRef: string
  title: string
  studentCount: number
  startedCount: number
  doneCount: number
  hintCount: number
  heat: number
  medianMinutes: number | null
}

export interface HeatmapSnapshot {
  classId: string
  totalStudents: number
  nodes: HeatmapNodeSummary[]
}

export interface HeatmapStudentSummary {
  studentId: string
  displayName: string
  status: string
  hintCount: number
  minutes: number | null
}

function failure(status: number, code: string): HttpResult<never> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

function toEvaluation(dto: EvaluationDto): EvaluationSummary {
  return {
    evaluationId: dto.evaluation_id,
    turnId: dto.turn_id,
    state: dto.state,
    source: dto.source,
    score: dto.score,
    comment: dto.comment,
    feedback: dto.feedback,
    evidenceRefs: Array.isArray(dto.evidence_refs) ? dto.evidence_refs : [],
    evidenceItems: (dto.evidence_items ?? []).map((item) => ({
      code: item.code,
      kind: item.kind,
      refId: item.ref_id,
      label: item.label,
      occurredAt: item.occurred_at,
      content: item.content,
      nodeRef: item.node_ref,
      charCount: item.char_count,
      eventType: item.event_type,
      eventSeq: item.event_seq,
      pinMissing: item.pin_missing === true
    })),
    pinMissing: dto.pin_missing === true,
    invalidatedReason: dto.invalidated_reason,
    degraded: dto.degraded === true,
    degradeReason: dto.degrade_reason as DegradeReason | null,
    evidenceHitRate: dto.evidence_hit_rate,
    aiScore: dto.ai_score,
    createdAt: dto.created_at,
    updatedAt: dto.updated_at,
    confirmedAt: dto.confirmed_at
  }
}

function toBreaker(dto: BreakerDto): BreakerSnapshot {
  return {
    scopeId: dto.scope_id,
    state: dto.state,
    failureCount: dto.failure_count,
    successCount: dto.success_count,
    openedAt: dto.opened_at,
    updatedAt: dto.updated_at
  }
}

function toNode(dto: HeatmapNodeDto): HeatmapNodeSummary {
  return {
    nodeRef: dto.node_ref,
    title: dto.title,
    studentCount: dto.student_count,
    startedCount: dto.started_count,
    doneCount: dto.done_count,
    hintCount: dto.hint_count,
    heat: dto.heat,
    medianMinutes: dto.median_minutes
  }
}

export async function fetchEvaluations(options: {
  classId?: string
  includeInvalidated?: boolean
  limit?: number
} = {}): Promise<HttpResult<EvaluationSummary[]>> {
  const query: Record<string, string> = {}
  if (options.classId) {
    query.class_id = options.classId
  }
  if (options.includeInvalidated) {
    query.include_invalidated = 'true'
  }
  if (options.limit !== undefined) {
    query.limit = String(options.limit)
  }
  const result = await request<EvaluationListDto>({
    method: 'GET',
    path: '/api/evaluations',
    query: Object.keys(query).length > 0 ? query : undefined
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const rows = result.data?.items
  if (!Array.isArray(rows)) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: rows.map(toEvaluation) }
}

export async function fetchEvaluation(
  evaluationId: string
): Promise<HttpResult<EvaluationSummary>> {
  const result = await request<EvaluationDto>({
    method: 'GET',
    path: `/api/evaluations/${encodeURIComponent(evaluationId)}`
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toEvaluation(result.data) }
}

/** 学生端：只返回已确认的评价；未确认或不存在一律 null（不区分，防枚举）。 */
export async function fetchStudentEvaluation(
  turnId: string
): Promise<HttpResult<EvaluationSummary | null>> {
  const result = await request<EvaluationDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/evaluation`
  })
  if (!result.ok) {
    if (result.status === 404) {
      return { ok: true, status: result.status, data: null }
    }
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toEvaluation(result.data) }
}

export async function generateEvaluationDraft(
  turnId: string,
  input: { classId: string; evidenceRefs?: string[] }
): Promise<HttpResult<DraftOutcome>> {
  const body: Record<string, unknown> = { class_id: input.classId }
  if (input.evidenceRefs) {
    body.evidence_refs = input.evidenceRefs
  }
  const result = await request<DraftDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/evaluations/draft`,
    body
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      evaluation: toEvaluation(data.evaluation),
      breaker: toBreaker(data.breaker),
      invalidRefs: Array.isArray(data.invalid_refs) ? data.invalid_refs : []
    }
  }
}

export async function confirmEvaluation(
  evaluationId: string,
  input: { score: number; comment?: string; feedback?: string }
): Promise<HttpResult<EvaluationSummary>> {
  const body: Record<string, unknown> = { score: input.score }
  if (input.comment !== undefined) {
    body.comment = input.comment
  }
  if (input.feedback !== undefined) {
    body.feedback = input.feedback
  }
  const result = await request<EvaluationDto>({
    method: 'POST',
    path: `/api/evaluations/${encodeURIComponent(evaluationId)}/confirm`,
    body
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toEvaluation(result.data) }
}

export async function fetchHeatmap(
  classId: string
): Promise<HttpResult<HeatmapSnapshot>> {
  const result = await request<HeatmapDto>({
    method: 'GET',
    path: `/api/classes/${encodeURIComponent(classId)}/heatmap`
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || !Array.isArray(data.nodes)) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      classId: data.class_id,
      totalStudents: data.total_students,
      nodes: data.nodes.map(toNode)
    }
  }
}

export async function fetchHeatmapDrilldown(
  classId: string,
  nodeRef: string
): Promise<HttpResult<HeatmapStudentSummary[]>> {
  const result = await request<HeatmapDrilldownDto>({
    method: 'GET',
    path: `/api/classes/${encodeURIComponent(classId)}/heatmap/${encodeURIComponent(nodeRef)}`
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const rows = result.data?.students
  if (!Array.isArray(rows)) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: rows.map((row) => ({
      studentId: row.student_id,
      displayName: row.display_name,
      status: row.status,
      hintCount: row.hint_count,
      minutes: row.minutes
    }))
  }
}

interface ClassSummaryDto {
  class_id: string
  total: number
  draft: number
  confirmed: number
  invalidated: number
  degraded: number
  mean_abs_diff: number | null
  hit_rate: number | null
}

export interface ClassEvaluationSummary {
  classId: string
  total: number
  draft: number
  confirmed: number
  invalidated: number
  degraded: number
  /** 平均绝对批改差异（分）；无样本时为 null。 */
  meanAbsDiff: number | null
  /** 命中率（|差|≤10 视为命中）；无样本时为 null。 */
  hitRate: number | null
}

/** 教师驳回草稿：计入比例熔断样本，教师理由留在 comment 里。 */
export async function rejectEvaluation(
  evaluationId: string,
  reason: string
): Promise<HttpResult<DraftOutcome>> {
  const result = await request<DraftDto>({
    method: 'POST',
    path: `/api/evaluations/${encodeURIComponent(evaluationId)}/reject`,
    body: { reason }
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      evaluation: toEvaluation(data.evaluation),
      breaker: toBreaker(data.breaker),
      invalidRefs: Array.isArray(data.invalid_refs) ? data.invalid_refs : []
    }
  }
}

/** 班级维度汇总：三态计数 + 批改差异率，用于"一屏看全班"。 */
export async function fetchEvaluationsSummary(
  classId: string
): Promise<HttpResult<ClassEvaluationSummary>> {
  const result = await request<ClassSummaryDto>({
    method: 'GET',
    path: `/api/classes/${encodeURIComponent(classId)}/evaluations/summary`
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      classId: data.class_id,
      total: data.total,
      draft: data.draft,
      confirmed: data.confirmed,
      invalidated: data.invalidated,
      degraded: data.degraded,
      meanAbsDiff: data.mean_abs_diff,
      hitRate: data.hit_rate
    }
  }
}
