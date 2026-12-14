import { request } from '@/api/http'
import type { HttpResult } from '@/types'

interface TeacherTurnDto {
  turn_id: string
  student_id: string
  student_name: string
  topic: string
  status: string
  plan_version: number | null
  updated_at: string
}

interface TeacherTurnListResponse {
  turns: TeacherTurnDto[]
}

interface PlanVersionDto {
  version: number
  status: string
  source: string
  content_state: string
  reason: string | null
  created_by: string | null
  created_at: string | null
  applied_at: string | null
  superseded_by: number | null
  rebased_from: number | null
  node_count: number
  dependency_count: number
}

interface PlanVersionListDto {
  turn_id: string
  current_plan_version: number | null
  turn_status: string
  versions: PlanVersionDto[]
}

interface CurrentPlanDto {
  turn_id: string
  plan_version: number | null
  content_state: string
  available: boolean
  plan: {
    plan_id: string | null
    nodes: Record<string, unknown>[]
    dependencies: Record<string, unknown>[]
  }
  source?: string | null
  applied_at?: string | null
}

interface DiffNodeItemDto {
  node_id: string
  node_ref?: string | null
  title?: string | null
}

interface DiffNodeModifiedDto {
  node_id: string
  changes: Record<string, { from?: unknown; to?: unknown }>
}

interface DiffDependencyDto {
  from_node: string
  to_node: string
}

interface PlanDiffResponseDto {
  turn_id: string
  from_version: number
  to_version: number
  available: boolean
  from_content_state: string
  to_content_state: string
  nodes: {
    added?: DiffNodeItemDto[]
    removed?: DiffNodeItemDto[]
    modified?: DiffNodeModifiedDto[]
  }
  dependencies: {
    added?: DiffDependencyDto[]
    removed?: DiffDependencyDto[]
  }
  summary?: Record<string, number>
}

export interface TeacherTurn {
  turnId: string
  studentId: string
  studentName: string
  topic: string
  status: string
  planVersion: number | null
  updatedAt: string
}

export interface PlanVersion {
  version: number
  status: string
  source: string
  contentState: string
  reason: string | null
  createdBy: string | null
  createdAt: string | null
  appliedAt: string | null
  supersededBy: number | null
  rebasedFrom: number | null
  nodeCount: number
  dependencyCount: number
}

export interface PlanVersionList {
  turnId: string
  currentPlanVersion: number | null
  turnStatus: string
  versions: PlanVersion[]
}

export interface PlanNodeView {
  nodeId: string
  nodeRef: string
  title: string | null
}

export interface PlanDependencyView {
  fromNode: string
  toNode: string
}

export interface CurrentPlan {
  turnId: string
  planVersion: number | null
  contentState: string
  available: boolean
  planId: string | null
  nodeCount: number
  dependencyCount: number
  nodes: PlanNodeView[]
  dependencies: PlanDependencyView[]
  source: string | null
  appliedAt: string | null
}

export interface PlanDiffNodeItem {
  nodeId: string
  nodeRef: string | null
  title: string | null
}

export interface PlanDiffChange {
  from: string | null
  to: string | null
}

export interface PlanDiffModifiedNode {
  nodeId: string
  changes: Record<string, PlanDiffChange>
}

export interface PlanDiffDependency {
  fromNode: string
  toNode: string
}

export interface PlanDiffSummary {
  nodeAdded: number
  nodeRemoved: number
  nodeModified: number
  dependencyAdded: number
  dependencyRemoved: number
}

export interface PlanDiff {
  turnId: string
  fromVersion: number
  toVersion: number
  available: boolean
  fromContentState: string
  toContentState: string
  nodes: {
    added: PlanDiffNodeItem[]
    removed: PlanDiffNodeItem[]
    modified: PlanDiffModifiedNode[]
  }
  dependencies: {
    added: PlanDiffDependency[]
    removed: PlanDiffDependency[]
  }
  summary: PlanDiffSummary
}

export type PlanMode = 'suggest' | 'direct'

function failure<T>(status: number, code: string): HttpResult<T> {
  return {
    ok: false,
    status,
    error: { code, message: '' }
  }
}

