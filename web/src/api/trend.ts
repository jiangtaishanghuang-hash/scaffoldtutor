import { codeToMessage } from '@/api/errors'
import { request } from '@/api/http'
import type { HttpResult } from '@/types'

/** 与后端 TrendPointView 一一对应；前端不做任何推断，只画数。 */
export interface TrendPointDto {
  day: string
  hints: number
  failed: number
  completed: number
  submissions: number
  rejected: number
}

export interface TrendTotalsDto {
  hints: number
  failed: number
  completed: number
  submissions: number
  rejected: number
}

export interface TrendDto {
  turn_id: string
  days: number
  start_day: string
  end_day: string
  points: TrendPointDto[]
  totals: TrendTotalsDto
}

export interface TrendPoint {
  day: string
  hints: number
  failed: number
  completed: number
  submissions: number
  rejected: number
}

export interface TrendSummary {
  turnId: string
  days: number
  startDay: string
  endDay: string
  points: TrendPoint[]
  totals: TrendTotalsDto
}

function failure(status: number, code: string): HttpResult<never> {
  return { ok: false, status, error: { code, message: codeToMessage(code) } }
}

export function toTrendSummary(dto: TrendDto): TrendSummary {
  return {
    turnId: dto.turn_id,
    days: dto.days,
    startDay: dto.start_day,
    endDay: dto.end_day,
    points: dto.points.map((point) => ({
      day: point.day,
      hints: point.hints,
      failed: point.failed,
      completed: point.completed,
      submissions: point.submissions,
      rejected: point.rejected
    })),
    totals: dto.totals
  }
}

export async function fetchTrend(
  turnId: string,
  days = 14
): Promise<HttpResult<TrendSummary>> {
  const result = await request<TrendDto>({
    path: `/api/turns/${turnId}/trend?days=${days}`,
    method: 'GET'
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  if (!result.data) {
    return failure(result.status, 'UNKNOWN')
  }
  return { ok: true, status: result.status, data: toTrendSummary(result.data) }
}

/** 一句话节奏：只说数，不下"进步/退步"的道德判断。 */
export function rhythmText(summary: TrendSummary): string {
  const { hints, failed, completed } = summary.totals
  if (completed === 0 && hints === 0 && failed === 0) {
    return '这段时间还没有学习记录。'
  }
  const parts = [`完成 ${completed} 步`]
  if (hints > 0) {
    parts.push(`要了 ${hints} 次提示`)
  }
  if (failed > 0) {
    parts.push(`${failed} 次没通过`)
  }
  if (completed > 0 && hints >= completed * 2) {
    parts.push('提示比完成还多，卡点可能集中在某一步')
  }
  return parts.join('，') + '。'
}
