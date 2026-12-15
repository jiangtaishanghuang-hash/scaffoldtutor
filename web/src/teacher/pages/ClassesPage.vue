<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toastError, toastInfo } from '@/utils/toast'
import {
  fetchClassStudents,
  fetchClasses,
  type ClassStudent,
  type ClassSummary
} from '@/api/classes'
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
import { fetchInterventionAi, type InterventionAi } from '@/api/teacherCopilot'
import EmptyArt from '@/shared/components/EmptyArt.vue'
import CountUp from '@/shared/components/CountUp.vue'

type Status = 'loading' | 'ready' | 'empty' | 'error'
type DrawerTab = 'roster' | 'heat' | 'report' | 'matrix'

function formatMinutes(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—'
  const rounded = Math.round(value * 10) / 10
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1)
}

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

const filterName = ref('')
const filterState = ref<'all' | 'active' | 'empty'>('all')
const page = ref(1)
const PAGE_SIZE = 8

const drawerClass = ref<ClassSummary | null>(null)
const drawerTab = ref<DrawerTab>('roster')
const intervention = ref<InterventionAi | null>(null)
const interventionLoading = ref(false)
const interventionError = ref('')

const selfClassName = computed(() => auth.principal?.className ?? '')
const teacherName = computed(() => auth.principal?.displayName ?? '')
const teacherInitial = computed(() => teacherName.value.slice(0, 1) || '师')

const studentTotal = computed(() =>
  Object.values(roster.value).reduce((sum, rows) => sum + rows.length, 0)
)
const averageSize = computed(() =>
  classes.value.length === 0 ? 0 : Math.round(studentTotal.value / classes.value.length)
)

const filteredClasses = computed(() => {
  const keyword = filterName.value.trim()
  return classes.value.filter((item) => {
    if (keyword !== '' && !item.name.includes(keyword)) {
      return false
    }
    const size = (roster.value[item.classId] ?? []).length
    if (filterState.value === 'active' && size === 0) {
      return false
    }
    if (filterState.value === 'empty' && size > 0) {
      return false
    }
    return true
  })
})

const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredClasses.value.length / PAGE_SIZE))
)

const pagedClasses = computed(() => {
  const start = (page.value - 1) * PAGE_SIZE
  return filteredClasses.value.slice(start, start + PAGE_SIZE)
})

const pageNumbers = computed(() => {
  const pages: number[] = []
  for (let index = 1; index <= totalPages.value; index += 1) {
    pages.push(index)
  }
  return pages
})

watch([filterName, filterState], () => {
  page.value = 1
})

watch(filteredClasses, () => {
  if (page.value > totalPages.value) {
    page.value = totalPages.value
  }
})

function classStateLabel(classId: string): string {
  return (roster.value[classId] ?? []).length > 0 ? '进行中' : '未开始'
}

function resetFilters(): void {
  filterName.value = ''
  filterState.value = 'all'
}

function studentCount(classId: string): number {
  return (roster.value[classId] ?? []).length
}

