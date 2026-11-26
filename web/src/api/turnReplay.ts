import { request } from '@/api/http'
import { codeToMessage, normalizeError } from '@/api/errors'
import type { HttpResult, NormalizedError } from '@/types'
import type { ReplayReportInput, TimelineModel } from '@/teacher/components/timeline'
import { describeReason, toTimelineModel, typeLabel } from '@/teacher/components/timeline'

export interface ReplayEntryView {
  eventId: string
  seq: number
  type: string
  typeText: string
  payload: Record<string, unknown>
  createdAt: string
  fromState: string | null
  toState: string | null
  isTransition: boolean
  isDivergence: boolean
}

export interface ReplayView {
  turnId: string
  targetSeq: number
  maxSeq: number
  state: string | null
  nextSeq: number
  eventCount: number
  consistent: boolean
  firstDivergence: number | null
  divergenceReason: string | null
  divergenceText: string
  matchesCurrent: boolean | null
  entries: ReplayEntryView[]
  hasMore: boolean
  /** 纯展示模型（时间轴组件直接消费，避免再转一次）。 */
  timeline: TimelineModel
}

export interface ReplayQuery {
  targetSeq?: number
  afterSeq?: number
  limit?: number
}

function failure(status: number, code: string): HttpResult<never> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

function toEntry(dto: ReplayReportInput['entries'][number]): ReplayEntryView {
  return {
    eventId: dto.event_id,
    seq: dto.seq,
    type: dto.type,
    typeText: typeLabel(dto.type),
    payload:
      typeof dto.payload === 'object' && dto.payload !== null
        ? dto.payload
        : {},
    createdAt: dto.created_at,
    fromState: dto.from_state,
    toState: dto.to_state,
    isTransition: dto.is_transition,
    isDivergence: dto.is_divergence
  }
}

export function toReplayView(report: ReplayReportInput): ReplayView {
  const entries = Array.isArray(report.entries) ? report.entries : []
  return {
    turnId: report.turn_id,
    targetSeq: report.target_seq,
    maxSeq: report.max_seq,
    state: report.state,
    nextSeq: report.next_seq,
    eventCount: report.event_count,
    consistent: report.consistent,
    firstDivergence: report.first_divergence,
    divergenceReason: report.divergence_reason,
    divergenceText: describeReason(report.divergence_reason),
    matchesCurrent: report.matches_current,
    entries: entries.map(toEntry),
    hasMore: report.has_more,
    timeline: toTimelineModel(report)
  }
}

export async function fetchTurnReplay(
  turnId: string,
  params: ReplayQuery = {},
  options: { signal?: AbortSignal } = {}
): Promise<HttpResult<ReplayView>> {
  const query: Record<string, string> = {}
  if (params.targetSeq !== undefined) {
    query.target_seq = String(params.targetSeq)
  }
  if (params.afterSeq !== undefined) {
    query.after_seq = String(params.afterSeq)
  }
  if (params.limit !== undefined) {
    query.limit = String(params.limit)
  }
  const result = await request<ReplayReportInput>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/replay`,
    query: Object.keys(query).length > 0 ? query : undefined,
    signal: options.signal
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toReplayView(result.data) }
}

const REPLAY_MESSAGES: Record<string, string> = {
  REPLAY_TARGET_INVALID: '目标序号不合法，请重新选择',
  REPLAY_TARGET_UNREACHABLE: '目标序号超出已有事件，已回到最新进度'
}

/** 把推演失败归一化为中文提示；不做任何技术细节外泄。 */
export function describeReplayError(err: unknown): string {
  const normalized = normalizeError(err)
  return REPLAY_MESSAGES[normalized.code] ?? normalized.message
}

export function isUnreachable(err: unknown): boolean {
  if (typeof err !== 'object' || err === null) {
    return false
  }
  const maybe = err as Partial<NormalizedError>
  return maybe.code === 'REPLAY_TARGET_UNREACHABLE'
}
