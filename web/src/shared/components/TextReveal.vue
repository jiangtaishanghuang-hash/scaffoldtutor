<script setup lang="ts">
import { computed } from 'vue'

/**
 * 逐字出场（title / 评价正文这类短文本用）。
 * - 只做一次，不循环，不阻塞阅读；
 * - 超过 140 字直接整段渲染，避免几百个 span 拖慢页面；
 * - 屏幕阅读器读 aria-label 的完整文本，不读碎片。
 */
const props = withDefaults(
  defineProps<{ text: string; step?: number; delay?: number }>(),
  { step: 18, delay: 0 }
)

const chars = computed(() => Array.from(props.text))
const animated = computed(() => chars.value.length > 0 && chars.value.length <= 140)
</script>

<template>
  <span class="text-reveal" :aria-label="text">
    <template v-if="animated">
      <span
        v-for="(char, index) in chars"
        :key="index"
        class="text-reveal__ch"
        aria-hidden="true"
        :style="{ animationDelay: `${delay + index * step}ms` }"
        >{{ char === ' ' ? '&nbsp;' : char }}</span
      >
    </template>
    <template v-else>{{ text }}</template>
  </span>
</template>

<style scoped>
.text-reveal {
  display: inline;
}

.text-reveal__ch {
  display: inline-block;
  animation: char-in 420ms cubic-bezier(0.16, 1, 0.3, 1) both;
}

@keyframes char-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (prefers-reduced-motion: reduce) {
  .text-reveal__ch {
    animation: none;
  }
}
</style>