function textOrNull(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

function parsePlanNodes(raw: Record<string, unknown>[]): PlanNodeView[] {
  const nodes: PlanNodeView[] = []
  for (const item of raw) {
    const nodeId = textOrNull(item.node_id)
    if (nodeId === null) {
      continue
    }
    nodes.push({
      nodeId,
      nodeRef: textOrNull(item.node_ref) ?? '',
      title: textOrNull(item.title)
    })
  }
  return nodes
}

function parsePlanDependencies(
  raw: Record<string, unknown>[]
): PlanDependencyView[] {
  const dependencies: PlanDependencyView[] = []
  for (const item of raw) {
    const fromNode = textOrNull(item.from_node)
    const toNode = textOrNull(item.to_node)
    if (fromNode === null || toNode === null) {
      continue
    }
    dependencies.push({ fromNode, toNode })
  }
  return dependencies
}

function toDiffNodeItem(dto: DiffNodeItemDto): PlanDiffNodeItem {
  return {
    nodeId: dto.node_id,
    nodeRef: textOrNull(dto.node_ref),
    title: textOrNull(dto.title)
  }
}

function mapDiffChanges(
  raw: Record<string, { from?: unknown; to?: unknown }>
): Record<string, PlanDiffChange> {
  const changes: Record<string, PlanDiffChange> = {}
  for (const [field, value] of Object.entries(raw)) {
    changes[field] = {
      from: textOrNull(value?.from),
      to: textOrNull(value?.to)
    }
  }
  return changes
}

function toDiffDependency(dto: DiffDependencyDto): PlanDiffDependency {
  return { fromNode: dto.from_node, toNode: dto.to_node }
}

function numberOrZero(raw: Record<string, number> | undefined, key: string): number {
  const value = raw?.[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : 0
}

export async function fetchTeacherTurns(
  studentId?: string
): Promise<HttpResult<TeacherTurn[]>> {
  const result = await request<TeacherTurnListResponse>({
    method: 'GET',
    path: '/api/turns',
    query: studentId ? { student_id: studentId } : undefined
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const rows = result.data?.turns
  if (!Array.isArray(rows)) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: rows.map((row) => ({
      turnId: row.turn_id,
      studentId: row.student_id,
      studentName: row.student_name,
      topic: row.topic,
      status: row.status,
      planVersion: row.plan_version,
      updatedAt: row.updated_at
    }))
  }
}

export async function fetchPlanVersions(
  turnId: string
): Promise<HttpResult<PlanVersionList>> {
  const result = await request<PlanVersionListDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/plan-versions`
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || !Array.isArray(data.versions)) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      turnId: data.turn_id,
      currentPlanVersion: data.current_plan_version,
      turnStatus: data.turn_status,
      versions: data.versions.map((item) => ({
        version: item.version,
        status: item.status,
        source: item.source,
        contentState: item.content_state,
        reason: item.reason,
        createdBy: item.created_by,
        createdAt: item.created_at,
        appliedAt: item.applied_at,
        supersededBy: item.superseded_by,
        rebasedFrom: item.rebased_from,
        nodeCount: item.node_count,
        dependencyCount: item.dependency_count
      }))
    }
  }
}

export async function fetchCurrentPlan(
  turnId: string
): Promise<HttpResult<CurrentPlan>> {
  const result = await request<CurrentPlanDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/plan`
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || !data.plan) {
    return failure(result.status, 'UNKNOWN')
  }
  const rawNodes = Array.isArray(data.plan.nodes) ? data.plan.nodes : []
  const rawDependencies = Array.isArray(data.plan.dependencies)
    ? data.plan.dependencies
    : []
  const nodes = parsePlanNodes(rawNodes)
  const dependencies = parsePlanDependencies(rawDependencies)
  return {
    ok: true,
    status: result.status,
    data: {
      turnId: data.turn_id,
      planVersion: data.plan_version,
      contentState: data.content_state,
      available: data.available,
      planId: data.plan.plan_id,
      nodeCount: nodes.length,
      dependencyCount: dependencies.length,
      nodes,
      dependencies,
      source: data.source ?? null,
      appliedAt: data.applied_at ?? null
    }
  }
}

export async function fetchPlanDiff(
  turnId: string,
  fromVersion: number,
  toVersion: number
): Promise<HttpResult<PlanDiff>> {
  const result = await request<PlanDiffResponseDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/plan-versions/compare`,
    query: {
      from_version: String(fromVersion),
      to_version: String(toVersion)
    }
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || !data.nodes || !data.dependencies) {
    return failure(result.status, 'UNKNOWN')
  }
  const added = Array.isArray(data.nodes.added) ? data.nodes.added : []
  const removed = Array.isArray(data.nodes.removed) ? data.nodes.removed : []
  const modified = Array.isArray(data.nodes.modified) ? data.nodes.modified : []
  const dependencyAdded = Array.isArray(data.dependencies.added)
    ? data.dependencies.added
    : []
  const dependencyRemoved = Array.isArray(data.dependencies.removed)
    ? data.dependencies.removed
    : []
  return {
    ok: true,
    status: result.status,
    data: {
      turnId: data.turn_id,
      fromVersion: data.from_version,
      toVersion: data.to_version,
      available: data.available,
      fromContentState: data.from_content_state,
      toContentState: data.to_content_state,
      nodes: {
        added: added.map(toDiffNodeItem),
        removed: removed.map(toDiffNodeItem),
        modified: modified.map((item) => ({
          nodeId: item.node_id,
          changes: mapDiffChanges(item.changes ?? {})
        }))
      },
      dependencies: {
        added: dependencyAdded.map(toDiffDependency),
        removed: dependencyRemoved.map(toDiffDependency)
      },
      summary: {
        nodeAdded: numberOrZero(data.summary, 'node_added'),
        nodeRemoved: numberOrZero(data.summary, 'node_removed'),
        nodeModified: numberOrZero(data.summary, 'node_modified'),
        dependencyAdded: numberOrZero(data.summary, 'dependency_added'),
        dependencyRemoved: numberOrZero(data.summary, 'dependency_removed')
      }
    }
  }
}

export async function createPlanVersion(
  turnId: string,
  input: { mode: PlanMode; plan: Record<string, unknown>; reason?: string }
): Promise<HttpResult<PlanVersion>> {
  const body: Record<string, unknown> = { mode: input.mode, plan: input.plan }
  if (input.reason) {
    body.reason = input.reason
  }
  const result = await request<PlanVersionDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/plan-versions`,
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
      version: data.version,
      status: data.status,
      source: data.source,
      contentState: data.content_state,
      reason: data.reason,
      createdBy: data.created_by,
      createdAt: data.created_at,
      appliedAt: data.applied_at,
      supersededBy: data.superseded_by,
      rebasedFrom: data.rebased_from,
      nodeCount: data.node_count,
      dependencyCount: data.dependency_count
    }
  }
}

