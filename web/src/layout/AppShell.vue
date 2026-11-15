<script setup lang="ts">
import { useRouter } from 'vue-router'
import TabbarNav from '@/shared/components/TabbarNav.vue'
import { pageMetas } from '@/router'
import type { RouteKey } from '@/types'

defineProps<{ title: string }>()

const router = useRouter()

function onNavigate(key: RouteKey): void {
  const target = pageMetas.find((meta) => meta.key === key)
  if (target) {
    void router.push(target.path)
  }
}
</script>

<template>
  <div class="app-shell">
    <header class="app-shell__header">
      <span class="app-shell__title">{{ title }}</span>
    </header>
    <main class="app-shell__content">
      <slot />
    </main>
    <TabbarNav @navigate="onNavigate" />
  </div>
</template>

<style scoped>
.app-shell {
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
  background: #f7f8fa;
}
.app-shell__header {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: content-box;
  height: 44px;
  padding-top: env(safe-area-inset-top);
  background: #fff;
  border-bottom: 1px solid #ebedf0;
}
.app-shell__title {
  font-size: 16px;
  font-weight: 600;
  color: #323233;
}
.app-shell__content {
  flex: 1 1 auto;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}
</style>