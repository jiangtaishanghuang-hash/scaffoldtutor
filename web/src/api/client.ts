import { request } from '@/api/http'
import { streamTurn as runStreamTurn } from '@/api/stream'
import type {
  CreateTurnInput,
  HealthProbeResult,
  HttpResult,
  StreamHandlers,
  Turn,
  TurnStatus
} from '@/types'

interface HealthResponse {
  status: 'ok' | 'degraded'
  storage: 'ready' | 'unavailable'
}

interface TurnCreateResponse {
  turn_id: string
  student_id: string
  topic: string
  status: TurnStatus
}

export interface ApiClient {
  /** 连通性探测：调用 /health，返回归一化结果，不抛出原始错误。 */
  probe(): Promise<HealthProbeResult>
  /** 创建回合：提交主题，返回归一化的回合结果。 */
  createTurn(input: CreateTurnInput): Promise<HttpResult<Turn>>
  /** 流式订阅：逐帧回调 chunk/done/error，网络断线自动退避重连。 */
  streamTurn(
    turnId: string,
    handlers: StreamHandlers,
    signal?: AbortSignal
  ): Promise<void>
}

async function probe(): Promise<HealthProbeResult> {
  const result = await request<HealthResponse>({
    method: 'GET',
    path: '/health'
  })

  if (result.ok) {
    const data = result.data
    const degraded =
      data?.status === 'degraded' || data?.storage === 'unavailable'
    return { reachable: true, degraded }
  }

  return { reachable: false, degraded: false, normalized: result.error }
}

async function createTurn(
  input: CreateTurnInput
): Promise<HttpResult<Turn>> {
  // 同一回合的重复提交（双击、重试、PWA 重放）必须复用同一个键，后端据此去重。
  const requestId = input.requestId ?? crypto.randomUUID()
  const result = await request<TurnCreateResponse>({
    method: 'POST',
    path: '/api/turns',
    headers: { 'Idempotency-Key': requestId },
    body: {
      student_id: input.studentId,
      topic: input.topic,
      require_plan_approval: input.requirePlanApproval ?? false
    }
  })

  if (result.ok && result.data) {
    const data = result.data
    return {
      ok: true,
      status: result.status,
      data: {
        turnId: data.turn_id,
        studentId: data.student_id,
        topic: data.topic,
        status: data.status
      }
    }
  }

  return { ok: false, status: result.status, error: result.error }
}

async function streamTurn(
  turnId: string,
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  await runStreamTurn(turnId, handlers, signal)
}

/**
 * 端上唯一对外请求出口。
 * 页面层与状态层只能经此访问后端，禁止直接引用 http.ts / stream.ts 或裸 fetch。
 */
export const apiClient: ApiClient = {
  probe,
  createTurn,
  streamTurn
}