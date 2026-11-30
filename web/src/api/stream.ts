import { apiConfig } from '@/config/env'
import { normalizeError } from '@/api/errors'
import type {
  NormalizedError,
  StreamChunk,
  StreamFrame,
  StreamHandlers
} from '@/types'

const FALLBACK_INTERVAL_MS = 400

function buildUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`
  return `${apiConfig.baseUrl}${normalized}`
}

function parseFrames(text: string): StreamFrame[] {
  const frames: StreamFrame[] = []
  const blocks = text.split(/\n\n+/)
  for (const block of blocks) {
    const trimmed = block.trim()
    if (trimmed === '') {
      continue
    }
    const dataLine = trimmed
      .split('\n')
      .map((line) => line.trim())
      .find((line) => line.startsWith('data:'))
    if (!dataLine) {
      continue
    }
    const payload = dataLine.slice('data:'.length).trim()
    if (payload === '') {
      continue
    }
    try {
      frames.push(JSON.parse(payload) as StreamFrame)
    } catch {
      // 忽略无法解析的帧
    }
  }
  return frames
}

function dispatchFrame(
  frame: StreamFrame | undefined,
  handlers: StreamHandlers
): void {
  if (!frame) {
    return
  }
  if (frame.type === 'chunk') {
    handlers.onChunk(frame)
  } else if (frame.type === 'meta') {
    handlers.onMeta?.(frame)
  } else if (frame.type === 'done') {
    handlers.onDone()
  } else {
    handlers.onError(normalizeError(frame.code))
  }
}

async function runPrimary(
  response: Response,
  handlers: StreamHandlers
): Promise<void> {
  const reader = response.body!.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) {
        break
      }
      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() ?? ''
      for (const block of blocks) {
        dispatchFrame(parseFrames(block)[0], handlers)
      }
    }
    buffer += decoder.decode()
    if (buffer.trim() !== '') {
      dispatchFrame(parseFrames(buffer)[0], handlers)
    }
  } finally {
    // 读取异常向上抛，交给重连逻辑判断是否断线；这里只负责释放读取器。
    try {
      reader.releaseLock()
    } catch {
      // 读取器可能已释放
    }
  }
}

async function runFallback(
  response: Response,
  handlers: StreamHandlers,
  signal?: AbortSignal,
  skipSeq = 0
): Promise<void> {
  const text = await response.text()
  const frames = parseFrames(text)

  const errorFrame = frames.find((frame) => frame.type === 'error')
  if (errorFrame) {
    dispatchFrame(errorFrame, handlers)
    return
  }

  const chunks = frames.filter((frame): frame is StreamChunk => frame.type === 'chunk')
  for (const chunk of chunks) {
    if (signal?.aborted) {
      return
    }
    if (chunk.seq <= skipSeq) {
      continue
    }
    await new Promise<void>((resolve) => {
      setTimeout(resolve, FALLBACK_INTERVAL_MS)
    })
    handlers.onChunk(chunk)
  }

  handlers.onDone()
}

async function readError(response: Response): Promise<NormalizedError> {
  try {
    const text = await response.text()
    if (text !== '') {
      return normalizeError(JSON.parse(text) as unknown)
    }
  } catch {
    // 忽略解析失败，落到兜底错误码
  }
  return normalizeError(`HTTP_${response.status}`)
}

export interface StreamRetryOptions {
  /** 最多尝试几次（含首次）；默认 3。 */
  attempts?: number
  /** 退避基数（毫秒），按 2 的幂次增长；默认 300。 */
  baseDelayMs?: number
}

const DEFAULT_ATTEMPTS = 3
const DEFAULT_BASE_DELAY_MS = 300

interface AttemptState {
  lastSeq: number
  sawDone: boolean
  failed: NormalizedError | null
}

interface AttemptOutcome {
  state: AttemptState
  /** 断线（网络层）而非业务错误，才值得重连。 */
  retryable: boolean
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms)
  })
}

/**
 * 包一层处理器：断线重连后服务端会从头重放，已交付的序号必须丢掉，
 * 否则同一段文本会在时间轴上出现两次。
 */
function trackHandlers(
  handlers: StreamHandlers,
  state: AttemptState,
  skipSeq: number
): StreamHandlers {
  return {
    onChunk: (chunk) => {
      if (chunk.seq <= skipSeq) {
        return
      }
      state.lastSeq = Math.max(state.lastSeq, chunk.seq)
      handlers.onChunk(chunk)
    },
    onDone: () => {
      state.sawDone = true
      handlers.onDone()
    },
    onMeta: (meta) => {
      handlers.onMeta?.(meta)
    },
    onError: (error) => {
      state.failed = error
    }
  }
}

async function attemptOnce(
  turnId: string,
  handlers: StreamHandlers,
  signal: AbortSignal | undefined,
  skipSeq: number
): Promise<AttemptOutcome> {
  const state: AttemptState = { lastSeq: skipSeq, sawDone: false, failed: null }
  const wrapped = trackHandlers(handlers, state, skipSeq)
  const path = `/api/turns/${encodeURIComponent(turnId)}/stream`

  let response: Response
  try {
    response = await fetch(buildUrl(path), {
      method: 'GET',
      headers: { Accept: 'text/event-stream' },
      signal
    })
  } catch (error) {
    return {
      state: { ...state, failed: normalizeError(error) },
      retryable: signal?.aborted !== true
    }
  }

  if (!response.ok) {
    return { state: { ...state, failed: await readError(response) }, retryable: false }
  }

  try {
    if (response.body && typeof response.body.getReader === 'function') {
      await runPrimary(response, wrapped)
    } else {
      await runFallback(response, wrapped, signal, skipSeq)
    }
  } catch (error) {
    return {
      state: { ...state, failed: normalizeError(error) },
      retryable: signal?.aborted !== true
    }
  }

  return { state, retryable: false }
}

/**
 * 流式订阅：主路径走 ReadableStream 逐块解析 SSE；不支持流时降级为
 * 整读后定时逐段回调。对外回调契约（onChunk/onDone/onError）不变。
 *
 * 断线（网络层失败）按 300/600/1200ms 退避重连，最多 3 次；重连后按已交付
 * 的最大 seq 丢弃重放片段，保证文本不重复。业务错误与终止帧不重连。
 */
export async function streamTurn(
  turnId: string,
  handlers: StreamHandlers,
  signal?: AbortSignal,
  retry: StreamRetryOptions = {}
): Promise<void> {
  const attempts = Math.max(1, Math.trunc(retry.attempts ?? DEFAULT_ATTEMPTS))
  const baseDelay = Math.max(1, Math.trunc(retry.baseDelayMs ?? DEFAULT_BASE_DELAY_MS))
  let skipSeq = 0
  let lastError: NormalizedError | null = null

  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    if (signal?.aborted) {
      return
    }
    const outcome = await attemptOnce(turnId, handlers, signal, skipSeq)
    skipSeq = outcome.state.lastSeq
    if (outcome.state.sawDone) {
      return
    }
    if (!outcome.retryable) {
      if (outcome.state.failed) {
        handlers.onError(outcome.state.failed)
      }
      return
    }
    lastError = outcome.state.failed
    if (attempt < attempts) {
      await sleep(baseDelay * 2 ** (attempt - 1))
    }
  }

  if (lastError) {
    handlers.onError(lastError)
  }
}