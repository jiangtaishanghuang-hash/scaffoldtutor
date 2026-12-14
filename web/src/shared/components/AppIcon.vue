<script setup lang="ts">
import { computed } from 'vue'
import { REMIX_ICONS, type RemixIconName } from '@/shared/icons/remix'

const props = withDefaults(
  defineProps<{
    name: RemixIconName
    /** 无障碍标签；装饰性图标留空，读屏忽略 */
    label?: string
    /** 覆盖图标尺寸；不传则继承父级 font-size（1em） */
    size?: number | string
  }>(),
  { label: '', size: undefined }
)

const body = computed(() => REMIX_ICONS[props.name] ?? '')
const iconStyle = computed(() => {
  if (props.size === undefined) return undefined
  return { fontSize: typeof props.size === 'number' ? `${props.size}px` : props.size }
})
</script>

<template>
  <svg
    class="app-icon"
    width="1em"
    height="1em"
    viewBox="0 0 24 24"
    fill="none"
    :style="iconStyle"
    :aria-hidden="label ? undefined : 'true'"
    :aria-label="label || undefined"
    :role="label ? 'img' : undefined"
  >
    <g v-html="body" />
  </svg>
</template>

<style scoped>
.app-icon {
  display: inline-block;
  flex: none;
  vertical-align: -0.125em;
  overflow: visible;
}
</style>
