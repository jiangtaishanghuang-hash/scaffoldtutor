import type { App, Directive } from 'vue'

/**
 * 交互级动效指令（无第三方库）：
 * - v-reveal   滚动进入视口时淡入上移，可传延迟（毫秒）做级联
 * - v-tilt     指针在卡片上移动时做 3D 倾斜 + 高光（离开回正）
 * - v-magnetic 主按钮跟随指针轻微位移，配合 CSS 高光
 * - v-ripple   已改为全站统一水波 setupGlobalRipple()（所有 .st-btn/.tch-btn/.van-button/.tabbar__item）
 *
 * 全部在 `prefers-reduced-motion: reduce` 下退化为"直接到位"，不隐藏内容。
 */

function reducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    (document.documentElement.dataset.motion === 'off' ||
      (typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches))
  )
}

const REVEALED = 'is-revealed'
let revealObserver: IntersectionObserver | null = null
const revealFallbacks = new WeakMap<HTMLElement, number>()

function getRevealObserver(): IntersectionObserver {
  if (revealObserver === null) {
    revealObserver = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) {
            continue
          }
          const target = entry.target
          target.classList.add(REVEALED)
          revealObserver?.unobserve(target)
        }
      },
      // 元素进入视口下沿 10% 以内就开始，避免"看到空白才动"。
      { rootMargin: '0px 0px -10% 0px', threshold: 0.08 }
    )
  }
  return revealObserver
}

export const vReveal: Directive<HTMLElement, number | undefined> = {
  mounted(el, binding) {
    el.dataset.reveal = ''
    const delay = typeof binding.value === 'number' ? binding.value : 0
    if (delay > 0) {
      el.style.setProperty('--reveal-delay', `${delay}ms`)
    }
    if (reducedMotion() || typeof IntersectionObserver === 'undefined') {
      el.classList.add(REVEALED)
      return
    }
    getRevealObserver().observe(el)
    // 兜底：路由切换/后台标签页等时序下 IO 偶发不回调，元素会一直 opacity:0。
    // 800ms 后若仍在视口内且没被点亮，就直接点亮，宁可少一次动画也不能让内容消失。
    const fallback = window.setTimeout(() => {
      if (el.classList.contains(REVEALED)) {
        return
      }
      const rect = el.getBoundingClientRect()
      if (rect.top < window.innerHeight && rect.bottom > 0) {
        el.classList.add(REVEALED)
        revealObserver?.unobserve(el)
      }
    }, 800)
    revealFallbacks.set(el, fallback)
  },
  unmounted(el) {
    revealObserver?.unobserve(el)
    const fallback = revealFallbacks.get(el)
    if (fallback !== undefined) {
      window.clearTimeout(fallback)
      revealFallbacks.delete(el)
    }
  }
}

interface TiltHandlers {
  move: (event: PointerEvent) => void
  leave: () => void
}

const tiltHandlers = new WeakMap<HTMLElement, TiltHandlers>()

