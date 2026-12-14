import { request } from '@/api/http'
import type { HttpResult } from '@/types'

export interface TutorChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface TutorChatInput {
  message: string
  nodeRef?: string
  history?: TutorChatMessage[]
}

export interface TutorChatReply {
  reply: string
  modelId: string
  nodeRef: string
  nodeTitle: string
  planVersion: number
  suggestions: string[]
}

interface TutorChatDto {
  reply: string
  model_id: string
  node_ref: string
  node_title: string
  plan_version: number
  suggestions: string[]
}

/** 计划感知的学习助手：后端只读当前计划，不写回合状态。 */
export async function chatWithTutor(
  turnId: string,
  input: TutorChatInput
): Promise<HttpResult<TutorChatReply>> {
  const result = await request<TutorChatDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/assistant/chat`,
    body: {
      message: input.message,
      node_ref: input.nodeRef,
      history: input.history ?? []
    }
  })

  if (result.ok && result.data) {
    const data = result.data
    return {
      ok: true,
      status: result.status,
      data: {
        reply: data.reply,
        modelId: data.model_id,
        nodeRef: data.node_ref,
        nodeTitle: data.node_title,
        planVersion: data.plan_version,
        suggestions: data.suggestions ?? []
      }
    }
  }

  return { ok: false, status: result.status, error: result.error }
}
