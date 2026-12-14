<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toastInfo } from '@/utils/toast'
import { useAuthStore } from '@/stores/auth'
import { buildLoginRedirect } from '@/auth/redirect'
import {
  resolveTeacherPage,
  TEACHER_DEFAULT_PATH,
  type TeacherPageMeta
} from '@/teacher/routes'
import TeacherShell from '@/teacher/layout/TeacherShell.vue'
import TeacherNotFoundPage from '@/teacher/pages/TeacherNotFoundPage.vue'

type Status = 'checking' | 'ready' | 'redirecting' | 'error'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const status = ref<Status>('checking')
const errorMessage = ref('')

function pathSegments(): string[] {
  const raw = route.params.pathMatch
  if (Array.isArray(raw)) {
    return raw
  }
  if (typeof raw === 'string' && raw !== '') {
    return raw.split('/')
  }
  return []
}

const currentPage = computed<TeacherPageMeta | null>(() =>
  resolveTeacherPage(pathSegments())
)
const pageComponent = computed(() => currentPage.value?.component ?? null)

function normalizePath(): void {
  const segments = pathSegments()
  if (
    segments.length === 0 ||
    (segments.length === 1 && segments[0] === '')
  ) {
    void router.replace(TEACHER_DEFAULT_PATH)
  }
}

async function confirm(): Promise<void> {
  status.value = 'checking'
  errorMessage.value = ''

  const cached = auth.principal
  const result =
    cached !== null
      ? { ok: true as const, status: 200, data: cached }
      : await auth.loadPrincipal()

  if (result.ok && result.data) {
    if (result.data.role === 'teacher') {
      status.value = 'ready'
      normalizePath()
      return
    }
    status.value = 'redirecting'
    toastInfo('教师端仅限教师访问')
    void router.replace('/task-board')
    return
  }

  if (result.status === 401) {
    status.value = 'redirecting'
    auth.clear()
    void router.replace(buildLoginRedirect(route.fullPath))
    return
  }

  status.value = 'error'
  errorMessage.value =
    result.error?.message ?? '操作失败，请稍后重试'
}

onMounted(() => {
  void confirm()
})
</script>

<template>
  <div class="teacher-entry">
    <div v-if="status === 'checking'" class="teacher-entry__state">
      正在确认身份…
    </div>
    <div v-else-if="status === 'redirecting'" class="teacher-entry__state">
      正在跳转…
    </div>
    <div v-else-if="status === 'error'" class="teacher-entry__state">
      <p class="teacher-entry__error">{{ errorMessage }}</p>
      <van-button type="primary" round @click="confirm">重试</van-button>
    </div>
    <TeacherShell v-else>
      <!-- 教师端页面切换：内容淡入上移 8px，离开淡出；侧栏与顶栏保持不动。 -->
      <Transition name="tch-page" mode="out-in">
        <component
          :is="pageComponent"
          v-if="pageComponent"
          :key="currentPage?.key"
        />
        <TeacherNotFoundPage v-else />
      </Transition>
    </TeacherShell>
  </div>
</template>

<style scoped>
.teacher-entry {
  height: 100vh;
  height: 100dvh;
}
.teacher-entry__state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  height: 100vh;
  height: 100dvh;
  font-size: 14px;
  color: #969799;
}
.teacher-entry__error {
  margin: 0;
  color: var(--st-danger);
}
</style>