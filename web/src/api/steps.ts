import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

interface StepProgressDto {
  turn_id: string
  order_no: number
  step_status: string
  turn_status: string
  seq: number
  has_next: boolean
  next_order_no: number | null
}

interface TurnStepsDto {
  turn: { status: string; plan_version: number | null }
  steps: {
    step_id: string
    node_ref: string
    node_title: string
    status: string
    order_no: number
    created_at: string
  }[]
}

export interface StepProgress {
  turnId: string
  orderNo: number
  stepStatus: string
  turnStatus: string
  /** 下一次动作的乐观并发基线（服务端 turns.seq）。 */
  seq: number
  hasNext: boolean
  nextOrderNo: number | null
}

export interface TurnStep {
  stepId: string
  nodeRef: string
  nodeTitle: string
  status: string
  orderNo: number
  createdAt: string
}

export interface TurnStepsSnapshot {
  turnStatus: string
  planVersion: number | null
  steps: TurnStep[]
}

function failure(status: number, code: string): HttpResult<never> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

function toProgress(dto: StepProgressDto): StepProgress {
  return {
    turnId: dto.turn_id,
    orderNo: dto.order_no,
    stepStatus: dto.step_status,
    turnStatus: dto.turn_status,
    seq: dto.seq,
    hasNext: dto.has_next,
    nextOrderNo: dto.next_order_no
  }
}

export async function fetchTurnSteps(
  turnId: string
): Promise<HttpResult<TurnStepsSnapshot>> {
  const result = await request<TurnStepsDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}`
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
      turnStatus: data.turn.status,
      planVersion: data.turn.plan_version,
      steps: (data.steps ?? []).map((step) => ({
        stepId: step.step_id,
        nodeRef: step.node_ref,
        nodeTitle: step.node_title ?? '',
        status: step.status,
        orderNo: step.order_no,
        createdAt: step.created_at
      }))
    }
  }
}

export async function startTurnStep(
  turnId: string,
  orderNo: number
): Promise<HttpResult<StepProgress>> {
  const result = await request<StepProgressDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/steps/${orderNo}/start`
  })
  if (!result.ok || !result.data) {
    const code = result.error?.code ?? 'UNKNOWN'
    return failure(result.status, code)
  }
  return { ok: true, status: result.status, data: toProgress(result.data) }
}

export async function completeTurnStep(
  turnId: string,
  orderNo: number
): Promise<HttpResult<StepProgress>> {
  const result = await request<StepProgressDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/steps/${orderNo}/complete`
  })
  if (!result.ok || !result.data) {
    const code = result.error?.code ?? 'UNKNOWN'
    return failure(result.status, code)
  }
  return { ok: true, status: result.status, data: toProgress(result.data) }
}
