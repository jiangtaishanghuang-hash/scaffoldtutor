import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

interface HintGateDto {
  gate_id: string
  checklist: string[]
  created_at: string
}

interface HintDto {
  level: number
  text: string
  hints_remaining: number
  fallback_used: boolean
  rejected_reason: string | null
  gate: HintGateDto | null
}

interface GateSubmitDto {
  gate_id: string
  state: string
  submitted_at: string
  next_hint_level: number
}

export interface HintGate {
  gateId: string
  checklist: string[]
  createdAt: string
}

export interface HintResult {
  level: number
  text: string
  hintsRemaining: number
  /** 候选提示被安全闸拦下、已改用 fallback 模板。 */
  fallbackUsed: boolean
  rejectedReason: string | null
  /** 非空表示本级之后建立了闸门，提交思考前不再放行提示。 */
  gate: HintGate | null
}

export interface GateSubmission {
  gateId: string
  state: string
  submittedAt: string
  nextHintLevel: number
}

function failure(status: number, code: string): HttpResult<never> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

function toHint(dto: HintDto): HintResult {
  return {
    level: dto.level,
    text: dto.text,
    hintsRemaining: dto.hints_remaining,
    fallbackUsed: dto.fallback_used === true,
    rejectedReason: dto.rejected_reason ?? null,
    gate: dto.gate
      ? {
          gateId: dto.gate.gate_id,
          checklist: Array.isArray(dto.gate.checklist) ? dto.gate.checklist : [],
          createdAt: dto.gate.created_at
        }
      : null
  }
}

export async function fetchHint(
  turnId: string,
  nodeRef?: string
): Promise<HttpResult<HintResult>> {
  const body: Record<string, unknown> = {}
  if (nodeRef) {
    body.node_ref = nodeRef
  }
  const result = await request<HintDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/hints`,
    body
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data || typeof result.data.text !== 'string') {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toHint(result.data) }
}

export async function submitHintGate(
  turnId: string,
  gateId: string,
  reflection: string
): Promise<HttpResult<GateSubmission>> {
  const result = await request<GateSubmitDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/gates/${encodeURIComponent(gateId)}/submit`,
    body: { reflection }
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || typeof data.gate_id !== 'string') {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      gateId: data.gate_id,
      state: data.state,
      submittedAt: data.submitted_at,
      nextHintLevel: data.next_hint_level
    }
  }
}
