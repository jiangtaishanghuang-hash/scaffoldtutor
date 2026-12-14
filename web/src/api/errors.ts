import type { NormalizedError } from '@/types'

const ERROR_MESSAGE_MAP: Record<string, string> = {
  AUTH_REQUIRED: '登录已失效，请重新登录',
  AUTH_INVALID_CREDENTIALS: '用户名或口令错误',
  AUTH_RATE_LIMITED: '尝试过于频繁，请稍后再试',
  ROLE_FORBIDDEN: '无权执行该操作',
  CLASS_NOT_FOUND: '未找到相关班级',
  STORAGE_UNAVAILABLE: '服务暂不可用，请稍后重试',
  TURN_NOT_FOUND: '未找到相关记录',
  STEP_NOT_FOUND: '未找到该步骤',
  STEP_NOT_PENDING: '该步骤不在待开始状态',
  STEP_NOT_RUNNING: '该步骤不在进行中',
  MASTERY_NOT_PASSED: '请先完成当前知识点的过关判定',
  MASTERY_NOT_CONFIGURED: '该知识点未配置过关条件',
  UNKNOWN_CRITERION: '提交了未知的判定项',
  SEQ_CONFLICT: '回合已被推进，请刷新后重试',
  REPLAY_TARGET_INVALID: '目标序号不合法，请重新选择',
  REPLAY_TARGET_UNREACHABLE: '目标序号超出已有事件，已回到最新进度',
  VALIDATION_ERROR: '提交内容不合规，请检查后重试',
  INTERNAL_ERROR: '服务异常，请稍后重试',
  STREAM_ABORTED: '服务异常，请稍后重试',
  TIMEOUT: '请求超时，请稍后重试',
  CANCELLED: '已取消操作',
  NETWORK: '服务暂不可用，请检查网络',
  UNKNOWN: '操作失败，请稍后重试'
}

const FALLBACK: NormalizedError = {
  code: 'UNKNOWN',
  message: ERROR_MESSAGE_MAP.UNKNOWN
}

export function codeToMessage(code: string): string {
  return ERROR_MESSAGE_MAP[code] ?? ERROR_MESSAGE_MAP.UNKNOWN
}

function isAbortError(input: unknown): boolean {
  return (
    typeof input === 'object' &&
    input !== null &&
    (input as { name?: unknown }).name === 'AbortError'
  )
}

function isErrorBody(
  input: unknown
): input is { error: { code: string; message?: string } } {
  if (typeof input !== 'object' || input === null) {
    return false
  }
  const maybe = input as { error?: unknown }
  if (typeof maybe.error !== 'object' || maybe.error === null) {
    return false
  }
  const err = maybe.error as { code?: unknown }
  return typeof err.code === 'string' && err.code.trim() !== ''
}

/**
 * 将任意失败输入归一化为可直接上屏的中文提示。
 * 永不抛出，恒有返回值；不暴露原始 message / 堆栈 / 内部路径。
 */
export function normalizeError(input: unknown): NormalizedError {
  if (typeof input === 'string' && input.trim() !== '') {
    return { code: input, message: codeToMessage(input) }
  }
  if (isAbortError(input)) {
    return { code: 'TIMEOUT', message: ERROR_MESSAGE_MAP.TIMEOUT }
  }
  if (isErrorBody(input)) {
    return { code: input.error.code, message: codeToMessage(input.error.code) }
  }
  if (input instanceof Error) {
    return { code: 'NETWORK', message: ERROR_MESSAGE_MAP.NETWORK }
  }
  return FALLBACK
}