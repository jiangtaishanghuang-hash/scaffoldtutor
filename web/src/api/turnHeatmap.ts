import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

export type HeatmapStage = 'hint' | 'practice' | 'gate'

interface TurnHeatmapGroupDto {
  node_ref: string
  stage: HeatmapStage
  hint_count: number
  failed_count: number
  rejected_count: number
  total: number
}

interface TurnHeatmapTopDto {
  node_ref: string
  density: number
}

interface TurnHeatmapDto {
  turn_id: string
  skipped: number
  groups: TurnHeatmapGroupDto[]
  top: TurnHeatmapTopDto[]
}

interface TurnHeatmapEventDto {
  event_id: string
  seq: number
  type: string
  stage: HeatmapStage
  created_at: string
  hint_level: number | null
  failed_reason: string | null
  attempt: number | null
}

interface TurnHeatmapDrilldownDto {
  turn_id: string
  node_ref: string
  stage: HeatmapStage | null
  total: number
  truncated: boolean
  items: TurnHeatmapEventDto[]
}

export interface TurnHeatmapGroup {
  nodeRef: string
  stage: HeatmapStage
  hintCount: number
  failedCount: number
  rejectedCount: number
  total: number
}

export interface TurnHeatmapTopNode {
  nodeRef: string
  density: number
}

export interface TurnHeatmapSnapshot {
  turnId: string
  skipped: number
  groups: TurnHeatmapGroup[]
  top: TurnHeatmapTopNode[]
}

export interface TurnHeatmapEvent {
  eventId: string
  seq: number
  type: string
  stage: HeatmapStage
  createdAt: string
  hintLevel: number | null
  failedReason: string | null
  attempt: number | null
}

export interface TurnHeatmapDrilldown {
  turnId: string
  nodeRef: string
  stage: HeatmapStage | null
  total: number
  truncated: boolean
  items: TurnHeatmapEvent[]
}

function failure(status: number, code: string): HttpResult<never> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

function toGroup(dto: TurnHeatmapGroupDto): TurnHeatmapGroup {
  return {
    nodeRef: dto.node_ref,
    stage: dto.stage,
    hintCount: dto.hint_count,
    failedCount: dto.failed_count,
    rejectedCount: dto.rejected_count,
    total: dto.total
  }
}

function toEvent(dto: TurnHeatmapEventDto): TurnHeatmapEvent {
  return {
    eventId: dto.event_id,
    seq: dto.seq,
    type: dto.type,
    stage: dto.stage,
    createdAt: dto.created_at,
    hintLevel: dto.hint_level,
    failedReason: dto.failed_reason,
    attempt: dto.attempt
  }
}

export async function fetchTurnHeatmap(
  turnId: string
): Promise<HttpResult<TurnHeatmapSnapshot>> {
  const result = await request<TurnHeatmapDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/heatmap`
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || !Array.isArray(data.groups) || !Array.isArray(data.top)) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      turnId: data.turn_id,
      skipped: data.skipped,
      groups: data.groups.map(toGroup),
      top: data.top.map((item) => ({ nodeRef: item.node_ref, density: item.density }))
    }
  }
}

export async function fetchTurnHeatmapDrilldown(
  turnId: string,
  nodeRef: string,
  options: { stage?: HeatmapStage; limit?: number } = {}
): Promise<HttpResult<TurnHeatmapDrilldown>> {
  const query = new URLSearchParams()
  if (options.stage) {
    query.set('stage', options.stage)
  }
  if (options.limit !== undefined) {
    query.set('limit', String(options.limit))
  }
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const result = await request<TurnHeatmapDrilldownDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/heatmap/${encodeURIComponent(nodeRef)}${suffix}`
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || !Array.isArray(data.items)) {
    return failure(result.status, 'UNKNOWN')
  }
  return {
    ok: true,
    status: result.status,
    data: {
      turnId: data.turn_id,
      nodeRef: data.node_ref,
      stage: data.stage,
      total: data.total,
      truncated: data.truncated,
      items: data.items.map(toEvent)
    }
  }
}