async function loadHeatmap(classId: string): Promise<void> {
  if (heatNodes.value[classId] !== undefined) {
    return
  }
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
  intervention.value = null
  interventionError.value = ''
  drill.value = { classId, nodeRef, loading: true, students: [] }
  const result = await fetchHeatmapDrilldown(classId, nodeRef)
  if (!result.ok) {
    toastError(result.error?.message ?? '下钻失败')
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

async function openDetail(item: ClassSummary): Promise<void> {
  drawerClass.value = item
  drawerTab.value = 'roster'
  void loadHeatmap(item.classId)
}

function closeDrawer(): void {
  drawerClass.value = null
  drill.value = null
  intervention.value = null
  interventionError.value = ''
}

async function loadIntervention(): Promise<void> {
  if (drill.value === null) return
  interventionLoading.value = true
  interventionError.value = ''
  const result = await fetchInterventionAi(drill.value.classId, drill.value.nodeRef)
  interventionLoading.value = false
  if (!result.ok || !result.data) {
    interventionError.value = 'AI 干预建议生成失败，稍后重试'
    intervention.value = null
    return
  }
  intervention.value = result.data
}

async function load(): Promise<void> {
  status.value = 'loading'
  errorMessage.value = ''
  roster.value = {}
  rosterFailed.value = {}
  heatNodes.value = {}
  heatTotals.value = {}
  heatFailed.value = {}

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
  <div class="tch-stack classes">
    <div class="tch-page-head">
      <div>
        <h2 class="tch-page-head__title">班级管理</h2>
        <p class="tch-page-head__desc">
          负责班级的名册、认知热力与学情报告在这里统一查看。
        </p>
      </div>
      <div class="tch-page-head__actions">
        <button class="tch-btn" type="button" @click="load">刷新数据</button>
      </div>
    </div>

    <section class="tch-card">
      <div class="tch-filter">
        <span class="tch-filter__label">班级名称</span>
        <input
          v-model="filterName"
          class="tch-input tch-input--wide"
          type="text"
          placeholder="输入班级名称搜索"
        />
        <span class="tch-filter__label">状态</span>
        <select v-model="filterState" class="tch-select">
          <option value="all">全部</option>
          <option value="active">有学生</option>
          <option value="empty">暂无学生</option>
        </select>
        <button class="tch-btn tch-btn--primary" type="button" @click="page = 1">
          查询
        </button>
        <button class="tch-btn" type="button" @click="resetFilters">重置</button>
        <span class="tch-filter__grow"></span>
        <span class="tch-card__extra">
          教师 {{ teacherName || '—' }} · 本班 {{ selfClassName || '—' }}
        </span>
      </div>
    </section>

    <section class="tch-stats">
      <article class="tch-stat">
        <p class="tch-stat__label">负责班级</p>
        <p class="tch-stat__value"><CountUp :value="classes.length" /></p>
        <p class="tch-stat__foot">含担任任课教师的班级</p>
      </article>
      <article class="tch-stat">
        <p class="tch-stat__label">学生总数</p>
        <p class="tch-stat__value"><CountUp :value="studentTotal" /></p>
        <p class="tch-stat__foot">名册去重后的人次</p>
      </article>
      <article class="tch-stat">
        <p class="tch-stat__label">平均班额</p>
        <p class="tch-stat__value"><CountUp :value="averageSize" /></p>
        <p class="tch-stat__foot">学生总数 ÷ 班级数</p>
      </article>
      <article class="tch-stat">
        <p class="tch-stat__label">
          <van-icon name="user-circle-o" />
          任课教师
        </p>
        <div class="classes__teacher">
          <span class="tch-avatar">{{ teacherInitial }}</span>
          <span>{{ teacherName || '未登录' }}</span>
        </div>
        <p class="tch-stat__foot">教师端仅限教师访问</p>
      </article>
    </section>

    <div v-if="status === 'loading'" class="classes__skeleton">
      <p class="st-sr-only" role="status">正在加载班级…</p>
      <div class="tch-class-grid" aria-hidden="true">
        <div v-for="index in 4" :key="index" class="tch-class-card">
          <div class="tch-class-card__bar"></div>
          <div class="tch-class-card__body">
            <span class="st-skeleton st-skeleton--line" style="width: 52%"></span>
            <span class="st-skeleton st-skeleton--block"></span>
            <span class="st-skeleton st-skeleton--text" style="width: 70%"></span>
          </div>
        </div>
      </div>
    </div>

    <section v-else-if="status === 'error'" class="tch-card tch-empty">
      <p class="tch-empty__title">加载失败</p>
      <p class="tch-empty__desc">{{ errorMessage }}</p>
      <button class="tch-btn tch-btn--primary" type="button" @click="load">重试</button>
    </section>

    <section v-else-if="status === 'empty'" class="tch-card tch-empty">
      <EmptyArt variant="classes" />
      <p class="tch-empty__title">还没有班级</p>
      <p class="tch-empty__desc">班主任分配班级或由管理员导入名册后，这里会显示班级卡片。</p>
      <button class="tch-btn tch-btn--primary" type="button" @click="toastInfo('功能开发中，敬请期待')">
        新建班级
      </button>
    </section>

    <template v-else>
      <section class="tch-class-grid">
        <article
          v-for="(item, index) in pagedClasses"
          :key="item.classId"
          v-tilt="4"
          v-reveal="index * 60"
          class="tch-class-card"
        >
          <div class="tch-class-card__bar"></div>
          <div class="tch-class-card__body">
            <div class="classes__card-head">
              <div>
                <h3 class="tch-class-card__name">{{ item.name }}</h3>
                <p class="tch-class-card__meta">
                  {{ teacherName || '未登录' }}
                </p>
              </div>
              <span
                class="tch-tag"
                :class="studentCount(item.classId) > 0 ? 'tch-tag--green' : 'tch-tag--gray'"
              >
                {{ classStateLabel(item.classId) }}
              </span>
            </div>

            <div class="tch-class-card__stats">
              <div class="tch-class-card__stat">
                <span class="tch-class-card__value">{{ studentCount(item.classId) }}</span>
                <span class="tch-class-card__label">学生数</span>
              </div>
              <div class="tch-class-card__stat">
                <span class="tch-class-card__value">
                  {{ (heatNodes[item.classId] ?? []).length }}
                </span>
                <span class="tch-class-card__label">热力节点</span>
              </div>
              <div class="tch-class-card__stat">
                <span class="tch-class-card__value">
                  {{ heatTotals[item.classId] ?? '—' }}
                </span>
                <span class="tch-class-card__label">有执行记录</span>
              </div>
            </div>

            <div class="tch-class-card__foot">
              <span v-if="item.name === selfClassName" class="tch-tag tch-tag--blue">本班</span>
              <span v-else class="tch-card__extra">名册 {{ studentCount(item.classId) }} 人</span>
              <div class="tch-table__actions">
                <button class="tch-btn tch-btn--text" type="button" @click="openDetail(item)">
                  查看详情
                </button>
                <RouterLink class="tch-btn tch-btn--text" to="/teacher/evaluations">
                  成果评价
                </RouterLink>
              </div>
            </div>
          </div>
        </article>
      </section>

      <div v-if="filteredClasses.length === 0" class="tch-card tch-empty">
        <EmptyArt variant="search" />
        <p class="tch-empty__title">没有匹配的班级</p>
        <p class="tch-empty__desc">换个关键词，或重置筛选条件试试。</p>
        <button class="tch-btn" type="button" @click="resetFilters">重置筛选</button>
      </div>

      <div v-if="filteredClasses.length > 0" class="tch-pagination">
        <span class="tch-card__extra">共 {{ filteredClasses.length }} 个班级</span>
        <button
          class="tch-page-btn"
          type="button"
          :disabled="page === 1"
          @click="page -= 1"
        >
          上一页
        </button>
        <button
          v-for="number in pageNumbers"
          :key="number"
          class="tch-page-btn"
          :class="{ 'tch-page-btn--active': number === page }"
          type="button"
          @click="page = number"
        >
          {{ number }}
        </button>
        <button
          class="tch-page-btn"
          type="button"
          :disabled="page === totalPages"
          @click="page += 1"
        >
          下一页
        </button>
      </div>
    </template>

    <Transition name="drawer-veil" :duration="{ enter: 180, leave: 160 }">
      <div v-if="drawerClass" class="tch-mask" @click="closeDrawer"></div>
    </Transition>
    <Transition name="drawer-panel" :duration="{ enter: 280, leave: 200 }">
      <aside
        v-if="drawerClass"
        class="tch-drawer classes__drawer"
        role="dialog"
        aria-modal="true"
      >
        <header class="tch-drawer__head">
          <div>
            <h3 class="tch-drawer__title">{{ drawerClass.name }}</h3>
            <p class="tch-card__extra">
              学生 {{ studentCount(drawerClass.classId) }} 人 · 教师 {{ teacherName || '—' }}
            </p>
          </div>
          <button class="tch-drawer__close" type="button" aria-label="关闭" @click="closeDrawer">
            <van-icon name="cross" />
          </button>
        </header>

        <div class="tch-tabs classes__drawer-tabs">
          <button
            class="tch-tab"
            :class="{ 'tch-tab--active': drawerTab === 'roster' }"
            type="button"
            @click="drawerTab = 'roster'"
          >
            学生名册
          </button>
          <button
            class="tch-tab"
            :class="{ 'tch-tab--active': drawerTab === 'heat' }"
            type="button"
            @click="drawerTab = 'heat'"
          >
            认知热力
          </button>
          <button
            class="tch-tab"
            :class="{ 'tch-tab--active': drawerTab === 'report' }"
            type="button"
            @click="drawerTab = 'report'"
          >
            班级周报
          </button>
          <button
            class="tch-tab"
            :class="{ 'tch-tab--active': drawerTab === 'matrix' }"
            type="button"
            @click="drawerTab = 'matrix'"
          >
            评价矩阵
          </button>
        </div>

        <div class="tch-drawer__body">
          <template v-if="drawerTab === 'roster'">
            <p v-if="rosterFailed[drawerClass.classId]" class="tch-empty__desc">
              名册加载失败
            </p>
            <div v-else-if="studentCount(drawerClass.classId) === 0" class="tch-empty">
              <p class="tch-empty__title">暂无学生</p>
              <p class="tch-empty__desc">学生加入班级后，名册会出现在这里。</p>
            </div>
            <ul v-else class="classes__roster">
              <li
                v-for="student in roster[drawerClass.classId]"
                :key="student.userId"
                class="classes__roster-row"
              >
                <span class="tch-avatar tch-avatar--sm">
                  {{ student.displayName.slice(0, 1) }}
                </span>
                <span class="classes__roster-main">
                  <span class="classes__roster-name">{{ student.displayName }}</span>
                  <span class="classes__roster-id">{{ student.username }}</span>
                </span>
                <span class="tch-tag tch-tag--gray">学生</span>
              </li>
            </ul>
          </template>

          <template v-else-if="drawerTab === 'heat'">
            <p class="tch-card__desc classes__heat-meta">
              热度 =（提示 + 已开始未完成）/（学生 + 提示）；点一行可下钻到学生。
            </p>
            <p v-if="heatFailed[drawerClass.classId]" class="tch-empty__desc">
              热力图加载失败
            </p>
            <div
              v-else-if="(heatNodes[drawerClass.classId] ?? []).length === 0"
              class="tch-empty"
            >
              <p class="tch-empty__title">暂无执行数据</p>
              <p class="tch-empty__desc">学生开始学习后，这里会出现节点热力。</p>
            </div>
            <ul v-else class="classes__heat-list">
              <li
                v-for="node in heatNodes[drawerClass.classId]"
                :key="node.nodeRef"
              >
                <button
                  type="button"
                  class="classes__heat-row"
                  @click="onNodeClick(drawerClass.classId, node.nodeRef)"
                >
                  <span class="classes__heat-name">{{ node.title }}</span>
                  <span class="classes__heat-bar">
                    <span class="classes__heat-fill" :style="{ width: `${node.heat}%` }" />
                  </span>
                  <span class="classes__heat-value">{{ node.heat }}</span>
                  <span class="classes__heat-count">
                    {{ node.doneCount }}/{{ node.studentCount }} 完成 · 提示 {{ node.hintCount }}
                  </span>
                </button>
              </li>
            </ul>

            <div v-if="drill" class="classes__drill">
              <div class="classes__drill-head">
                <span class="classes__drill-title">{{ drill.nodeRef }} 下钻</span>
                <button type="button" class="tch-btn tch-btn--text" @click="drill = null">
                  关闭
                </button>
              </div>
              <p v-if="drill.loading" class="tch-empty__desc">加载中…</p>
              <p v-else-if="drill.students.length === 0" class="tch-empty__desc">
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
                      · 停留 {{ formatMinutes(student.minutes) }} 分钟
                    </template>
                  </span>
                </li>
              </ul>

              <div class="classes__intervention">
                <p v-if="interventionError" class="classes__intervention-error">{{ interventionError }}</p>
                <template v-if="intervention">
                  <div class="classes__intervention-head">
                    <span class="classes__intervention-title">AI 卡点干预</span>
                    <span class="classes__intervention-source">{{ intervention.source === 'model' ? '模型生成' : '规则建议' }}</span>
                  </div>
                  <p class="classes__intervention-summary">{{ intervention.summary }}</p>
                  <div class="classes__intervention-levels">
                    <span v-for="item in intervention.hintLevels" :key="item.level" class="classes__intervention-chip">
                      L{{ item.level }} {{ item.count }} 次
                    </span>
                  </div>
                  <ul class="classes__intervention-actions">
                    <li v-for="item in intervention.actions" :key="item">{{ item }}</li>
                  </ul>
                </template>
                <button class="tch-btn" type="button" :disabled="interventionLoading" @click="loadIntervention">
                  {{ interventionLoading ? '生成中…' : intervention ? '重新生成建议' : '生成 AI 干预建议' }}
                </button>
              </div>
            </div>
          </template>

          <ClassReportPanel v-else-if="drawerTab === 'report'" :class-id="drawerClass.classId" />
          <ClassMatrixPanel v-else :class-id="drawerClass.classId" />
        </div>

        <footer class="tch-drawer__foot">
          <button class="tch-btn" type="button" @click="closeDrawer">关闭</button>
          <button
            class="tch-btn tch-btn--primary"
            type="button"
            @click="closeDrawer(); router.push('/teacher/evaluations')"
          >
            去成果评价
          </button>
        </footer>
      </aside>
    </Transition>
  </div>
</template>

<style scoped>
.classes {
  min-height: 100%;
}
.classes__teacher {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  color: var(--st-text-primary);
  font-size: 15px;
  font-weight: 600;
}
.classes__card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.classes__drawer {
  width: 560px;
}
.classes__drawer-tabs {
  padding: 0 20px;
}
.classes__roster {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.classes__roster-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 4px;
  border-bottom: 1px solid var(--st-border-lighter);
}
.classes__roster-row:last-child {
  border-bottom: none;
}
.classes__roster-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.classes__roster-name {
  color: var(--st-text-primary);
  font-size: 13px;
  font-weight: 500;
}
.classes__roster-id {
  color: var(--st-text-secondary);
  font-size: 12px;
}
.classes__heat-meta {
  margin: 0 0 12px;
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
  grid-template-columns: minmax(90px, 1.2fr) 1fr 32px auto;
  gap: 10px;
  align-items: center;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 4px;
  background: #fff;
  color: var(--st-text-regular);
  font-family: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.classes__heat-row:hover {
  border-color: var(--st-primary);
  background: var(--st-primary-light);
}
.classes__heat-name {
  overflow: hidden;
  color: var(--st-text-primary);
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.classes__heat-bar {
  display: block;
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--st-info-light);
}
.classes__heat-fill {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--st-warning);
}
.classes__heat-value {
  color: var(--st-text-primary);
  font-weight: 600;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.classes__heat-count {
  color: var(--st-text-secondary);
  white-space: nowrap;
}
.classes__drill {
  margin-top: 14px;
  padding: 12px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 4px;
  background: var(--st-bg-page);
}
.classes__drill-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.classes__drill-title {
  color: var(--st-text-primary);
  font-size: 13px;
  font-weight: 600;
}
.classes__drill-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}
.classes__drill-item {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  color: var(--st-text-primary);
  font-size: 12px;
}
.classes__drill-meta {
  color: var(--st-text-secondary);
}

.classes__intervention-error {
  margin: 6px 0;
  color: #d9534f;
  font-size: 12px;
}

.classes__intervention {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed #e4e8ef;
}

.classes__intervention-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.classes__intervention-title {
  font-size: 13px;
  font-weight: 600;
  color: #323233;
}

.classes__intervention-source {
  padding: 2px 8px;
  border-radius: 999px;
  background: #edf3ff;
  color: #356fd4;
  font-size: 11px;
}

.classes__intervention-summary {
  margin: 6px 0;
  color: #323233;
  font-size: 13px;
  line-height: 1.7;
}

.classes__intervention-levels {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 6px 0;
}

.classes__intervention-chip {
  padding: 3px 9px;
  border-radius: 999px;
  background: #f2f5fa;
  color: #646566;
  font-size: 11px;
}

.classes__intervention-actions {
  margin: 6px 0 10px;
  padding-left: 18px;
  color: #646566;
  font-size: 12px;
  line-height: 1.8;
}

</style>
