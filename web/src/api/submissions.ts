import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

interface SubmissionDto {
  submission_id: string
  turn_id: string
  node_ref: string | null
  char_count: number
  content: string
  created_at: string
}

interface SubmissionListDto {
  items: SubmissionDto[]
  total: number
}

export interface Submission {
  submissionId: string
  turnId: string
  nodeRef: string | null
  charCount: number
  content: string
  createdAt: string
}

export interface SubmissionSnapshot {
  items: Submission[]
  total: number
}

function failure(status: number, code: string): HttpResult<never> {
  return {
    ok: false,
    status,
    error: { code, message: codeToMessage(code) }
  }
}

function toSubmission(dto: SubmissionDto): Submission {
  return {
    submissionId: dto.submission_id,
    turnId: dto.turn_id,
    nodeRef: dto.node_ref,
    charCount: dto.char_count,
    content: dto.content,
    createdAt: dto.created_at
  }
}

export async function fetchSubmissions(
  turnId: string
): Promise<HttpResult<SubmissionSnapshot>> {
  const result = await request<SubmissionListDto>({
    method: 'GET',
    path: `/api/turns/${encodeURIComponent(turnId)}/submissions`
  })
  if (!result.ok || !result.data) {
    const code = result.error?.code ?? 'UNKNOWN'
    return failure(result.status, code)
  }
  const data = result.data
  return {
    ok: true,
    status: result.status,
    data: {
      items: (data.items ?? []).map(toSubmission),
      total: data.total ?? 0
    }
  }
}

export async function createSubmission(
  turnId: string,
  content: string,
  nodeRef?: string | null
): Promise<HttpResult<Submission>> {
  const result = await request<SubmissionDto>({
    method: 'POST',
    path: `/api/turns/${encodeURIComponent(turnId)}/submissions`,
    body: nodeRef ? { content, node_ref: nodeRef } : { content }
  })
  if (!result.ok || !result.data) {
    const code = result.error?.code ?? 'UNKNOWN'
    return failure(result.status, code)
  }
  return { ok: true, status: result.status, data: toSubmission(result.data) }
}
