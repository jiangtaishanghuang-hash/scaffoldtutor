import { codeToMessage } from '@/api/errors'
import { request } from '@/api/http'
import type { HttpResult } from '@/types'

function failure(status: number, code: string): HttpResult<never> {
  return { ok: false, status, error: { code, message: codeToMessage(code) } }
}

/** 与后端 ProgressLevel 一致：地图上的颜色只表达这五种状态。 */
export type MapLevel = 'mastered' | 'needs_review' | 'in_progress' | 'not_started' | 'insufficient'

export interface MapNodeDto {
  node_ref: string
  title: string
  level: MapLevel
  prerequisites: string[]
  depth: number
  last_event_at: string | null
}

export interface MapEdgeDto {
  from_node: string
  to_node: string
}

export interface KnowledgeMapDto {
  course_id: string
  course_title: string
  nodes: MapNodeDto[]
  edges: MapEdgeDto[]
  total: number
}

export interface MapNode {
  nodeRef: string
  title: string
  level: MapLevel
  prerequisites: string[]
  depth: number
  lastEventAt: string | null
}

export interface KnowledgeMap {
  courseId: string
  courseTitle: string
  nodes: MapNode[]
  edges: { from: string; to: string }[]
  total: number
}

export const LEVEL_LABELS: Record<MapLevel, string> = {
  mastered: '已掌握',
  needs_review: '需复习',
  in_progress: '进行中',
  not_started: '未开始',
  insufficient: '证据不足'
}

export function toKnowledgeMap(dto: KnowledgeMapDto): KnowledgeMap {
  return {
    courseId: dto.course_id,
    courseTitle: dto.course_title,
    nodes: dto.nodes.map((node) => ({
      nodeRef: node.node_ref,
      title: node.title,
      level: node.level,
      prerequisites: node.prerequisites ?? [],
      depth: node.depth,
      lastEventAt: node.last_event_at ?? null
    })),
    edges: dto.edges.map((edge) => ({ from: edge.from_node, to: edge.to_node })),
    total: dto.total
  }
}

export async function fetchKnowledgeMap(turnId: string): Promise<HttpResult<KnowledgeMap>> {
  const result = await request<KnowledgeMapDto>({
    path: `/api/turns/${turnId}/path/map`,
    method: 'GET'
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toKnowledgeMap(result.data) }
}
