<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toastError, toastInfo } from '@/utils/toast'
import { useAuthStore } from '@/stores/auth'
import { teacherPages } from '@/teacher/routes'
import AppIcon from '@/shared/components/AppIcon.vue'
import type { RemixIconName } from '@/shared/icons/remix'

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
const teacherName = computed(() => auth.principal?.displayName ?? '教师')
const className = computed(() => auth.principal?.className ?? '')
const teacherInitial = computed(() =>
  teacherName.value === '' ? '师' : teacherName.value.slice(0, 1)
)

async function onLogout(): Promise<void> {
  if (loggingOut.value) {
    return
  }
  loggingOut.value = true
  try {
    const result = await auth.logout()
    if (!result.ok) {
      toastError(result.error?.message ?? '操作失败，请稍后重试')
      return
    }
    void router.replace('/login')
  } finally {
    loggingOut.value = false
  }
}

function toggleFullscreen(): void {
  const doc = document
  if (doc.fullscreenElement !== null) {
    void doc.exitFullscreen?.()
    return
  }
  void doc.documentElement.requestFullscreen?.().catch(() => {
    toastInfo('当前浏览器不支持全屏')
  })
}

</script>

<template>
  <div class="tch-shell">
    <aside class="tch-sidebar">
      <RouterLink class="tch-brand" :to="teacherPages[0].path">
        <span class="tch-brand__mark">学</span>
        <span class="teacher-brand__text">
          <span class="tch-brand__name">ScaffoldTutor</span>
          <span class="tch-brand__sub">教师工作台</span>
        </span>
      </RouterLink>

      <nav class="tch-menu">
        <RouterLink
          v-for="page in teacherPages"
          :key="page.key"
          :to="page.path"
          class="tch-menu__link"
          :class="{ 'tch-menu__link--active': activeKey === page.key }"
        >
          <AppIcon :name="page.icon as RemixIconName" :size="16" class="tch-menu__icon" />
          <span>{{ page.label }}</span>
        </RouterLink>
      </nav>

      <div class="tch-sidebar__foot">
        <van-button
          type="default"
          block
          round
          size="small"
          :loading="loggingOut"
          loading-text="退出中…"
          @click="onLogout"
        >
          退出登录
        </van-button>
      </div>
    </aside>

    <div class="tch-main">
      <header class="tch-header">
        <nav class="tch-crumb" aria-label="位置">
          <span>教师端</span>
          <span class="tch-crumb__sep">/</span>
          <span class="tch-crumb__current">{{ title }}</span>
        </nav>

        <div class="tch-header__right">
          <button
            class="teacher-icon-btn"
            type="button"
            title="全屏"
            aria-label="全屏"
            @click="toggleFullscreen"
          >
            <AppIcon name="fullscreen" :size="18" />
          </button>
          <div class="tch-user">
            <span class="tch-avatar tch-avatar--sm">{{ teacherInitial }}</span>
            <span class="teacher-user__text">
              <span class="teacher-user__name">{{ teacherName }}</span>
              <span class="teacher-user__class">{{ className || '教师账号' }}</span>
            </span>
          </div>
        </div>
      </header>

      <main class="tch-content">
        <slot />
      </main>
    </div>
  </div>
</template>

<style scoped>
.teacher-brand__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.tch-brand {
  text-decoration: none;
}
.tch-menu__link--disabled {
  color: var(--st-text-placeholder);
  cursor: not-allowed;
}
.tch-menu__link--disabled:hover {
  background: transparent;
}
.teacher-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  font-size: 17px;
  color: var(--st-text-secondary);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 4px;
}
.teacher-icon-btn:hover {
  color: var(--st-primary);
  background: var(--st-primary-light);
}
.teacher-user__text {
  display: flex;
  flex-direction: column;
  gap: 1px;
  line-height: 1.2;
}
.teacher-user__name {
  font-size: 13px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.teacher-user__class {
  font-size: 11px;
  color: var(--st-text-secondary);
}
</style>
