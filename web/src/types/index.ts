export type RouteKey = 'taskBoard' | 'weekly' | 'replay' | 'profile'

export interface PageMeta {
  key: RouteKey
  path: string
  title: string
  order: number
}

export interface NavItem {
  key: RouteKey
  label: string
  icon: string
  path: string
}

export type Method = 'GET' | 'POST' | 'PUT' | 'DELETE'

export interface RequestOptions {
  method: Method
  path: string
  query?: Record<string, string>
  body?: unknown
  signal?: AbortSignal
  headers?: Record<string, string>
}

export interface NormalizedError {
  code: string
  message: string
}

export interface HttpResult<T> {
  ok: boolean
  status: number
  data?: T
  error?: NormalizedError
}

export interface HealthProbeResult {
  reachable: boolean
  degraded: boolean
  normalized?: NormalizedError
}

export type ConnectivityPhase = 'unknown' | 'probing' | 'reachable' | 'unreachable'

export interface ApiConfig {
  baseUrl: string
  timeoutMs: number
  pwaEnabled: boolean
}
export type TurnStatus = 'DRAFT' | 'READY' | 'RUNNING' | 'PENDING_GATE' | 'DONE' | 'FAILED'

export interface Turn {
  turnId: string
  studentId: string
  topic: string
  status: TurnStatus
}

export interface CreateTurnInput {
  studentId: string
  topic: string
  requestId?: string
  /** 计划生成后先停待确认，等教师放行再展开执行图。 */
  requirePlanApproval?: boolean
}

export interface StreamChunk {
  type: 'chunk'
  seq: number
  text: string
}

export interface StreamDone {
  type: 'done'
}

export interface StreamError {
  type: 'error'
  code: string
  message: string
}

export interface StreamMeta {
  type: 'meta'
  model_mode: 'model' | 'stub'
  reason?: string
  model_id?: string
}

export type StreamFrame = StreamMeta | StreamChunk | StreamDone | StreamError

export interface StreamHandlers {
  onChunk(chunk: StreamChunk): void
  onDone(): void
  onError(error: NormalizedError): void
  /** 首帧元信息：产出方是真实模型还是桩文本。缺省时按桩模式处理。 */
  onMeta?(meta: StreamMeta): void
}