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
  created_at: string
  decided_at: string | null
  note: string | null
}

interface PathAdjustmentListDto {
  items: PathAdjustmentDto[]
  total: number
}

export type PathActionKind = 'review' | 'assess' | 'continue' | 'normal' | 'skip'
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
  createdAt: string
  decidedAt: string | null
  note: string | null
}

const ACTIONS: PathActionKind[] = ['review', 'assess', 'continue', 'normal', 'skip']
const STATES: PathAdjustmentState[] = ['proposed', 'approved', 'rejected']

export const ACTION_LABELS: Record<PathActionKind, string> = {
  review: '先复习',
  assess: '先取证',
  continue: '继续学',
  normal: '按计划',
  skip: '可跳过'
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
