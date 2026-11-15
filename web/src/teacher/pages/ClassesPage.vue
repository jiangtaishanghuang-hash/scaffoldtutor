<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import { fetchClassStudents, fetchClasses, type ClassStudent, type ClassSummary } from '@/api/classes'
import { buildLoginRedirect } from '@/auth/redirect'
import { useAuthStore } from '@/stores/auth'

type Status = 'loading' | 'ready' | 'empty' | 'error'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const status = ref<Status>('loading')
const classes = ref<ClassSummary[]>([])
const errorMessage = ref('')
const roster = ref<Record<string, ClassStudent[]>>({})
const rosterFailed = ref<Record<string, boolean>>({})

const selfClassName = computed(() => auth.principal?.className ?? '')

const placeholders = [
  { key: 'heatmap', title: '学情热力图', owner: 'T22' },
  { key: 'materials', title: '课程资料', owner: 'T19' }
]

function onPlaceholder(): void {
  showToast('功能开发中，敬请期待')
}

async function loadRoster(classId: string): Promise<void> {
  const result = await fetchClassStudents(classId)
  if (result.ok) {
    roster.value = { ...roster.value, [classId]: result.data ?? [] }
    return
  }
  rosterFailed.value = { ...rosterFailed.value, [classId]: true }
}

async function load(): Promise<void> {
  status.value = 'loading'
  errorMessage.value = ''
  roster.value = {}
  rosterFailed.value = {}

  const result = await fetchClasses()

  if (result.ok) {
    const rows = result.data ?? []
    classes.value = rows
    status.value = rows.length === 0 ? 'empty' : 'ready'
    await Promise.all(rows.map((item) => loadRoster(item.classId)))
    return
  }

  if (result.status === 401) {
    auth.clear()
    void router.replace(buildLoginRedirect(route.fullPath))
    return
  }

  if (result.status === 403) {
    errorMessage.value = '无权执行该操作'
  } else if (result.status === 404) {
    errorMessage.value = '未找到相关班级'
  } else {
    errorMessage.value = result.error?.message ?? '操作失败，请稍后重试'
  }
  status.value = 'error'
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="classes">
    <div v-if="status === 'loading'" class="classes__state">
      正在加载班级…
    </div>
    <div v-else-if="status === 'error'" class="classes__state">
      <p class="classes__error">{{ errorMessage }}</p>
      <van-button type="primary" round @click="load">重试</van-button>
    </div>
    <div v-else-if="status === 'empty'" class="classes__state">
      <p class="classes__empty">暂无负责班级</p>
    </div>
    <div v-else class="classes__list">
      <article
        v-for="item in classes"
        :key="item.classId"
        class="classes__card"
      >
        <div class="classes__card-head">
          <h2 class="classes__card-title">{{ item.name }}</h2>
          <span
            v-if="item.name === selfClassName"
            class="classes__badge"
          >
            本班
          </span>
        </div>
        <div class="classes__roster">
          <p v-if="rosterFailed[item.classId]" class="classes__roster-note">
            名册加载失败
          </p>
          <p
            v-else-if="(roster[item.classId] ?? []).length === 0"
            class="classes__roster-note"
          >
            暂无学生
          </p>
          <ul v-else class="classes__roster-list">
            <li
              v-for="student in roster[item.classId]"
              :key="student.userId"
              class="classes__roster-item"
            >
              <span class="classes__roster-name">{{ student.displayName }}</span>
              <span class="classes__roster-id">{{ student.username }}</span>
            </li>
          </ul>
        </div>
      </article>
    </div>

    <div class="classes__placeholders">
      <button
        v-for="entry in placeholders"
        :key="entry.key"
        type="button"
        class="classes__placeholder"
        @click="onPlaceholder"
      >
        <span class="classes__placeholder-title">{{ entry.title }}</span>
        <span class="classes__placeholder-note">
          {{ entry.owner }} · 待后续任务实现
        </span>
      </button>
    </div>
  </section>
</template>

<style scoped>
.classes {
  display: flex;
  flex-direction: column;
  gap: 24px;
}
.classes__state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  min-height: 200px;
  font-size: 14px;
  color: #969799;
}
.classes__error {
  margin: 0;
  color: #ee0a24;
}
.classes__empty {
  margin: 0;
}
.classes__list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 16px;
}
.classes__card {
  padding: 20px;
  background: #fff;
  border: 1px solid #ebedf0;
  border-radius: 8px;
}
.classes__card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.classes__card-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #323233;
}
.classes__badge {
  flex: none;
  padding: 2px 8px;
  font-size: 12px;
  color: #1989fa;
  background: #ecf5ff;
  border-radius: 10px;
}
.classes__roster {
  margin-top: 12px;
}
.classes__roster-note {
  margin: 0;
  font-size: 13px;
  color: #969799;
}
.classes__roster-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.classes__roster-item {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
}
.classes__roster-name {
  color: #323233;
}
.classes__roster-id {
  color: #c8c9cc;
}
.classes__placeholders {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 16px;
}
.classes__placeholder {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 20px;
  font: inherit;
  text-align: left;
  cursor: pointer;
  background: #fff;
  border: 1px dashed #dcdee0;
  border-radius: 8px;
}
.classes__placeholder:hover {
  border-color: #1989fa;
}
.classes__placeholder-title {
  font-size: 14px;
  font-weight: 600;
  color: #323233;
}
.classes__placeholder-note {
  font-size: 12px;
  color: #969799;
}
</style>