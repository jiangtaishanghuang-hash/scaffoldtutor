<script setup lang="ts">
import { computed } from 'vue'
import { navItems } from '@/router'
import { useNavStore } from '@/stores/nav'
import type { RouteKey } from '@/types'
import AppIcon from '@/shared/components/AppIcon.vue'
import type { RemixIconName } from '@/shared/icons/remix'

const emit = defineEmits<{ (e: 'navigate', key: RouteKey): void }>()

const navStore = useNavStore()
const activeKey = computed(() => navStore.activeKey)
const iconName = (name: string) => name as RemixIconName
</script>

<template>
  <nav class="tabbar">
    <button
      v-for="item in navItems"
      :key="item.key"
      type="button"
      class="tabbar__item"
      :class="{ 'tabbar__item--active': item.key === activeKey }"
      :aria-current="item.key === activeKey ? 'page' : undefined"
      @click="emit('navigate', item.key)"
    >
      <AppIcon :name="iconName(item.icon)" class="tabbar__icon" />
      <span class="tabbar__label">{{ item.label }}</span>
    </button>
  </nav>
</template>

<style scoped>
.tabbar {
  flex: none;
  display: flex;
  height: 56px;
  padding-bottom: env(safe-area-inset-bottom);
  background: var(--st-bg-card);
  border-top: 1px solid var(--st-border-lighter);
}
.tabbar__item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--st-text-secondary);
  font-family: inherit;
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
  transition: color var(--st-duration-fast) var(--st-ease-standard);
}
.tabbar__item--active {
  color: var(--st-primary);
  font-weight: 500;
}
.tabbar__icon {
  font-size: 21px;
  transition: transform var(--st-duration-base) var(--st-ease-decelerate);
}
/* 切页签时图标轻微上移放大：给"当前在哪个 tab"一个可感知的落点。 */
.tabbar__item--active .tabbar__icon {
  transform: translateY(-2px) scale(1.08);
}
.tabbar__label {
  display: block;
}
</style>
