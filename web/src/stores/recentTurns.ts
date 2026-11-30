/**
 * 最近学习回合的本地索引。
 *
 * 学生端没有"我的回合列表"接口（`GET /api/turns` 是教师视角、按班级鉴权），
 * 所以首页只能记住本机创建过的回合：仅存 turn_id / 主题 / 时间，不存任何
 * 学习内容。数据丢了不影响正确性，只是首页少一条入口。
 */

const STORAGE_KEY = 'scaffoldtutor.recentTurns.v1'
const MAX_ENTRIES = 5

export interface RecentTurn {
  turnId: string
  topic: string
  createdAt: string
}

function isRecentTurn(value: unknown): value is RecentTurn {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const item = value as Record<string, unknown>
  return (
    typeof item.turnId === 'string' &&
    item.turnId !== '' &&
    typeof item.topic === 'string' &&
    typeof item.createdAt === 'string'
  )
}

export function listRecentTurns(): RecentTurn[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (raw === null) {
      return []
    }
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) {
      return []
    }
    return parsed.filter(isRecentTurn).slice(0, MAX_ENTRIES)
  } catch {
    // 隐私模式或存储被禁用时按"没有记录"处理，不影响学习流程。
    return []
  }
}

export function rememberTurn(turnId: string, topic: string): void {
  if (turnId === '') {
    return
  }
  const entry: RecentTurn = {
    turnId,
    topic: topic.trim() === '' ? '未命名主题' : topic.trim(),
    createdAt: new Date().toISOString()
  }
  const rest = listRecentTurns().filter((item) => item.turnId !== turnId)
  try {
    window.localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify([entry, ...rest].slice(0, MAX_ENTRIES))
    )
  } catch {
    // 写入失败同样不影响主流程，下次进首页只是看不到这条记录。
  }
}
