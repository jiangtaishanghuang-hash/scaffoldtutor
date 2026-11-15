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

export interface CurrentPlan {
  turnId: string
  planVersion: number | null
  contentState: string
  available: boolean
  planId: string | null
  nodeCount: number
  dependencyCount: number
  source: string | null
  appliedAt: string | null
}

export type PlanMode = 'suggest' | 'direct'

function failure<T>(status: number, code: string): HttpResult<T> {
  return {
    ok: false,
    status,
    error: { code, message: '' }
  }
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
  return {
    ok: true,
    status: result.status,
    data: {
      turnId: data.turn_id,
      planVersion: data.plan_version,
      contentState: data.content_state,
      available: data.available,
      planId: data.plan.plan_id,
      nodeCount: Array.isArray(data.plan.nodes) ? data.plan.nodes.length : 0,
      dependencyCount: Array.isArray(data.plan.dependencies)
        ? data.plan.dependencies.length
        : 0,
      source: data.source ?? null,
      appliedAt: data.applied_at ?? null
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