export const vTilt: Directive<HTMLElement, number | undefined> = {
  mounted(el, binding) {
    const max = typeof binding.value === 'number' ? binding.value : 5
    el.dataset.tilt = ''
    const move = (event: PointerEvent): void => {
      // 触屏滚动时也会派发 pointermove，倾斜会让列表"跟着手指歪"，直接跳过。
      if (reducedMotion() || event.pointerType === 'touch') {
        return
      }
      const rect = el.getBoundingClientRect()
      if (rect.width === 0 || rect.height === 0) {
        return
      }
      const px = (event.clientX - rect.left) / rect.width
      const py = (event.clientY - rect.top) / rect.height
      el.style.transition = 'transform 90ms linear'
      el.style.setProperty('--tilt-y', `${(px - 0.5) * max * 2}deg`)
      el.style.setProperty('--tilt-x', `${(0.5 - py) * max * 2}deg`)
      el.style.setProperty('--glare-x', `${px * 100}%`)
      el.style.setProperty('--glare-y', `${py * 100}%`)
      el.classList.add('is-tilting')
    }
    const leave = (): void => {
      el.style.transition = 'transform 460ms cubic-bezier(0.16, 1, 0.3, 1)'
      el.style.setProperty('--tilt-x', '0deg')
      el.style.setProperty('--tilt-y', '0deg')
      el.classList.remove('is-tilting')
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerleave', leave)
    tiltHandlers.set(el, { move, leave })
  },
  unmounted(el) {
    const handlers = tiltHandlers.get(el)
    if (handlers === undefined) {
      return
    }
    el.removeEventListener('pointermove', handlers.move)
    el.removeEventListener('pointerleave', handlers.leave)
    tiltHandlers.delete(el)
  }
}

interface MagnetHandlers {
  move: (event: PointerEvent) => void
  leave: () => void
}

const magnetHandlers = new WeakMap<HTMLElement, MagnetHandlers>()

export const vMagnetic: Directive<HTMLElement, number | undefined> = {
  mounted(el, binding) {
    const strength = typeof binding.value === 'number' ? binding.value : 6
    el.dataset.magnetic = ''
    const move = (event: PointerEvent): void => {
      if (reducedMotion() || event.pointerType === 'touch') {
        return
      }
      const rect = el.getBoundingClientRect()
      if (rect.width === 0 || rect.height === 0) {
        return
      }
      const dx = (event.clientX - (rect.left + rect.width / 2)) / (rect.width / 2)
      const dy = (event.clientY - (rect.top + rect.height / 2)) / (rect.height / 2)
      el.style.setProperty('--mag-x', `${dx * strength}px`)
      el.style.setProperty('--mag-y', `${dy * strength}px`)
      el.style.setProperty('--glow-x', `${((event.clientX - rect.left) / rect.width) * 100}%`)
      el.style.setProperty('--glow-y', `${((event.clientY - rect.top) / rect.height) * 100}%`)
      el.classList.add('is-magnet')
    }
    const leave = (): void => {
      el.style.setProperty('--mag-x', '0px')
      el.style.setProperty('--mag-y', '0px')
      el.classList.remove('is-magnet')
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerleave', leave)
    magnetHandlers.set(el, { move, leave })
  },
  unmounted(el) {
    const handlers = magnetHandlers.get(el)
    if (handlers === undefined) {
      return
    }
    el.removeEventListener('pointermove', handlers.move)
    el.removeEventListener('pointerleave', handlers.leave)
    magnetHandlers.delete(el)
  }
}

/** 参与水波的控件：所有主按钮、Vant 按钮、底部导航（页签不参与，避免裁掉下划线）。 */
const RIPPLE_SELECTOR = ['.st-btn', '.tch-btn', '.van-button', '.tabbar__item'].join(',')

/**
 * 全站水波：在 document 上统一代理 pointerdown，不需要给每个按钮加指令。
 * 颜色取 `currentColor`（蓝底按钮是白色波纹、白底按钮是蓝色波纹），
 * 560ms 后自动移除，同时摘掉临时加的 overflow:hidden。
 */
export function setupGlobalRipple(): void {
  if (typeof document === 'undefined') {
    return
  }
  document.addEventListener(
    'pointerdown',
    (event) => {
      if (reducedMotion() || !(event.target instanceof Element)) {
        return
      }
      const el = event.target.closest<HTMLElement>(RIPPLE_SELECTOR)
      if (el === null) {
        return
      }
      if (el instanceof HTMLButtonElement && el.disabled) {
        return
      }
      if (typeof el.animate !== 'function') {
        return
      }
      const rect = el.getBoundingClientRect()
      if (rect.width === 0 || rect.height === 0) {
        return
      }
      // 半径取"点击点到最远角的距离"，保证能铺满按钮；线性扩散才看得见波前。
      const dx = Math.max(event.clientX - rect.left, rect.left + rect.width - event.clientX)
      const dy = Math.max(event.clientY - rect.top, rect.top + rect.height - event.clientY)
      const size = Math.hypot(dx, dy) * 2
      const dot = document.createElement('span')
      dot.className = 'st-ripple'
      dot.style.width = `${size}px`
      dot.style.height = `${size}px`
      dot.style.left = `${event.clientX - rect.left - size / 2}px`
      dot.style.top = `${event.clientY - rect.top - size / 2}px`

      el.classList.add('is-rippling')
      el.appendChild(dot)
      // 线性扩散（看得见边界扫过），最后 35% 才淡出。
      const animation = dot.animate(
        [
          { transform: 'scale(0)', opacity: 0.38 },
          { transform: 'scale(0.85)', opacity: 0.3, offset: 0.65 },
          { transform: 'scale(1)', opacity: 0, offset: 1 }
        ],
        { duration: 520, easing: 'linear', fill: 'forwards' }
      )
      const cleanup = (): void => {
        dot.remove()
        if (el.querySelectorAll('.st-ripple').length === 0) {
          el.classList.remove('is-rippling')
        }
      }
      animation.onfinish = cleanup
      window.setTimeout(cleanup, 700)
    },
    { passive: true }
  )
}

export function registerMotionDirectives(app: App): void {
  app.directive('reveal', vReveal)
  app.directive('tilt', vTilt)
  app.directive('magnetic', vMagnetic)
}
