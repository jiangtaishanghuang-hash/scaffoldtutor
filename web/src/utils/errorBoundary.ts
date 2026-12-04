/**
 * 全局错误边界（最小实现）。
 *
 * 目的：组件渲染/生命周期里抛错时，Vue 默认只在 console 报一行，页面会停在半渲染状态，
 * 用户看到的是"点了没反应"。这里做三件事：
 *   1) 记录（带组件栈），便于排查；
 *   2) 提示用户"这一步出错了"，而不是静默；
 *   3) 不让同一个错误无限刷屏（同一条消息 5 秒内只提示一次）。
 *
 * 不做什么：不自动重试、不上报远端（没有后端接收方），也不吞掉 Promise 的 reject——
 * 未处理的 Promise 拒绝单独走 `unhandledrejection`。
 */

type ErrorPayload = {
  message: string
  info?: string
  component?: string
}

const THROTTLE_MS = 5000

let lastShown = ''
let lastShownAt = 0

function toast(message: string): void {
  // 用原生 DOM 而不是 Vant：错误边界可能在 Vant 还没装好时触发。
  const host = document.createElement('div')
  host.textContent = message
  host.setAttribute('role', 'alert')
  host.style.cssText = [
    'position:fixed',
    'left:50%',
    'top:16%',
    'transform:translateX(-50%)',
    'z-index:99999',
    'max-width:80vw',
    'padding:10px 16px',
    'border-radius:8px',
    'background:rgba(42,42,42,.92)',
    'color:#fff',
    'font-size:14px',
    'line-height:1.5',
    'box-shadow:0 6px 24px rgba(0,0,0,.18)',
  ].join(';')
  document.body.appendChild(host)
  window.setTimeout(() => {
    host.style.opacity = '0'
    host.style.transition = 'opacity .3s'
    window.setTimeout(() => host.remove(), 320)
  }, 2800)
}

function report(payload: ErrorPayload): void {
  // eslint-disable-next-line no-console
  console.error('[app-error]', payload)
  const now = Date.now()
  if (payload.message === lastShown && now - lastShownAt < THROTTLE_MS) {
    return
  }
  lastShown = payload.message
  lastShownAt = now
  toast('这一步出错了，可以重试一次')
}

/** 装到 app.config.errorHandler 上。 */
export function handleVueError(error: unknown, info: string, component?: string): void {
  const message = error instanceof Error ? error.message : String(error)
  report({ message, info, component })
}

/** 未处理的 Promise 拒绝（例如 await 了没有 catch 的请求）。 */
export function handleUnhandledRejection(event: PromiseRejectionEvent): void {
  const reason = event.reason
  const message = reason instanceof Error ? reason.message : String(reason)
  report({ message, info: 'unhandledrejection' })
}

/** 在 main.ts 里调用一次。 */
export function setupErrorBoundary(app: { config: { errorHandler?: unknown } }): void {
  app.config.errorHandler = (error: unknown, instance: unknown, info: string) => {
    const name = (instance as { $options?: { name?: string } } | null)?.$options?.name
    handleVueError(error, info, name)
  }
  window.addEventListener('unhandledrejection', handleUnhandledRejection)
}
