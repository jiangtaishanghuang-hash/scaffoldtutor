<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

/**
 * 统计数字滚动：只负责"显示值"，数据仍来自父组件传入的真实 API 结果。
 * 规则（docs/UI-MOTION-GUIDE.md §2）：
 * - 只在值变化时滚动，不伪造数据、不四舍五入掉小数；
 * - 系统开启"减少动态效果"时直接显示终值；
 * - 时长上限 320ms，不做弹簧/回弹。
 */
const props = withDefaults(
  defineProps<{
    value: number
    duration?: number
    /** 数字前的固定符号，如 "+"；不参与滚动。 */
    prefix?: string
    /** 数字后的固定单位，如 "%"；不参与滚动。 */
    suffix?: string
  }>(),
  { duration: 320, prefix: '', suffix: '' }
)

const display = ref(props.value)
let frame = 0

function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    (document.documentElement.dataset.motion === 'off' ||
      (typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches))
  )
}

function animate(from: number, to: number): void {
  if (typeof window === 'undefined' || typeof window.requestAnimationFrame !== 'function') {
    display.value = to
    return
  }
  if (frame !== 0) {
    window.cancelAnimationFrame(frame)
    frame = 0
  }
  if (from === to || prefersReducedMotion() || props.duration <= 0) {
    display.value = to
    return
  }
  const distance = to - from
  const start = window.performance.now()
  const step = (now: number): void => {
    const progress = Math.min(1, (now - start) / props.duration)
    // easeOutCubic：起步快、收尾稳，避免数字"冲过头"。
    const eased = 1 - Math.pow(1 - progress, 3)
    display.value = Math.round(from + distance * eased)
    if (progress < 1) {
      frame = window.requestAnimationFrame(step)
    } else {
      display.value = to
      frame = 0
    }
  }
  frame = window.requestAnimationFrame(step)
}

onMounted(() => {
  // 首次挂载从 0 滚到真实值；值本来就是 0 时不动。
  animate(0, props.value)
})

watch(
  () => props.value,
  (to) => {
    animate(display.value, to)
  }
)

onBeforeUnmount(() => {
  if (frame !== 0) {
    window.cancelAnimationFrame(frame)
    frame = 0
  }
})
</script>

<template>
  <span class="count-up st-num">{{ prefix }}{{ display }}{{ suffix }}</span>
</template>

<style scoped>
.count-up {
  display: inline-block;
  font-variant-numeric: tabular-nums;
}
</style>
