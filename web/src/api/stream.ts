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
  } catch (error) {
    handlers.onError(normalizeError(error))
  } finally {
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
  signal?: AbortSignal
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

/**
 * 流式订阅：主路径走 ReadableStream 逐块解析 SSE；不支持流时降级为
 * 整读后定时逐段回调。对外回调契约（onChunk/onDone/onError）不变。
 */
export async function streamTurn(
  turnId: string,
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const path = `/api/turns/${encodeURIComponent(turnId)}/stream`
  let response: Response
  try {
    response = await fetch(buildUrl(path), {
      method: 'GET',
      headers: { Accept: 'text/event-stream' },
      signal
    })
  } catch (error) {
    handlers.onError(normalizeError(error))
    return
  }

  if (!response.ok) {
    handlers.onError(await readError(response))
    return
  }

  if (response.body && typeof response.body.getReader === 'function') {
    await runPrimary(response, handlers)
  } else {
    await runFallback(response, handlers, signal)
  }
}