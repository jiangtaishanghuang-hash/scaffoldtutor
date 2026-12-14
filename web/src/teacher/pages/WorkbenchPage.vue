<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { showConfirmDialog } from 'vant'
import 'vant/es/dialog/style'
import { toastError, toastSuccess } from '@/utils/toast'
import { fetchClasses, type ClassSummary } from '@/api/classes'
import {
  approvePlan,
  fetchTeacherTurns,
  type TeacherTurn
} from '@/api/planVersions'
import {
  fetchEvaluations,
  fetchEvaluationsSummary,
  fetchHeatmap,
  type ClassEvaluationSummary,
  type EvaluationSummary,
  type HeatmapNodeSummary
} from '@/api/evaluations'
import CountUp from '@/shared/components/CountUp.vue'
import AppIcon from '@/shared/components/AppIcon.vue'
import TeacherReminderDrawer from '@/teacher/components/TeacherReminderDrawer.vue'

type TodoKind = 'plan' | 'evaluation' | 'invalid'

interface TodoItem {
  key: string
  title: string
  meta: string
  action: string
  to: string
}

const router = useRouter()

const turns = ref<TeacherTurn[]>([])
const evaluations = ref<EvaluationSummary[]>([])
const classes = ref<ClassSummary[]>([])
const summaries = ref<ClassEvaluationSummary[]>([])
const heatNodes = ref<HeatmapNodeSummary[]>([])
const heatTotal = ref(0)
const heatClassId = ref('')
const heatLoading = ref(false)

const loading = ref(true)
const errorMessage = ref('')
const approvingId = ref('')
const loadedAt = ref('')
const activeTodo = ref<TodoKind>('plan')
const reminderOpen = ref(false)
/** 刚放行成功的那一行：绿底 600ms 强调一次，900ms 后清掉。 */
const flashRowId = ref('')

function flashRow(id: string): void {
  flashRowId.value = id
  window.setTimeout(() => {
    if (flashRowId.value === id) {
      flashRowId.value = ''
    }
  }, 900)
}

function parseTime(value: string): number {
  const parsed = Date.parse(value)
  return Number.isNaN(parsed) ? 0 : parsed
}

