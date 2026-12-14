<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import TabbarNav from '@/shared/components/TabbarNav.vue'
import CelebrationOverlay from '@/shared/components/CelebrationOverlay.vue'
import { pageMetas } from '@/router'
import type { RouteKey } from '@/types'

const props = defineProps<{ title: string }>()

const route = useRoute()
const router = useRouter()

// 学生端首页 / 学习 / 我的 / 回合页各自绘制专属头部（问候、蓝色头图、返回栏），
// 路由 meta.header === false 时 AppShell 不再叠加白底 44px 标题栏。
const showHeader = computed(() => route.meta.header !== false)
const showTabbar = computed(() => route.meta.tabbar !== false)

function onNavigate(key: RouteKey): void {
  const target = pageMetas.find((meta) => meta.key === key)
  if (target) {
    void router.push(target.path)
  }
}
</script>

<template>
  <div class="app-shell">
    <header v-if="showHeader" class="app-shell__header">
      <span class="app-shell__title">{{ props.title }}</span>
    </header>
    <main class="app-shell__content">
      <slot />
    </main>
    <TabbarNav v-if="showTabbar" @navigate="onNavigate" />
    <CelebrationOverlay />
  </div>
</template>

<style scoped>
.app-shell {
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
  background: var(--st-bg-page);
}
.app-shell__header {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: content-box;
  height: 44px;
  padding-top: env(safe-area-inset-top);
  background: var(--st-bg-card);
  border-bottom: 1px solid var(--st-border-lighter);
}
.app-shell__title {
  font-size: 16px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.app-shell__content {
  flex: 1 1 auto;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}
</style>
