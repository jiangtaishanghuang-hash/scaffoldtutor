<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import { fetchClassStudents, fetchClasses, type ClassStudent, type ClassSummary } from '@/api/classes'
import {
  fetchHeatmap,
  fetchHeatmapDrilldown,
  type HeatmapNodeSummary,
  type HeatmapStudentSummary
} from '@/api/evaluations'
import { buildLoginRedirect } from '@/auth/redirect'
import { useAuthStore } from '@/stores/auth'
import ClassReportPanel from '@/teacher/components/ClassReportPanel.vue'
import ClassMatrixPanel from '@/teacher/components/ClassMatrixPanel.vue'

type Status = 'loading' | 'ready' | 'empty' | 'error'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const status = ref<Status>('loading')
const classes = ref<ClassSummary[]>([])
const errorMessage = ref('')
const roster = ref<Record<string, ClassStudent[]>>({})
const rosterFailed = ref<Record<string, boolean>>({})

const heatNodes = ref<Record<string, HeatmapNodeSummary[]>>({})
const heatTotals = ref<Record<string, number>>({})
const heatFailed = ref<Record<string, boolean>>({})
const drill = ref<{
  classId: string
  nodeRef: string
  loading: boolean
  students: HeatmapStudentSummary[]
} | null>(null)

const selfClassName = computed(() => auth.principal?.className ?? '')

const placeholders = [{ key: 'materials', title: '课程资料', owner: 'T19' }]

function onPlaceholder(): void {
  showToast('功能开发中，敬请期待')
}

async function loadHeatmap(classId: string): Promise<void> {
  const result = await fetchHeatmap(classId)
  if (!result.ok) {
    heatFailed.value = { ...heatFailed.value, [classId]: true }
    return
  }
  heatNodes.value = { ...heatNodes.value, [classId]: result.data?.nodes ?? [] }
  heatTotals.value = {
    ...heatTotals.value,
    [classId]: result.data?.totalStudents ?? 0
  }
}

async function onNodeClick(classId: string, nodeRef: string): Promise<void> {
  drill.value = { classId, nodeRef, loading: true, students: [] }
  const result = await fetchHeatmapDrilldown(classId, nodeRef)
  if (!result.ok) {
    showToast(result.error?.message ?? '下钻失败')
    drill.value = null
    return
  }
  drill.value = {
    classId,
    nodeRef,
    loading: false,
    students: result.data ?? []
  }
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
    await Promise.all([
      ...rows.map((item) => loadRoster(item.classId)),
      ...rows.map((item) => loadHeatmap(item.classId))
    ])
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
        <div class="classes__heat">
          <div class="classes__heat-head">
            <h3 class="classes__heat-title">认知热力图</h3>
            <span class="classes__heat-meta">
              {{ heatTotals[item.classId] ?? 0 }} 名学生 · 热度 =
              （提示 + 已开始未完成）/（学生 + 提示）
            </span>
          </div>
          <p v-if="heatFailed[item.classId]" class="classes__heat-note">
            热力图加载失败
          </p>
          <p
            v-else-if="(heatNodes[item.classId] ?? []).length === 0"
            class="classes__heat-note"
          >
            暂无执行数据
          </p>
          <ul v-else class="classes__heat-list">
            <li
              v-for="node in heatNodes[item.classId]"
              :key="node.nodeRef"
              class="classes__heat-item"
            >
              <button
                type="button"
                class="classes__heat-row"
                @click="onNodeClick(item.classId, node.nodeRef)"
              >
                <span class="classes__heat-name">{{ node.title }}</span>
                <span class="classes__heat-bar">
                  <span
                    class="classes__heat-fill"
                    :style="{ width: `${node.heat}%` }"
                  />
                </span>
                <span class="classes__heat-value">{{ node.heat }}</span>
                <span class="classes__heat-count">
                  {{ node.doneCount }}/{{ node.studentCount }} 完成 ·
                  提示 {{ node.hintCount }}
                </span>
                <span
                  v-if="node.medianMinutes !== null"
                  class="classes__heat-minutes"
                >
                  中位 {{ node.medianMinutes }} 分钟
                </span>
              </button>
            </li>
          </ul>
          <div
            v-if="drill && drill.classId === item.classId"
            class="classes__drill"
          >
            <p class="classes__drill-title">
              {{ drill.nodeRef }} 下钻
              <button type="button" class="classes__drill-close" @click="drill = null">
                关闭
              </button>
            </p>
            <p v-if="drill.loading" class="classes__drill-note">加载中…</p>
            <p v-else-if="drill.students.length === 0" class="classes__drill-note">
              该节点暂无学习记录
            </p>
            <ul v-else class="classes__drill-list">
              <li
                v-for="student in drill.students"
                :key="student.studentId"
                class="classes__drill-item"
              >
                <span>{{ student.displayName }}</span>
                <span class="classes__drill-meta">
                  {{ student.status }} · 提示 {{ student.hintCount }} 次
                  <template v-if="student.minutes !== null">
                    · 停留 {{ student.minutes }} 分钟
                  </template>
                </span>
              </li>
            </ul>
          </div>
        </div>
        <ClassReportPanel :class-id="item.classId" />
        <ClassMatrixPanel :class-id="item.classId" />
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
.classes__heat {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 14px;
  border-top: 1px solid #f2f3f5;
}
.classes__heat-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: baseline;
  justify-content: space-between;
}
.classes__heat-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #323233;
}
.classes__heat-meta {
  font-size: 12px;
  color: #969799;
}
.classes__heat-note {
  margin: 0;
  font-size: 12px;
  color: #969799;
}
.classes__heat-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.classes__heat-row {
  display: grid;
  grid-template-columns: minmax(72px, 1fr) 96px 32px auto;
  gap: 8px;
  align-items: center;
  width: 100%;
  padding: 6px 8px;
  font: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
  background: #fafbfc;
  border: 1px solid transparent;
  border-radius: 6px;
}
.classes__heat-row:hover {
  border-color: #1989fa;
}
.classes__heat-name {
  overflow: hidden;
  color: #323233;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.classes__heat-bar {
  display: block;
  height: 6px;
  overflow: hidden;
  background: #ebedf0;
  border-radius: 3px;
}
.classes__heat-fill {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #ffd666, #ff7a45);
  border-radius: 3px;
}
.classes__heat-value {
  font-weight: 600;
  color: #323233;
  text-align: right;
}
.classes__heat-count {
  color: #969799;
  white-space: nowrap;
}
.classes__heat-minutes {
  color: #576b95;
  white-space: nowrap;
}
.classes__drill {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  background: #f7f8fa;
  border-radius: 6px;
}
.classes__drill-title {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  color: #323233;
}
.classes__drill-close {
  padding: 0;
  font: inherit;
  color: #1989fa;
  cursor: pointer;
  background: none;
  border: 0;
}
.classes__drill-note {
  margin: 0;
  font-size: 12px;
  color: #969799;
}
.classes__drill-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.classes__drill-item {
  display: flex;
  gap: 8px;
  justify-content: space-between;
  font-size: 12px;
  color: #323233;
}
.classes__drill-meta {
  color: #969799;
}
</style>