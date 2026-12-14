import { request } from '@/api/http'
import type { HttpResult } from '@/types'

export interface MasteryCriterion {
  id: string
  type: 'choice' | 'fill' | 'explain'
  prompt: string
  options?: Record<string, string> | null
}

export interface MasteryLatest {
  status: 'PASSED' | 'FAILED'
  score: number
  total: number
  passed: string[]
  missing: string[]
  criteria: { id: string; passed: boolean; reason: string; answer: string }[]
}

export interface MasteryState {
  turnId: string
  orderNo: number
  nodeRef: string
  nodeTitle: string
  configured: boolean
  status: string
  canComplete: boolean
  criteria: MasteryCriterion[]
  latest: MasteryLatest | null
}

interface MasteryDto {
  turn_id: string
  order_no: number
  node_ref: string
  node_title: string
  configured: boolean
  status: string
  can_complete: boolean
  criteria: MasteryCriterion[]
  latest: MasteryLatest | null
}

function toState(dto: MasteryDto): MasteryState {
  return {
    turnId: dto.turn_id,
    orderNo: dto.order_no,
    nodeRef: dto.node_ref,
    nodeTitle: dto.node_title,
    configured: dto.configured,
    status: dto.status,
    canComplete: dto.can_complete,
    criteria: dto.criteria ?? [],
    latest: dto.latest
  }
}

export async function fetchMastery(
  turnId: string,
  orderNo: number
): Promise<HttpResult<MasteryState>> {
  const result = await request<MasteryDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/steps/${orderNo}/mastery`
  })
  if (!result.ok || !result.data) {
    return { ok: false, status: result.status, error: result.error }
  }
  return { ok: true, status: result.status, data: toState(result.data) }
}

export async function checkMastery(
  turnId: string,
  orderNo: number,
  answers: Record<string, string>
): Promise<HttpResult<MasteryState>> {
  const result = await request<MasteryDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/steps/${orderNo}/mastery/check`,
    body: { answers }
  })
  if (!result.ok || !result.data) {
    return { ok: false, status: result.status, error: result.error }
  }
  return { ok: true, status: result.status, data: toState(result.data) }
}
