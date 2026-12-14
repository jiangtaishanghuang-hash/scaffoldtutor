import { request } from '@/api/http'
import type { HttpResult } from '@/types'

export interface AdviceWeakNode {
  nodeRef: string
  title: string
  status: string
}

export interface TurnAdvice {
  text: string
  source: 'model' | 'rule'
  modelId: string
  weakNodes: AdviceWeakNode[]
  generatedAt: string
}

interface TurnAdviceDto {
  text: string
  source: 'model' | 'rule'
  model_id: string
  weak_nodes: { node_ref: string; title: string; status: string }[]
  generated_at: string
}

/** 基于当前计划、步骤与学习偏好生成一条建议；模型失败时后端规则兜底。 */
export async function fetchTurnAdvice(
  turnId: string
): Promise<HttpResult<TurnAdvice>> {
  const result = await request<TurnAdviceDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/advice`
  })
  if (result.ok && result.data) {
    const data = result.data
    return {
      ok: true,
      status: result.status,
      data: {
        text: data.text,
        source: data.source,
        modelId: data.model_id,
        weakNodes: (data.weak_nodes ?? []).map((item) => ({
          nodeRef: item.node_ref,
          title: item.title,
          status: item.status
        })),
        generatedAt: data.generated_at
      }
    }
  }
  return { ok: false, status: result.status, error: result.error }
}