export async function rollbackPlanVersion(
  turnId: string,
  version: number,
  reason: string
): Promise<HttpResult<PlanVersion>> {
  const result = await request<PlanVersionDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/plan-versions/${version}/rollback`,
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
      version: data.version,
      status: data.status,
      source: data.source,
      contentState: data.content_state,
      reason: data.reason,
      createdBy: data.created_by,
      createdAt: data.created_at,
      appliedAt: data.applied_at,
      supersededBy: data.superseded_by,
      rebasedFrom: data.rebased_from,
      nodeCount: data.node_count,
      dependencyCount: data.dependency_count
    }
  }
}

export interface PlanMaterial {
  nodeRef: string
  title: string
}

export interface GeneratedPlan {
  turnId: string
  planVersion: number
  attempts: number
  nodeCount: number
  dependencyCount: number
  planSource: 'model' | 'materials'
}

interface GeneratePlanDto {
  turn_id: string
  plan_version: number
  attempts: number
  validated: boolean
  plan_source?: 'model' | 'materials'
  plan: {
    plan_id: string | null
    nodes: { node_id: string; node_ref: string; title: string }[]
    dependencies: { from_node: string; to_node: string }[]
  }
}

/**
 * 让后端生成一版计划。
 *
 * 传 `materials` 时后端多一条不依赖模型密钥的路径：模型可用就由模型排布，
 * 不可用则按资料顺序生成线性计划，响应 `plan_source === 'materials'`。
 */
export async function generatePlan(
  turnId: string,
  goal: string,
  materials?: PlanMaterial[]
): Promise<HttpResult<GeneratedPlan>> {
  const body: Record<string, unknown> = { goal }
  if (materials !== undefined && materials.length > 0) {
    body.materials = materials.map((item) => ({
      node_ref: item.nodeRef,
      title: item.title
    }))
  }
  const result = await request<GeneratePlanDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/plan/generate`,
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
      turnId: data.turn_id,
      planVersion: data.plan_version,
      attempts: data.attempts,
      nodeCount: data.plan.nodes.length,
      dependencyCount: data.plan.dependencies.length,
      planSource: data.plan_source === 'materials' ? 'materials' : 'model'
    }
  }
}

export interface RejectPlanResult {
  turnId: string
  version: number
  planStatus: string
  nextAction: string
}

interface RejectPlanDto {
  turn_id: string
  version: number
  plan_status: string
  next_action: string
}

export interface ApprovePlanResult {
  turnId: string
  gateId: string
  planVersion: number | null
  status: string
  stepsCreated: number
}

interface ApprovePlanDto {
  turn_id: string
  gate_id: string
  plan_version: number | null
  status: string
  steps_created: number
}

/**
 * 教师放行停在待确认的计划：应用当前待生效版本（若有）并展开执行图。
 * 只允许教师、且回合必须停在 PENDING_GATE，其余状态是 409。
 */
export async function approvePlan(
  turnId: string
): Promise<HttpResult<ApprovePlanResult>> {
  const result = await request<ApprovePlanDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/plan/approve`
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
      turnId: data.turn_id,
      gateId: data.gate_id,
      planVersion: data.plan_version,
      status: data.status,
      stepsCreated: data.steps_created
    }
  }
}

/**
 * 驳回当前待确认的计划：学生驳回落一个新版本（PENDING）；教师驳回则
 * 退回 DRAFT，学生重新生成。后端只允许在 PENDING_GATE 调用，其余状态是 409。
 */
export async function rejectPlan(
  turnId: string,
  reason: string
): Promise<HttpResult<RejectPlanResult>> {
  const result = await request<RejectPlanDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/plan/reject`,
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
      turnId: data.turn_id,
      version: data.version,
      planStatus: data.plan_status,
      nextAction: data.next_action
    }
  }
}
