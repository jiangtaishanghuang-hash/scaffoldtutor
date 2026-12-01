<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import { useAuthStore } from '@/stores/auth'
import { teacherPages } from '@/teacher/routes'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const loggingOut = ref(false)

const activeKey = computed(
  () => teacherPages.find((page) => page.path === route.path)?.key ?? null
)
const title = computed(
  () =>
    teacherPages.find((page) => page.path === route.path)?.label ??
    '页面不存在'
)
const teacherName = computed(() => auth.principal?.displayName ?? '')
const className = computed(() => auth.principal?.className ?? '')

async function onLogout(): Promise<void> {
  if (loggingOut.value) {
    return
  }
  loggingOut.value = true
  try {
    const result = await auth.logout()
    if (!result.ok) {
      showToast(result.error?.message ?? '操作失败，请稍后重试')
      return
    }
    void router.replace('/login')
  } finally {
    loggingOut.value = false
  }
}
</script>

<template>
  <div class="teacher-shell">
    <aside class="teacher-shell__side">
      <div class="teacher-shell__brand">教师端</div>
      <div class="teacher-shell__identity">
        <p class="teacher-shell__name">{{ teacherName }}</p>
        <p class="teacher-shell__class">{{ className }}</p>
      </div>
      <nav class="teacher-shell__nav">
        <RouterLink
          v-for="page in teacherPages"
          :key="page.key"
          :to="page.path"
          class="teacher-shell__link"
          :class="{
            'teacher-shell__link--active': activeKey === page.key
          }"
        >
          {{ page.label }}
        </RouterLink>
      </nav>
      <van-button
        class="teacher-shell__logout"
        type="default"
        block
        round
        :loading="loggingOut"
        loading-text="退出中…"
        @click="onLogout"
      >
        退出登录
      </van-button>
    </aside>
    <main class="teacher-shell__main">
      <header class="teacher-shell__header">
        <h1 class="teacher-shell__title">{{ title }}</h1>
      </header>
      <div class="teacher-shell__content">
        <slot />
      </div>
    </main>
  </div>
</template>

<style scoped>
.teacher-shell {
  display: flex;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: #f7f8fa;
}
.teacher-shell__side {
  display: flex;
  flex: 0 0 240px;
  flex-direction: column;
  box-sizing: border-box;
  padding: 24px 20px;
  overflow: hidden;
  background: #fff;
  border-right: 1px solid #ebedf0;
}
.teacher-shell__brand {
  font-size: 16px;
  font-weight: 600;
  color: #1989fa;
}
.teacher-shell__identity {
  margin-top: 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid #ebedf0;
}
.teacher-shell__name {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: #323233;
}
.teacher-shell__class {
  margin: 6px 0 0;
  font-size: 13px;
  color: #969799;
}
.teacher-shell__nav {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 8px;
  margin-top: 20px;
}
.teacher-shell__link {
  padding: 10px 12px;
  font-size: 14px;
  color: #323233;
  text-decoration: none;
  border-radius: 8px;
}
.teacher-shell__link:hover {
  background: #f7f8fa;
}
.teacher-shell__link--active {
  color: #1989fa;
  background: #ecf5ff;
}
.teacher-shell__logout {
  flex: none;
  margin-top: 16px;
}
.teacher-shell__main {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
}
.teacher-shell__header {
  flex: none;
  padding: 20px 32px 16px;
  background: #fff;
  border-bottom: 1px solid #ebedf0;
}
.teacher-shell__title {
  width: 100%;
  max-width: calc(var(--st-content-max) - 64px);
  margin: 0 auto;
  font-size: 20px;
  font-weight: 600;
  color: #323233;
}
.teacher-shell__content {
  flex: 1 1 auto;
  box-sizing: border-box;
  width: 100%;
  max-width: var(--st-content-max);
  margin: 0 auto;
  padding: 24px 32px;
  overflow-y: auto;
}
</style>