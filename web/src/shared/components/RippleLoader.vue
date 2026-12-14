<script setup lang="ts">
/**
 * 按钮内的"水波纹"加载态：三个同心圆依次扩散，替换转圈 spinner。
 * 颜色取 currentColor（蓝底按钮上是白波纹，白底按钮上是蓝波纹）。
 */
</script>

<template>
  <span class="ripple-loader" aria-hidden="true">
    <i></i><i></i><i></i>
  </span>
</template>

<style scoped>
.ripple-loader {
  position: relative;
  display: inline-block;
  flex: none;
  width: 18px;
  height: 18px;
}

.ripple-loader i {
  position: absolute;
  inset: 0;
  border: 2px solid currentcolor;
  border-radius: 50%;
  opacity: 0;
  animation: ripple-pulse 1.4s cubic-bezier(0.2, 0, 0, 1) infinite;
}

.ripple-loader i:nth-child(2) {
  animation-delay: 0.45s;
}

.ripple-loader i:nth-child(3) {
  animation-delay: 0.9s;
}

@keyframes ripple-pulse {
  0% {
    opacity: 0.85;
    transform: scale(0.35);
  }
  70% {
    opacity: 0;
  }
  100% {
    opacity: 0;
    transform: scale(1);
  }
}

@media (prefers-reduced-motion: reduce) {
  .ripple-loader i {
    opacity: 0.6;
    animation: none;
    transform: scale(0.8);
  }
  .ripple-loader i:nth-child(2),
  .ripple-loader i:nth-child(3) {
    display: none;
  }
}
</style>