function formatDateTime(value: string | null): string {
  if (!value) {
    return '—'
  }
  const parsed = Date.parse(value)
  if (Number.isNaN(parsed)) {
    return value
  }
  const date = new Date(parsed)
  const pad = (num: number): string => String(num).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

const pendingTurns = computed(() =>
  turns.value.filter((turn) => turn.status === 'PENDING_GATE')
)

const draftEvaluations = computed(() =>
  evaluations.value.filter((item) => item.state === 'draft')
)

const invalidEvaluations = computed(() =>
  evaluations.value.filter((item) => item.state === 'invalidated' || item.degraded)
)

const degradedCount = computed(() =>
  summaries.value.reduce((sum, item) => sum + item.degraded, 0)
)

const doneTurns = computed(() => turns.value.filter((turn) => turn.status === 'DONE').length)

const focusCount = computed(
  () => degradedCount.value + invalidEvaluations.value.length
)

const turnById = computed(() => {
  const map = new Map<string, TeacherTurn>()
  for (const turn of turns.value) {
    map.set(turn.turnId, turn)
  }
  return map
})

function evaluationLabel(item: EvaluationSummary): string {
  const turn = turnById.value.get(item.turnId)
  return turn ? `${turn.studentName} · ${turn.topic}` : item.turnId
}

const recentTurns = computed(() =>
  [...turns.value]
    .sort((a, b) => parseTime(b.updatedAt) - parseTime(a.updatedAt))
    .slice(0, 6)
)

const heatRows = computed(() =>
  [...heatNodes.value].sort((a, b) => b.heat - a.heat).slice(0, 5)
)

const heatClass = computed(() =>
  classes.value.find((item) => item.classId === heatClassId.value) ?? null
)

const todoGroups = computed<
  Array<{ kind: TodoKind; title: string; count: number; items: TodoItem[] }>
>(() => [
  {
    kind: 'plan',
    title: '待放行计划',
    count: pendingTurns.value.length,
    items: pendingTurns.value.slice(0, 3).map((turn) => ({
      key: turn.turnId,
      title: `${turn.studentName} · ${turn.topic}`,
      meta: `v${turn.planVersion ?? '—'} · ${formatDateTime(turn.updatedAt)}`,
      action: '去放行',
      to: `/teacher/plans?turn=${encodeURIComponent(turn.turnId)}`
    }))
  },
  {
    kind: 'evaluation',
    title: '待确认评价',
    count: draftEvaluations.value.length,
    items: draftEvaluations.value.slice(0, 3).map((item) => ({
      key: item.evaluationId,
      title: evaluationLabel(item),
      meta: item.degraded
        ? `降级草稿 · ${formatDateTime(item.updatedAt)}`
        : `AI 起草 ${item.score ?? '—'} 分 · ${formatDateTime(item.updatedAt)}`,
      action: '去审核',
      to: '/teacher/evaluations'
    }))
  },
  {
    kind: 'invalid',
    title: '待处理异常',
    count: invalidEvaluations.value.length,
    items: invalidEvaluations.value.slice(0, 3).map((item) => ({
      key: item.evaluationId,
      title: evaluationLabel(item),
      meta: item.state === 'invalidated'
        ? `已作废 · ${item.invalidatedReason ?? '证据失效'}`
        : `熔断降级 · ${item.degradeReason ?? '需人工终审'}`,
      action: '去处理',
      to: '/teacher/evaluations'
    }))
  }
])

const todoTabLabel: Record<TodoKind, string> = {
  plan: '计划',
  evaluation: '评价',
  invalid: '异常'
}

const activeGroup = computed(
  () => todoGroups.value.find((group) => group.kind === activeTodo.value) ?? todoGroups.value[0]
)

const reminderCount = computed(
  () => pendingTurns.value.length + draftEvaluations.value.length + invalidEvaluations.value.length
)

const queueAllTo = computed(() =>
  activeTodo.value === 'plan' ? '/teacher/plans' : '/teacher/evaluations'
)

const queueEmptyText = computed(() => {
  if (activeTodo.value === 'plan') {
    return '今天没有待放行的计划'
  }
  if (activeTodo.value === 'evaluation') {
    return '今天没有待确认的评价'
  }
  return '今天没有待处理的异常'
})

function turnTone(status: string): string {
  if (status === 'PENDING_GATE') {
    return 'tch-tag--orange'
  }
  if (status === 'READY') {
    return 'tch-tag--blue'
  }
  if (status === 'RUNNING') {
    return 'tch-tag--green'
  }
  if (status === 'DONE') {
    return 'tch-tag--gray'
  }
  return 'tch-tag--gray'
}

function turnLabel(status: string): string {
  if (status === 'PENDING_GATE') {
    return '待放行'
  }
  if (status === 'READY') {
    return '已放行'
  }
  if (status === 'RUNNING') {
    return '进行中'
  }
  if (status === 'DONE') {
    return '已完成'
  }
  if (status === 'DRAFT') {
    return '草稿'
  }
  return status
}

function go(path: string): void {
  void router.push(path)
}

function focusTodo(kind: TodoKind): void {
  activeTodo.value = kind
  void nextTick(() => {
    const target = document.getElementById('workbench-todos')
    target?.scrollIntoView({
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
      block: 'start'
    })
  })
}

function heatWidth(heat: number): number {
  return Math.min(100, Math.max(4, heat))
}

function heatTone(heat: number): string {
  if (heat >= 70) {
    return 'workbench__heat-fill--hot'
  }
  if (heat >= 40) {
    return 'workbench__heat-fill--warm'
  }
  return 'workbench__heat-fill--cool'
}

function openReminder(): void {
  reminderOpen.value = true
}

function closeReminder(): void {
  reminderOpen.value = false
}

function onReminderGo(path: string): void {
  reminderOpen.value = false
  go(path)
}

async function loadHeat(): Promise<void> {
  if (heatClassId.value === '') {
    heatNodes.value = []
    heatTotal.value = 0
    return
  }
  heatLoading.value = true
  const result = await fetchHeatmap(heatClassId.value)
  heatLoading.value = false
  if (result.ok && result.data) {
    heatNodes.value = result.data.nodes
    heatTotal.value = result.data.totalStudents
    return
  }
  heatNodes.value = []
  heatTotal.value = 0
}

async function load(): Promise<void> {
  loading.value = true
  errorMessage.value = ''

  const [turnsResult, evaluationsResult, classesResult] = await Promise.all([
    fetchTeacherTurns(),
    fetchEvaluations({ includeInvalidated: true, limit: 200 }),
    fetchClasses()
  ])

  if (!turnsResult.ok) {
    loading.value = false
    errorMessage.value = '学生回合加载失败，请稍后重试。'
    return
  }

  turns.value = turnsResult.data ?? []
  evaluations.value = evaluationsResult.ok ? evaluationsResult.data ?? [] : []
  classes.value = classesResult.ok ? classesResult.data ?? [] : []

  const summaryResults = await Promise.all(
    classes.value.map((item) => fetchEvaluationsSummary(item.classId))
  )
  summaries.value = summaryResults
    .filter((item) => item.ok && item.data !== undefined)
    .map((item) => item.data as ClassEvaluationSummary)

  if (heatClassId.value === '' && classes.value.length > 0) {
    heatClassId.value = classes.value[0].classId
  }
  await loadHeat()

  loadedAt.value = formatDateTime(new Date().toISOString())
  loading.value = false
}

function selectHeatClass(): void {
  void loadHeat()
}

async function approve(turn: TeacherTurn): Promise<void> {
  if (approvingId.value !== '') {
    return
  }
  try {
    await showConfirmDialog({
      title: '放行计划',
      message: `放行 ${turn.studentName} 的「${turn.topic}」计划？放行后按当前待生效版本展开执行图。`,
      confirmButtonText: '放行',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }

  approvingId.value = turn.turnId
  const result = await approvePlan(turn.turnId)
  approvingId.value = ''

  if (result.ok && result.data) {
    toastSuccess(`已放行 v${result.data.planVersion ?? '—'}，展开 ${result.data.stepsCreated} 步`)
    flashRow(turn.turnId)
    await load()
    return
  }
  toastError('放行失败，请稍后重试')
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="tch-stack workbench">
    <div class="tch-page-head">
      <div>
        <h2 class="tch-page-head__title">工作台</h2>
        <p class="tch-page-head__desc">
          今天要处理的事：放行计划、确认评价，盯住班级卡点。
          <span v-if="loadedAt">数据截至 {{ loadedAt }}</span>
        </p>
      </div>
      <div class="tch-page-head__actions">
        <button class="tch-btn" type="button" :disabled="loading" @click="load">刷新数据</button>
        <button
          class="tch-btn workbench__reminder-trigger"
          type="button"
          aria-haspopup="dialog"
          @click="openReminder"
        >
          <AppIcon name="question" :size="15" />
          教学提醒
          <span v-if="reminderCount > 0" class="workbench__reminder-badge">
            {{ reminderCount }}
          </span>
        </button>
      </div>
    </div>

    <div v-if="loading" class="workbench__loading">
      <p class="st-sr-only" role="status">正在汇总教学数据…</p>
      <div class="tch-stats" aria-hidden="true">
        <div v-for="index in 4" :key="index" class="tch-stat">
          <span class="st-skeleton st-skeleton--text" style="width: 46%"></span>
          <span class="st-skeleton workbench__skeleton-value"></span>
          <span class="st-skeleton st-skeleton--text" style="width: 72%"></span>
        </div>
      </div>
    </div>

    <section v-else-if="errorMessage" class="tch-card tch-empty">
      <p class="tch-empty__title">加载失败</p>
      <p class="tch-empty__desc">{{ errorMessage }}</p>
      <button class="tch-btn tch-btn--primary" type="button" @click="load">重试</button>
    </section>

    <template v-else>
      <section class="tch-stats">
        <article
          class="tch-stat tch-stat--action"
          :class="{ 'tch-stat--active': activeTodo === 'plan' }"
          role="button"
          tabindex="0"
          :aria-pressed="activeTodo === 'plan'"
          aria-label="筛选待放行计划"
          @click="focusTodo('plan')"
          @keydown.enter.prevent="focusTodo('plan')"
          @keydown.space.prevent="focusTodo('plan')"
        >
          <p class="tch-stat__label">待放行计划</p>
          <p class="tch-stat__value tch-stat__value--warning">
            <CountUp :value="pendingTurns.length" />
          </p>
          <p class="tch-stat__foot">学生已提交、等待教师放行</p>
        </article>
        <article
          class="tch-stat tch-stat--action"
          :class="{ 'tch-stat--active': activeTodo === 'evaluation' }"
          role="button"
          tabindex="0"
          :aria-pressed="activeTodo === 'evaluation'"
          aria-label="筛选待确认评价"
          @click="focusTodo('evaluation')"
          @keydown.enter.prevent="focusTodo('evaluation')"
          @keydown.space.prevent="focusTodo('evaluation')"
        >
          <p class="tch-stat__label">待确认评价</p>
          <p class="tch-stat__value tch-stat__value--warning">
            <CountUp :value="draftEvaluations.length" />
          </p>
          <p class="tch-stat__foot">AI 起草，需人工终审</p>
        </article>
        <article class="tch-stat">
          <p class="tch-stat__label">已完成学习计划</p>
          <p class="tch-stat__value"><CountUp :value="doneTurns" /></p>
          <p class="tch-stat__foot">走到 DONE 的回合数</p>
        </article>
        <article
          class="tch-stat tch-stat--action"
          :class="{ 'tch-stat--active': activeTodo === 'invalid' }"
          role="button"
          tabindex="0"
          :aria-pressed="activeTodo === 'invalid'"
          aria-label="筛选待处理异常"
          @click="focusTodo('invalid')"
          @keydown.enter.prevent="focusTodo('invalid')"
          @keydown.space.prevent="focusTodo('invalid')"
        >
          <p class="tch-stat__label">需要重点关注</p>
          <p class="tch-stat__value tch-stat__value--danger">
            <CountUp :value="focusCount" />
          </p>
          <p class="tch-stat__foot">降级 / 作废样本，需人工终审</p>
        </article>
      </section>

      <div class="workbench__main-grid st-cascade">
        <section id="workbench-todos" class="tch-card workbench__queue">
          <div class="tch-card__head">
            <h3 class="tch-card__title">待办</h3>
            <span class="tch-card__extra">按优先级</span>
          </div>

          <div class="tch-tabs workbench__queue-tabs" role="tablist" aria-label="待办分类">
            <button
              v-for="group in todoGroups"
              :key="group.kind"
              class="tch-tab"
              :class="{ 'tch-tab--active': activeTodo === group.kind }"
              type="button"
              role="tab"
              :aria-selected="activeTodo === group.kind"
              @click="activeTodo = group.kind"
            >
              {{ todoTabLabel[group.kind] }}
              <span class="tch-tab__count">{{ group.count }}</span>
            </button>
          </div>

          <Transition name="todo-fade" mode="out-in">
            <div :key="activeTodo" class="workbench__queue-body">
              <div v-if="activeGroup.items.length === 0" class="tch-empty workbench__queue-empty">
                <p class="tch-empty__desc">{{ queueEmptyText }}</p>
              </div>
              <ul v-else class="tch-todo-list">
                <li
                  v-for="item in activeGroup.items"
                  :key="item.key"
                  class="tch-todo workbench__todo-row"
                  @click="go(item.to)"
                >
                  <span
                    class="workbench__todo-dot"
                    :class="`workbench__todo-dot--${activeTodo}`"
                  ></span>
                  <div class="tch-todo__main">
                    <p class="tch-todo__title">{{ item.title }}</p>
                    <p class="tch-todo__meta">{{ item.meta }}</p>
                  </div>
                  <button
                    class="tch-btn tch-btn--text"
                    type="button"
                    @click.stop="go(item.to)"
                  >
                    {{ item.action }}
                  </button>
                </li>
              </ul>
            </div>
          </Transition>

          <button class="tch-btn tch-btn--text workbench__queue-all" type="button" @click="go(queueAllTo)">
            查看全部{{ todoTabLabel[activeTodo] }}
          </button>
        </section>

        <section class="tch-card workbench__heat">
          <div class="tch-card__head">
            <h3 class="tch-card__title">班级学情</h3>
            <select v-model="heatClassId" class="tch-select" aria-label="选择班级" @change="selectHeatClass">
              <option v-for="item in classes" :key="item.classId" :value="item.classId">
                {{ item.name }}
              </option>
            </select>
          </div>
          <p class="workbench__heat-summary">
            {{ heatClass?.name ?? '暂无班级' }} · 学生 {{ heatTotal }} 人 · Top 5 卡点
          </p>
          <div v-if="heatLoading" class="tch-loading">正在加载热力…</div>
          <ul
            v-else-if="heatRows.length > 0"
            :key="heatClassId"
            class="workbench__heat-list st-cascade"
          >
            <li v-for="node in heatRows" :key="node.nodeRef" class="workbench__heat-row">
              <span class="workbench__heat-name">{{ node.title || node.nodeRef }}</span>
              <span class="workbench__heat-track">
                <span
                  class="workbench__heat-fill"
                  :class="heatTone(node.heat)"
                  :style="{ width: `${heatWidth(node.heat)}%` }"
                ></span>
              </span>
              <span class="workbench__heat-value">{{ node.heat }}%</span>
            </li>
          </ul>
          <div v-else class="tch-empty workbench__heat-empty">
            <p class="tch-empty__desc">该班还没有执行记录，先让学生开始一个回合。</p>
          </div>
          <button class="tch-btn tch-btn--text workbench__heat-all" type="button" @click="go('/teacher/classes')">
            查看班级
          </button>
        </section>
      </div>

      <section class="tch-card tch-card--flush">
        <div class="tch-card__head">
          <h3 class="tch-card__title">最近任务</h3>
          <button class="tch-btn tch-btn--text" type="button" @click="go('/teacher/plans')">
            查看全部
          </button>
        </div>
        <div v-if="recentTurns.length === 0" class="tch-empty">
          <p class="tch-empty__desc">还没有学生计划。</p>
        </div>
        <div v-else class="tch-table-wrap">
          <table class="tch-table tch-table--stagger">
            <thead>
              <tr>
                <th>学生</th>
                <th>主题</th>
                <th>版本</th>
                <th>状态</th>
                <th>更新时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody :key="loadedAt">
              <tr
                v-for="turn in recentTurns"
                :key="turn.turnId"
                :class="{ 'tch-row--flash': flashRowId === turn.turnId }"
              >
                <td>{{ turn.studentName }}</td>
                <td>
                  <span class="tch-table__title">{{ turn.topic }}</span>
                </td>
                <td>{{ turn.planVersion === null ? '—' : `v${turn.planVersion}` }}</td>
                <td>
                  <span class="tch-tag" :class="turnTone(turn.status)">
                    {{ turnLabel(turn.status) }}
                  </span>
                </td>
                <td>{{ formatDateTime(turn.updatedAt) }}</td>
                <td>
                  <div class="tch-table__actions">
                    <button
                      class="tch-btn tch-btn--text"
                      type="button"
                      @click="go(`/teacher/plans?turn=${encodeURIComponent(turn.turnId)}`)"
                    >
                      查看
                    </button>
                    <button
                      v-if="turn.status === 'PENDING_GATE'"
                      class="tch-btn tch-btn--text"
                      type="button"
                      :disabled="approvingId === turn.turnId"
                      @click="approve(turn)"
                    >
                      {{ approvingId === turn.turnId ? '放行中…' : '放行' }}
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <TeacherReminderDrawer
      :open="reminderOpen"
      :pending-count="pendingTurns.length"
      :draft-count="draftEvaluations.length"
      :invalid-count="invalidEvaluations.length"
      @close="closeReminder"
      @go="onReminderGo"
    />
  </div>
</template>

<style scoped>
.workbench__loading .tch-stat {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.workbench__skeleton-value {
  height: 30px;
  border-radius: 6px;
}
.workbench__todos {
  align-items: stretch;
}
.workbench .tch-card--flush > .tch-card__head {
  padding: 20px 20px 0;
}
.tch-todo-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.workbench .tch-todo {
  align-items: flex-start;
}
.workbench__heat-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
.workbench__heat-row {
  display: grid;
  grid-template-columns: minmax(80px, 150px) 1fr 48px;
  gap: 12px;
  align-items: center;
  font-size: 13px;
  color: var(--st-text-regular);
}
.workbench__heat-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.workbench__heat-track {
  height: 8px;
  overflow: hidden;
  background: var(--st-bg-page);
  border-radius: 4px;
}
.workbench__heat-fill {
  display: block;
  width: 100%;
  height: 100%;
  background: var(--st-primary);
  border-radius: 4px;
  transform-origin: left center;
  animation: workbench-bar-grow 640ms var(--st-ease-decelerate) both;
}
.workbench__heat-fill--cool {
  background: var(--st-primary);
}
.workbench__heat-fill--warm {
  background: var(--st-warning);
}
.workbench__heat-fill--hot {
  background: var(--st-danger);
}
@keyframes workbench-bar-grow {
  from {
    transform: scaleX(0);
  }
  to {
    transform: scaleX(1);
  }
}
.workbench__heat-value {
  text-align: right;
  color: var(--st-text-secondary);
}
.tch-card__foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.workbench__notice {
  display: flex;
  flex-direction: column;
  gap: 16px;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}
.workbench__notice-item {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}
.workbench__notice-title {
  margin: 0 0 4px;
  font-size: 13px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.workbench__notice-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--st-text-secondary);
}
.tch-stat__value--warning {
  color: var(--st-warning);
}
.tch-stat__value--danger {
  color: var(--st-danger);
}

/* ---------- 工作台改版：入口收敛、两列、右侧提醒 ---------- */
.workbench__reminder-trigger {
  position: relative;
}
.workbench__reminder-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--st-danger);
  color: #fff;
  font-size: 10px;
  line-height: 1;
}
.tch-stat--action {
  cursor: pointer;
  transition:
    border-color var(--st-duration-fast) var(--st-ease-standard),
    box-shadow var(--st-duration-fast) var(--st-ease-standard),
    background-color var(--st-duration-fast) var(--st-ease-standard);
}
.tch-stat--action:hover {
  border-color: var(--st-primary);
  box-shadow: var(--st-shadow-card);
}
.tch-stat--action:focus-visible {
  outline: 2px solid var(--st-primary);
  outline-offset: 2px;
}
.tch-stat--active {
  border-color: var(--st-primary);
  background: linear-gradient(180deg, #fff 0%, var(--st-primary-light) 100%);
}
.workbench__main-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(330px, 0.75fr);
  gap: 16px;
  align-items: stretch;
}
.workbench__queue {
  display: flex;
  min-width: 0;
  flex-direction: column;
}
.workbench__queue-tabs {
  margin-top: -2px;
}
.workbench__queue-body {
  flex: 1;
  min-height: 236px;
}
.workbench__queue-empty {
  min-height: 236px;
  justify-content: center;
}
.workbench__queue-all {
  align-self: flex-start;
  margin-top: 8px;
}
.workbench__todo-row {
  align-items: center;
  cursor: pointer;
}
.workbench__todo-row .tch-todo__main {
  min-width: 0;
}
.workbench__todo-row .tch-btn {
  flex: none;
}
.workbench__todo-dot {
  flex: none;
  width: 7px;
  height: 7px;
  margin-top: 1px;
  border-radius: 50%;
}
.workbench__todo-dot--plan {
  background: var(--st-warning);
}
.workbench__todo-dot--evaluation {
  background: var(--st-primary);
}
.workbench__todo-dot--invalid {
  background: var(--st-danger);
}
.todo-fade-enter-active {
  transition:
    opacity 180ms var(--st-ease-decelerate),
    transform 180ms var(--st-ease-decelerate);
}
.todo-fade-leave-active {
  transition: opacity 120ms var(--st-ease-accelerate);
}
.todo-fade-enter-from {
  opacity: 0;
  transform: translateY(4px);
}
.todo-fade-leave-to {
  opacity: 0;
}
.workbench__heat {
  display: flex;
  min-width: 0;
  flex-direction: column;
}
.workbench__heat-summary {
  margin: -8px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--st-text-secondary);
}
.workbench__heat-list {
  flex: 1;
}
.workbench__heat-all {
  align-self: flex-start;
  margin-top: auto;
  padding-top: 12px;
}
.workbench__heat-empty {
  flex: 1;
  justify-content: center;
}
@media (max-width: 1180px) {
  .workbench__main-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 720px) {
  .tch-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .workbench__heat-row {
    grid-template-columns: minmax(72px, 110px) 1fr 42px;
  }
}
</style>
