export type RouteKey = 'taskBoard' | 'study' | 'profile'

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

export type StreamFrame = StreamChunk | StreamDone | StreamError

export interface StreamHandlers {
  onChunk(chunk: StreamChunk): void
  onDone(): void
  onError(error: NormalizedError): void
}