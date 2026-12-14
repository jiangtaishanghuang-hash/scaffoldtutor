import { defineStore } from 'pinia'
import { ref } from 'vue'

export type CelebrationTone = 'step' | 'finish' | 'submit'

/**
 * 庆祝动效的开关（大拇指 / 全部完成）。
 * 用 store 而不是事件总线：任何组件都能 `celebrate()`，
 * 由 AppShell 里唯一的 <CelebrationOverlay> 负责画，不会叠多层。
 */
export const useCelebrationStore = defineStore('celebration', () => {
  const visible = ref(false)
  const title = ref('太棒了！')
  const detail = ref('')
  const tone = ref<CelebrationTone>('step')

  let timer: number | undefined

  function celebrate(payload: {
    title?: string
    detail?: string
    tone?: CelebrationTone
  } = {}): void {
    title.value = payload.title ?? '太棒了！'
    detail.value = payload.detail ?? ''
    tone.value = payload.tone ?? 'step'
    visible.value = true
    if (timer !== undefined) {
      window.clearTimeout(timer)
    }
    timer = window.setTimeout(() => {
      visible.value = false
      timer = undefined
    }, 1500)
  }

  return { visible, title, detail, tone, celebrate }
})
