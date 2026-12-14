/**
 * 动效偏好（用户级开关，存在本机）。
 * 「关闭」等价于系统级 `prefers-reduced-motion: reduce`：所有过渡立即完成，
 * 内容不会隐藏，庆祝层只保留文字。
 */
const KEY = 'scaffoldtutor.motion.v1'

export function isMotionOff(): boolean {
  try {
    return window.localStorage.getItem(KEY) === 'off'
  } catch {
    return false
  }
}

export function applyMotionPref(off: boolean): void {
  const root = document.documentElement
  if (off) {
    root.dataset.motion = 'off'
  } else {
    delete root.dataset.motion
  }
}

export function setMotionOff(off: boolean): void {
  try {
    window.localStorage.setItem(KEY, off ? 'off' : 'on')
  } catch {
    // 隐私模式下写不进去也不影响本次会话
  }
  applyMotionPref(off)
}
