import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

/** 建议动作由后端纯函数算出，前端只展示与提交审批，不做二次推断。 */
interface PathActionDto {
  node_ref: string
  title: string | null
  action: string
  level: string
  reason: string
}

interface PathAdjustmentDto {
  adjustment_id: string
  turn_id: string
  version: number
  state: string
  actions: PathActionDto[]
  preference_snapshot: Record<string, string | number>
  created_at: string
  decided_at: string | null
  note: string | null
}

interface PathAdjustmentListDto {
  items: PathAdjustmentDto[]
  total: number
}

export type PathActionKind =
  | 'review'
  | 'assess'
  | 'continue'
  | 'normal'
  | 'skip'
  | 'checkpoint'
export type PathAdjustmentState = 'proposed' | 'approved' | 'rejected'

export interface PathActionEntry {
  nodeRef: string
  title: string | null
  action: PathActionKind
  level: string
  reason: string
}

export interface PathAdjustment {
  adjustmentId: string
  turnId: string
  version: number
  state: PathAdjustmentState
  actions: PathActionEntry[]
  preferenceSnapshot: Record<string, string | number>
  createdAt: string
  decidedAt: string | null
  note: string | null
}

const ACTIONS: PathActionKind[] = [
  'review',
  'assess',
  'continue',
  'normal',
  'skip',
  'checkpoint'
]
const STATES: PathAdjustmentState[] = ['proposed', 'approved', 'rejected']

export const ACTION_LABELS: Record<PathActionKind, string> = {
  review: '先复习',
  assess: '先取证',
  continue: '继续学',
  normal: '按计划',
  skip: '可跳过',
  checkpoint: '掌握检查点'
}

export function actionLabel(action: string): string {
  return (ACTIONS as string[]).includes(action)
    ? ACTION_LABELS[action as PathActionKind]
    : action
}

function asAction(value: string): PathActionKind {
  return (ACTIONS as string[]).includes(value) ? (value as PathActionKind) : 'normal'
}

function asState(value: string): PathAdjustmentState {
  return (STATES as string[]).includes(value) ? (value as PathAdjustmentState) : 'proposed'
}

function failure<T>(status: number, code: string): HttpResult<T> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

export function toPathAdjustment(dto: PathAdjustmentDto): PathAdjustment {
  return {
    adjustmentId: dto.adjustment_id,
    turnId: dto.turn_id,
    version: dto.version,
    state: asState(dto.state),
    actions: dto.actions.map((item) => ({
      nodeRef: item.node_ref,
      title: item.title,
      action: asAction(item.action),
      level: item.level,
      reason: item.reason
    })),
    preferenceSnapshot: dto.preference_snapshot ?? {},
    createdAt: dto.created_at,
    decidedAt: dto.decided_at,
    note: dto.note
  }
}

export interface PathAdjustmentPage {
  items: PathAdjustment[]
  total: number
}

export async function fetchPathAdjustments(
  turnId: string
): Promise<HttpResult<PathAdjustmentPage>> {
  const result = await request<PathAdjustmentListDto>({
    path: `/api/turns/${turnId}/path/adjustments`,
    method: 'GET'
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      items: result.data.items.map(toPathAdjustment),
      total: result.data.total
    }
  }
}

export async function proposePathAdjustment(
  turnId: string
): Promise<HttpResult<PathAdjustment>> {
  const result = await request<PathAdjustmentDto>({
    path: `/api/turns/${turnId}/path/adjustments`,
    method: 'POST'
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toPathAdjustment(result.data) }
}

export async function decidePathAdjustment(
  adjustmentId: string,
  decision: 'approve' | 'reject',
  note?: string
): Promise<HttpResult<PathAdjustment>> {
  const result = await request<PathAdjustmentDto>({
    path: `/api/path/adjustments/${adjustmentId}/${decision}`,
    method: 'POST',
    body: { note: note ?? null }
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toPathAdjustment(result.data) }
}

export type PathChangeKind = 'added' | 'removed' | 'changed'

export interface PathChange {
  nodeRef: string
  title: string | null
  fromAction: PathActionKind | null
  toAction: PathActionKind | null
  change: PathChangeKind
  fromReason: string | null
  toReason: string | null
}

export interface PathLevelChange {
  nodeRef: string
  fromLevel: string | null
  toLevel: string | null
}

export interface PathDiff {
  turnId: string
  fromVersion: number
  toVersion: number
  changes: PathChange[]
  levelChanges: PathLevelChange[]
  changedCount: number
}

interface PathChangeDto {
  node_ref: string
  title: string | null
  from_action: string | null
  to_action: string | null
  change: string
  from_reason: string | null
  to_reason: string | null
}

interface PathLevelChangeDto {
  node_ref: string
  from_level: string | null
  to_level: string | null
}

interface PathDiffDto {
  turn_id: string
  from_version: number
  to_version: number
  changes: PathChangeDto[]
  level_changes: PathLevelChangeDto[]
  changed_count: number
}

const CHANGES: PathChangeKind[] = ['added', 'removed', 'changed']

function asChangeKind(value: string): PathChangeKind {
  return (CHANGES as string[]).includes(value) ? (value as PathChangeKind) : 'changed'
}

export function toPathDiff(dto: PathDiffDto): PathDiff {
  return {
    turnId: dto.turn_id,
    fromVersion: dto.from_version,
    toVersion: dto.to_version,
    changes: dto.changes.map((item) => ({
      nodeRef: item.node_ref,
      title: item.title,
      fromAction: item.from_action === null ? null : asAction(item.from_action),
      toAction: item.to_action === null ? null : asAction(item.to_action),
      change: asChangeKind(item.change),
      fromReason: item.from_reason,
      toReason: item.to_reason
    })),
    levelChanges: (dto.level_changes ?? []).map((item) => ({
      nodeRef: item.node_ref,
      fromLevel: item.from_level,
      toLevel: item.to_level
    })),
    changedCount: dto.changed_count
  }
}

export async function fetchPathDiff(
  turnId: string,
  versions?: { fromVersion?: number; toVersion?: number }
): Promise<HttpResult<PathDiff>> {
  const query: string[] = []
  if (versions?.fromVersion !== undefined) {
    query.push(`from_version=${versions.fromVersion}`)
  }
  if (versions?.toVersion !== undefined) {
    query.push(`to_version=${versions.toVersion}`)
  }
  const suffix = query.length > 0 ? `?${query.join('&')}` : ''
  const result = await request<PathDiffDto>({
    path: `/api/turns/${turnId}/path/adjustments/diff${suffix}`,
    method: 'GET'
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toPathDiff(result.data) }
}
