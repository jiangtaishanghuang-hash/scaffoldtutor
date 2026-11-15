<script setup lang="ts">
import { computed } from 'vue'
import { navItems } from '@/router'
import { useNavStore } from '@/stores/nav'
import type { RouteKey } from '@/types'

const emit = defineEmits<{ (e: 'navigate', key: RouteKey): void }>()

const navStore = useNavStore()
const activeKey = computed(() => navStore.activeKey)
</script>

<template>
  <nav class="tabbar">
    <button
      v-for="item in navItems"
      :key="item.key"
      type="button"
      class="tabbar__item"
      :class="{ 'tabbar__item--active': item.key === activeKey }"
      @click="emit('navigate', item.key)"
    >
      <van-icon :name="item.icon" class="tabbar__icon" />
      <span class="tabbar__label">{{ item.label }}</span>
    </button>
  </nav>
</template>

<style scoped>
.tabbar {
  flex: none;
  display: flex;
  padding-bottom: env(safe-area-inset-bottom);
  background: #fff;
  border-top: 1px solid #ebedf0;
}
.tabbar__item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 6px 0;
  border: none;
  background: transparent;
  color: #646566;
  font-size: 12px;
}
.tabbar__item--active {
  color: #1989fa;
}
.tabbar__icon {
  font-size: 20px;
}
</style>