<script setup lang="ts">
import { nodeRefLabel } from '@/utils/labels'
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toastError, toastInfo, toastSuccess } from '@/utils/toast'
import { apiClient } from '@/api/client'
import { generatePlan, type PlanMaterial } from '@/api/planVersions'
import { fetchTurnSteps, type TurnStep } from '@/api/steps'
import { fetchTrend, type TrendPoint } from '@/api/trend'
import { fetchProgress, type ProgressNode } from '@/api/progress'
import { fetchStudentEvaluation } from '@/api/evaluations'
import { fetchTurnAdvice, type TurnAdvice } from '@/api/advice'
import { useAuthStore } from '@/stores/auth'
import EmptyArt from '@/shared/components/EmptyArt.vue'
import CountUp from '@/shared/components/CountUp.vue'
import StreakCard from '@/student/components/StreakCard.vue'
import RippleLoader from '@/shared/components/RippleLoader.vue'
import TextReveal from '@/shared/components/TextReveal.vue'
import {
  listRecentTurns,
  rememberTurn,
  type RecentTurn
} from '@/stores/recentTurns'

type PlanView = 'today' | 'weekly'

const TOPIC_MAX_LENGTH = 500
const MATERIALS_MAX_LINES = 12
const REF_MAX_LENGTH = 64
const TITLE_MAX_LENGTH = 200

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const topic = ref('')
const materialsText = ref('')
const submitting = ref(false)
const generating = ref(false)
const ready = ref(false)
const requireApproval = ref(false)
const search = ref('')
const mode = ref<'materials' | 'topic'>('materials')
const recent = ref<RecentTurn[]>([])
const view = computed<PlanView>(() => (route.path === '/weekly' ? 'weekly' : 'today'))
const newPlanEl = ref<HTMLElement | null>(null)
const materialsEl = ref<HTMLTextAreaElement | null>(null)
const topicEl = ref<HTMLInputElement | null>(null)

const parsed = computed(() => parseMaterials(materialsText.value))
const materialsError = computed(() => parsed.value.error)
const materials = computed(() => parsed.value.items)

const displayName = computed(() => auth.principal?.displayName || '同学')
const avatarText = computed(() => displayName.value.slice(0, 1))
const greeting = computed(() => {
  const hour = new Date().getHours()
  if (hour < 6) {
    return '夜深了'
  }
  if (hour < 12) {
    return '早上好'
  }
  if (hour < 18) {
    return '下午好'
  }
  return '晚上好'
})
const latestTurn = computed<RecentTurn | null>(() => recent.value[0] ?? null)
const filteredRecent = computed(() => {
  const keyword = search.value.trim()
  if (keyword === '') {
    return recent.value
  }
  return recent.value.filter((item) => item.topic.includes(keyword))
})

/* ---------------- 学习驾驶舱 ---------------- */
const activeSteps = ref<TurnStep[]>([])
const activeStatus = ref('')
const trendPoints = ref<TrendPoint[]>([])
const progressNodes = ref<ProgressNode[]>([])
const feedback = ref<{ score: number | null; comment: string | null } | null>(null)
const modelAdvice = ref<TurnAdvice | null>(null)
const adviceLoading = ref(false)
const goal = ref('')
const planStage = ref<1 | 2 | 3>(1)

const STATUS_LABELS: Record<string, string> = {
  DRAFT: '未开始',
  PENDING_GATE: '待教师放行',
  READY: '待开始',
  RUNNING: '进行中',
  DONE: '已完成'
}

const stepsDone = computed(() => activeSteps.value.filter((step) => step.status === 'DONE').length)
const stepsTotal = computed(() => activeSteps.value.length)
const pendingCount = computed(() => Math.max(0, stepsTotal.value - stepsDone.value))
const progressPercent = computed(() =>
  stepsTotal.value === 0 ? 0 : Math.round((stepsDone.value / stepsTotal.value) * 100)
)
const nextStep = computed(() => activeSteps.value.find((step) => step.status !== 'DONE') ?? null)
const statusLabel = computed(() => STATUS_LABELS[activeStatus.value] ?? '待生成')
const statusTone = computed(() => {
  if (activeStatus.value === 'DONE') {
    return 'st-tag--success'
  }
  if (activeStatus.value === 'PENDING_GATE') {
    return 'st-tag--warning'
  }
  return 'st-tag--primary'
})

const weakNodes = computed(() =>
  progressNodes.value
    .filter((node) => node.level === 'needs_review' || node.level === 'in_progress')
    .slice(0, 3)
)

const masteredCount = computed(
  () => progressNodes.value.filter((node) => node.level === 'mastered').length
)

const weekPoints = computed(() => trendPoints.value.slice(-7))
const weekMax = computed(() =>
  Math.max(1, ...weekPoints.value.map((point) => point.completed + point.submissions))
)
const weekCompleted = computed(() =>
  weekPoints.value.reduce((sum, point) => sum + point.completed, 0)
)
const weekSubmissions = computed(() =>
  weekPoints.value.reduce((sum, point) => sum + point.submissions, 0)
)
const stageLabel = computed(() => {
  if (weekCompleted.value >= 8) {
    return '冲刺阶段'
  }
  if (weekCompleted.value >= 3) {
    return '稳步推进'
  }
  return '起步阶段'
})

const todayStats = computed(() => [
  { key: 'goal', label: '今日目标', value: stepsTotal.value, unit: '步' },
  { key: 'done', label: '已完成', value: stepsDone.value, unit: '步' },
  { key: 'todo', label: '待完成', value: pendingCount.value, unit: '步' }
])

const ruleAdviceText = computed(() => {
  if (weakNodes.value.length > 0) {
    const names = weakNodes.value
      .map((node) => node.title ?? node.nodeRef)
      .join('、')
    return `根据最近的学习证据，${names} 还不稳；建议先做 10 分钟针对性练习，再回到今日任务。`
  }
  if (pendingCount.value > 0) {
    return `今日任务还剩 ${pendingCount.value} 步。按步骤顺序走，卡住时用「卡点提示」，系统只给方向不给答案。`
  }
  if (latestTurn.value === null) {
    return '还没有学习计划。粘贴课程资料或输入主题，系统会先给薄弱点、再排步骤。'
  }
  return '今天的学习任务已完成。可以去复盘页提交反思，评价会作为下一轮计划的依据。'
})

const adviceText = computed(() => modelAdvice.value?.text || ruleAdviceText.value)
const adviceSourceLabel = computed(() => {
  if (adviceLoading.value) {
    return '生成中'
  }
  return modelAdvice.value?.source === 'model' ? '模型生成' : '规则建议'
})

function nodeTitle(ref: string): string {
  return progressNodes.value.find((node) => node.nodeRef === ref)?.title ?? ref
}

function dayLabel(day: string): string {
  const table = ['日', '一', '二', '三', '四', '五', '六']
  const date = new Date(`${day}T00:00:00`)
  return Number.isNaN(date.getTime()) ? day.slice(5) : `周${table[date.getDay()]}`
}

function barPercent(point: TrendPoint): number {
  return Math.round(((point.completed + point.submissions) / weekMax.value) * 100)
}

async function loadAdvice(turnId: string): Promise<void> {
  adviceLoading.value = true
  const result = await fetchTurnAdvice(turnId)
  if (result.ok && result.data) {
    modelAdvice.value = result.data
  } else {
    modelAdvice.value = null
  }
  adviceLoading.value = false
}

async function loadDashboard(): Promise<void> {
  const turn = latestTurn.value
  if (turn === null) {
    return
  }
  const [stepsResult, trendResult, progressResult, evaluationResult] = await Promise.all([
    fetchTurnSteps(turn.turnId),
    fetchTrend(turn.turnId, 7),
    fetchProgress(turn.turnId),
    fetchStudentEvaluation(turn.turnId)
  ])
  if (stepsResult.ok && stepsResult.data) {
    activeSteps.value = stepsResult.data.steps
    activeStatus.value = stepsResult.data.turnStatus
  }
  if (trendResult.ok && trendResult.data) {
    trendPoints.value = trendResult.data.points
  }
  if (progressResult.ok && progressResult.data) {
    progressNodes.value = progressResult.data.nodes
  }
  feedback.value =
    evaluationResult.ok && evaluationResult.data
      ? {
          score: evaluationResult.data.score,
          comment: evaluationResult.data.comment
        }
      : null
  modelAdvice.value = null
  void loadAdvice(turn.turnId)
}

/** 把薄弱点直接填进"课程资料"，带着问题去生成计划。 */
function prefillWeakNodes(): void {
  if (weakNodes.value.length === 0) {
    return
  }
  materialsText.value = weakNodes.value
    .map((node) => `${node.nodeRef} | ${node.title ?? node.nodeRef}`)
    .join('\n')
  void focusNewPlan('materials')
}

function goStage2(): void {
  if (materials.value.length === 0 && materialsError.value !== null) {
    toastError(materialsError.value)
    return
  }
  if (materials.value.length === 0) {
    toastInfo('先粘贴课程资料，每行一个知识点')
    return
  }
  if (goal.value.trim() === '') {
    goal.value = materials.value.map((item) => item.title).join('、')
  }
  planStage.value = 2
}

function goStage3(): void {
  if (goal.value.trim() === '') {
    toastInfo('写一句学习目标，方便生成计划')
    return
  }
  planStage.value = 3
}

function backStage(): void {
  if (planStage.value > 1) {
    planStage.value = (planStage.value - 1) as 1 | 2 | 3
  }
}

/**
 * 支持每行直接填写知识点名称；也兼容显式 `node_ref | 名称`。
 * 自动生成的引用按粘贴顺序编号，白名单约束仍由后端校验器把关。
 */
function parseMaterials(raw: string): { items: PlanMaterial[]; error: string | null } {
  const items: PlanMaterial[] = []
  const seen = new Set<string>()
  for (const line of raw.split(/\r?\n/)) {
    const text = line.trim()
    if (text === '') {
      continue
    }
    const separator = text.indexOf('|')
    const nodeRef = separator > 0
      ? text.slice(0, separator).trim()
      : `material-${items.length + 1}`
    const title = separator > 0 ? text.slice(separator + 1).trim() : text
    if (nodeRef === '' || title === '') {
      return { items: [], error: '每行都要填写知识点名称；自定义引用时使用 node_ref | 名称' }
    }
    if (nodeRef.length > REF_MAX_LENGTH || title.length > TITLE_MAX_LENGTH) {
      return { items: [], error: 'node_ref 或名称超出长度限制' }
    }
    if (seen.has(nodeRef)) {
      return { items: [], error: `node_ref 重复：${nodeRef}` }
    }
    seen.add(nodeRef)
    items.push({ nodeRef, title })
  }
  if (items.length > MATERIALS_MAX_LINES) {
    return { items: [], error: `一次最多 ${MATERIALS_MAX_LINES} 个知识点` }
  }
  return { items, error: null }
}

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    return ''
  }
  const now = new Date()
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()
  if (sameDay) {
    return `今天 ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
  }
  return `${date.getMonth() + 1} 月 ${date.getDate()} 日`
}

function toLogin(): void {
  void router.replace({ path: '/login', query: { redirect: '/task-board' } })
}

// 回合归属必须来自服务端签发的身份：后端会校验 payload.student_id
// 与登录用户一致，前端不允许再自报学号。
onMounted(async () => {
  if (auth.principal !== null) {
    ready.value = true
    recent.value = listRecentTurns()
    void loadDashboard()
    return
  }
  const result = await auth.loadPrincipal()
  if (result.ok && result.data) {
    if (result.data.role === 'teacher') {
      toastInfo('教师账号请前往教师端')
      void router.replace('/teacher/workbench')
      return
    }
    ready.value = true
    recent.value = listRecentTurns()
    void loadDashboard()
    return
  }
  toLogin()
})

function validate(): string | null {
  const trimmed = topic.value.trim()
  if (trimmed === '') {
    return '请输入学习主题'
  }
  if (trimmed.length > TOPIC_MAX_LENGTH) {
    return '主题过长，请精简后重试'
  }
  return null
}

async function createTurn(subject: string): Promise<string | null> {
  const principal = auth.principal
  if (principal === null) {
    toLogin()
    return null
  }
  const result = await apiClient.createTurn({
    studentId: principal.userId,
    topic: subject,
    requirePlanApproval: requireApproval.value
  })
  if (result.ok && result.data) {
    rememberTurn(result.data.turnId, subject)
    recent.value = listRecentTurns()
    return result.data.turnId
  }
  if (result.status === 401) {
    auth.clear()
    toLogin()
    return null
  }
  toastError(result.error?.message ?? '服务暂不可用，请稍后重试')
  return null
}

async function onSubmit(): Promise<void> {
  const error = validate()
  if (error) {
    toastError(error)
    return
  }
  if (submitting.value) {
    return
  }
  submitting.value = true
  try {
    const turnId = await createTurn(topic.value.trim())
    if (turnId !== null) {
      void router.push(`/stream/${turnId}`)
    }
  } finally {
    submitting.value = false
  }
}

/**
 * 资料 → 计划：先建回合，再请求生成计划，成功后直接进入学习页。
 * 后端在模型不可用时会按资料顺序生成线性计划（planSource = 'materials'），
 * 所以没配密钥也能演示完整链路，只是入口处会提示"资料模式"。
 */
async function onGenerateFromMaterials(): Promise<void> {
  if (generating.value) {
    return
  }
  if (materialsError.value !== null) {
    toastError(materialsError.value)
    return
  }
  const items = materials.value
  if (items.length === 0) {
    toastInfo('先粘贴课程资料，每行一个知识点')
    return
  }
  generating.value = true
  try {
    const first = items[0]
    const subject = `围绕「${first.title}」的学习计划`.slice(0, TOPIC_MAX_LENGTH)
    const turnId = await createTurn(subject)
    if (turnId === null) {
      return
    }
    const derivedGoal =
      `按课程资料顺序掌握：${items.map((item) => item.title).join('、')}`.slice(0, 2000)
    const result = await generatePlan(turnId, goal.value.trim() || derivedGoal, items)
    if (result.ok && result.data) {
      toastSuccess(
        result.data.planSource === 'materials'
          ? `已按资料生成 ${result.data.nodeCount} 步计划（资料模式）`
          : `模型已生成 ${result.data.nodeCount} 步计划`
      )
    } else if (result.error?.code === 'PLAN_WHITELIST_MISSING') {
      toastError('课程白名单未配置，请先让教师配置 PLAN_NODE_WHITELIST')
    } else {
      toastError(result.error?.message ?? '计划生成失败，可在学习页重试')
    }
    void router.push(`/replay?turn=${encodeURIComponent(turnId)}`)
  } finally {
    generating.value = false
  }
}

async function focusNewPlan(which: 'materials' | 'topic' = 'materials'): Promise<void> {
  mode.value = which
  planStage.value = 1
  if (view.value !== 'weekly') {
    await router.replace('/weekly')
  }
  await nextTick()
  newPlanEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  if (which === 'materials') {
    materialsEl.value?.focus()
  } else {
    topicEl.value?.focus()
  }
}

function openTurn(turnId: string): void {
  void router.push(`/replay?turn=${encodeURIComponent(turnId)}`)
}

function openProfile(): void {
  void router.push('/profile')
}
</script>

<template>
  <section class="st-page">
    <header v-reveal class="st-greeting">
      <div class="st-greeting__body">
        <h1 class="st-greeting__title">
          <TextReveal :text="`${greeting}，${displayName}`" :step="26" />
        </h1>
        <p class="st-greeting__sub">
          {{
            pendingCount > 0
              ? `今天还有 ${pendingCount} 个任务，先完成最上面那个`
              : '今天的任务都完成了，去看看复盘'
          }}
        </p>
      </div>
      <div class="st-greeting__side">
        <span class="dash-stage">{{ stageLabel }}</span>
        <button class="st-greeting__avatar" type="button" aria-label="进入我的" @click="openProfile">
          {{ avatarText }}
        </button>
      </div>
    </header>

    <div class="st-content">
      <StreakCard v-show="view === 'today'" />

      <!-- 今日学习任务：最重要的一张卡 -->
      <section v-show="view === 'today'" v-reveal class="st-card dash-today">
        <div class="dash-today__head">
          <span class="dash-today__eyebrow">今日学习任务</span>
          <span class="st-tag" :class="statusTone">{{ statusLabel }}</span>
        </div>

        <template v-if="latestTurn">
          <h2 class="dash-today__title">{{ latestTurn.topic }}</h2>
          <p v-if="nextStep" class="dash-today__next">
            下一步 · 第 {{ nextStep.orderNo }} 步 {{ nodeTitle(nextStep.nodeRef) }}
          </p>
          <p v-else class="dash-today__next">
            全部步骤已完成{{ feedback ? '，已收到教师评价' : '，等待教师评价' }}
          </p>
          <div class="dash-progress">
            <div class="dash-progress__bar">
              <i :style="{ width: `${progressPercent}%` }"></i>
            </div>
            <span class="dash-progress__text">{{ stepsDone }} / {{ stepsTotal }} 步</span>
          </div>
          <button class="st-btn dash-today__cta" type="button" @click="openTurn(latestTurn.turnId)">
            {{ stepsDone > 0 ? '继续学习' : '开始今日任务' }}
            <van-icon name="arrow" />
          </button>
        </template>

        <template v-else>
          <h2 class="dash-today__title">今天还没有学习任务</h2>
          <p class="dash-today__next">从课程资料生成计划，系统会按薄弱点拆成可执行步骤。</p>
          <button class="st-btn dash-today__cta" type="button" @click="focusNewPlan('materials')">
            生成今日计划
          </button>
        </template>
      </section>

      <!-- 今日目标 / 已完成 / 待完成 -->
      <div v-show="view === 'today'" class="dash-stats">
        <div v-for="item in todayStats" :key="item.key" class="st-card dash-stat">
          <span class="dash-stat__value">
            <CountUp :value="item.value" />
            <small>{{ item.unit }}</small>
          </span>
          <span class="dash-stat__label">{{ item.label }}</span>
        </div>
      </div>

      <section v-show="view === 'weekly'" v-reveal class="st-card weekly-hero">
        <p class="weekly-hero__eyebrow">学习周报</p>
        <h2 class="weekly-hero__title">这一周，学得怎么样</h2>
        <p class="weekly-hero__desc">
          本周进度、AI 建议、教师反馈放在一页；看完就知道下一步做什么。
        </p>
      </section>

      <!-- 本周学习计划 -->
      <section v-show="view === 'weekly'" v-reveal class="st-card dash-week">
        <div class="st-card__head">
          <h2 class="st-card__title">本周学习计划</h2>
          <span class="st-card__extra">完成 {{ weekCompleted }} 步 · 提交 {{ weekSubmissions }} 份</span>
        </div>
        <div v-if="weekPoints.length > 0" class="dash-week__bars">
          <div
            v-for="point in weekPoints"
            :key="point.day"
            class="dash-week__col"
            :class="{ 'dash-week__col--zero': barPercent(point) === 0 }"
          >
            <div class="dash-week__track">
              <i :style="{ height: `${barPercent(point)}%` }"></i>
            </div>
            <span class="dash-week__day">{{ dayLabel(point.day) }}</span>
          </div>
        </div>
        <p v-else class="st-hint">开始第一个任务后，这里会显示最近 7 天的完成节奏。</p>
      </section>

      <!-- AI 学习建议 -->
      <section v-show="view === 'weekly'" v-reveal class="st-card dash-advice">
        <div class="dash-advice__head">
          <span class="dash-advice__icon">AI</span>
          <h2 class="st-card__title">AI 学习建议</h2>
          <span class="dash-advice__source">{{ adviceSourceLabel }}</span>
        </div>
        <p class="dash-advice__text">{{ adviceText }}</p>
        <button
          v-if="weakNodes.length > 0"
          class="st-btn st-btn--ghost st-btn--sm"
          type="button"
          @click="prefillWeakNodes"
        >
          针对薄弱点生成计划
        </button>
        <button
          class="st-btn st-btn--ghost st-btn--sm"
          type="button"
          :disabled="adviceLoading"
          @click="latestTurn && loadAdvice(latestTurn.turnId)"
        >
          {{ adviceLoading ? '生成中…' : '换一条建议' }}
        </button>
      </section>

      <!-- 教师反馈 -->
      <section v-show="view === 'weekly'" v-reveal class="st-card dash-feedback">
        <div class="st-card__head">
          <h2 class="st-card__title">教师反馈</h2>
          <span v-if="feedback?.score != null" class="dash-feedback__score">
            {{ feedback.score }} 分
          </span>
        </div>
        <p v-if="feedback?.comment" class="dash-feedback__text">{{ feedback.comment }}</p>
        <p v-else class="st-hint">教师确认评价后，评语与分数会出现在这里，并作为下一轮计划的依据。</p>
      </section>

      <!-- 最近学习 -->
      <div v-show="view === 'today'">
      <div v-reveal="60" class="st-section-head">
        <h2 class="st-section-title">最近学习</h2>
        <button class="st-section-more" type="button" @click="focusNewPlan('materials')">新建计划</button>
      </div>

      <label v-reveal="60" class="st-search">
        <van-icon name="search" />
        <input
          v-model="search"
          class="st-search__input"
          type="search"
          placeholder="搜索知识点或课程资料"
          aria-label="搜索最近学习"
        />
        <button
          v-if="search !== ''"
          class="st-search__clear"
          type="button"
          aria-label="清空搜索"
          @click.prevent="search = ''"
        >
          <van-icon name="clear" />
        </button>
      </label>

      <div v-if="filteredRecent.length > 0" class="st-grid-2">
        <button
          v-for="(item, index) in filteredRecent.slice(0, 4)"
          :key="item.turnId"
          v-tilt="4"
          v-reveal="index * 70"
          class="st-course"
          type="button"
          @click="openTurn(item.turnId)"
        >
          <span class="st-course__badge">
            <van-icon name="bookmark-o" />
          </span>
          <p class="st-course__title">{{ item.topic }}</p>
          <span class="st-course__meta">
            <span
              class="st-tag"
              :class="item.learningMode === 'after_class' ? 'st-tag--success' : 'st-tag--primary'"
            >
              {{ item.learningMode === 'after_class' ? '课后' : '课上' }}
            </span>
            <span>{{ formatTime(item.createdAt) }}</span>
          </span>
        </button>
      </div>

      <div v-else v-reveal class="st-card st-empty">
        <EmptyArt :variant="search !== '' ? 'search' : 'records'" />
        <p class="st-empty__title">
          {{ search !== '' ? '没有找到相关记录' : '还没有学习记录' }}
        </p>
        <p class="st-empty__desc">
          {{
            search !== ''
              ? '换个关键词试试，或新建一个学习计划。'
              : '从课程资料或一个主题开始，系统会生成可执行的步骤。'
          }}
        </p>
        <button class="st-btn st-btn--ghost st-btn--sm" type="button" @click="focusNewPlan('materials')">
          新建学习计划
        </button>
      </div>

      </div>

      <section v-show="view === 'weekly'" ref="newPlanEl" id="new-plan" v-reveal="40" class="st-card">
        <div class="st-card__head">
          <h2 class="st-card__title">新建学习计划</h2>
          <span class="st-card__extra">约 1 分钟</span>
        </div>

        <div class="plan-steps" aria-label="生成步骤">
          <div
            v-for="n in 3"
            :key="n"
            class="plan-step"
            :class="{ 'plan-step--active': planStage === n, 'plan-step--done': planStage > n }"
          >
            <span class="plan-step__dot">{{ planStage > n ? '✓' : n }}</span>
            <span class="plan-step__label">{{ ['学习基础', '学习目标', '生成方案'][n - 1] }}</span>
          </div>
        </div>

        <div v-if="planStage === 1">
          <div class="st-tabs taskboard-tabs" role="tablist">
            <button
              class="st-tab"
              :class="{ 'st-tab--active': mode === 'materials' }"
              type="button"
              role="tab"
              :aria-selected="mode === 'materials'"
              @click="mode = 'materials'"
            >
              课程资料生成
            </button>
            <button
              class="st-tab"
              :class="{ 'st-tab--active': mode === 'topic' }"
              type="button"
              role="tab"
              :aria-selected="mode === 'topic'"
              @click="mode = 'topic'"
            >
              直接输入主题
            </button>
          </div>

          <!-- 阶段 1：先讲清楚"AI 看到的基础" -->
          <div v-if="mode === 'materials'" class="taskboard-form">
            <div class="plan-basis">
              <p class="plan-basis__title">AI 先看你的基础</p>
              <p class="plan-basis__desc">
                已掌握 {{ masteredCount }} 个知识点<template v-if="weakNodes.length > 0">，薄弱 {{ weakNodes.length }} 个</template>。
              </p>
              <div v-if="weakNodes.length > 0" class="plan-basis__chips">
                <span v-for="node in weakNodes" :key="node.nodeRef" class="st-tag st-tag--warning">
                  {{ node.title ?? nodeRefLabel(node.nodeRef) }}
                </span>
              </div>
              <p v-else class="st-hint">还没有足够的学习证据，先从课程资料开始。</p>
            </div>

            <label class="st-field">
              <span class="st-field__label">课程资料</span>
              <textarea
                ref="materialsEl"
                v-model="materialsText"
                class="st-textarea"
                rows="5"
                placeholder="每行一个知识点，例如：二次函数基础&#10;也可填写 node_ref | 名称"
              ></textarea>
            </label>
            <p v-if="materialsError" class="st-error-text">{{ materialsError }}</p>
            <p v-else-if="materials.length > 0" class="st-tag st-tag--success taskboard-count">
              已识别 {{ materials.length }} / {{ MATERIALS_MAX_LINES }} 个知识点
            </p>
            <p class="st-hint">
              有模型密钥时由模型排布顺序与依赖；未配置时按粘贴顺序生成线性计划，并在学习页标注「资料模式」。
            </p>
            <button class="st-btn" type="button" @click="goStage2">下一步：设定目标</button>
          </div>

          <div v-else class="taskboard-form">
            <label class="st-field">
              <span class="st-field__label">学习主题</span>
              <input
                ref="topicEl"
                v-model="topic"
                class="st-input"
                type="text"
                :maxlength="TOPIC_MAX_LENGTH"
                placeholder="例如：机器学习基础"
              />
            </label>
            <label class="st-check">
              <input v-model="requireApproval" type="checkbox" />
              <span>计划生成后先由教师放行（可选，默认关闭）</span>
            </label>
            <button
              v-magnetic="6"
              class="st-btn"
              type="button"
              :disabled="!ready || submitting"
              @click="onSubmit"
            >
              <RippleLoader v-if="submitting" />
              {{ submitting ? '提交中…' : '开始学习' }}
            </button>
          </div>
        </div>

        <!-- 阶段 2：目标 -->
        <div v-else-if="planStage === 2" class="taskboard-form">
          <label class="st-field">
            <span class="st-field__label">学习目标</span>
            <textarea
              v-model="goal"
              class="st-textarea"
              rows="3"
              maxlength="2000"
              placeholder="例如：掌握二次函数图像与性质，能独立判断开口方向和最值"
            ></textarea>
          </label>
          <div class="plan-summary">
            <span class="plan-summary__label">知识点</span>
            <span class="plan-summary__value">{{ materials.length }} 个</span>
            <span class="plan-summary__label">预计步骤</span>
            <span class="plan-summary__value">{{ materials.length }} 步</span>
            <span class="plan-summary__label">针对性</span>
            <span class="plan-summary__value">
              {{ weakNodes.length > 0 ? `先补 ${weakNodes.length} 个薄弱点` : '按资料顺序推进' }}
            </span>
          </div>
          <div class="plan-actions">
            <button class="st-btn st-btn--ghost" type="button" @click="backStage">上一步</button>
            <button class="st-btn" type="button" @click="goStage3">下一步：确认方案</button>
          </div>
        </div>

        <!-- 阶段 3：AI 为什么这样排 + 放行开关 -->
        <div v-else class="taskboard-form">
          <div class="plan-why">
            <p class="plan-why__title">AI 为什么这样排</p>
            <ol class="plan-why__list">
              <li>根据前测与最近证据，识别出 {{ weakNodes.length }} 个薄弱点。</li>
              <li>按学习目标把 {{ materials.length }} 个知识点拆成步骤，先概念后练习。</li>
              <li>完成情况会写回进度；卡住时给提示、不直接给答案。</li>
            </ol>
          </div>
          <label class="st-check">
            <input v-model="requireApproval" type="checkbox" />
            <span>计划生成后先由教师放行（可选，默认关闭）</span>
          </label>
          <div class="plan-actions">
            <button class="st-btn st-btn--ghost" type="button" @click="backStage">上一步</button>
            <button
              v-magnetic="6"
              class="st-btn"
              type="button"
              :disabled="!ready || generating"
              @click="onGenerateFromMaterials"
            >
              <RippleLoader v-if="generating" />
              {{ generating ? '生成中…' : '生成我的计划' }}
            </button>
          </div>
        </div>
      </section>

    </div>
  </section>
</template>

<style scoped>
.taskboard-start {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  text-align: left;
  cursor: pointer;
}
.taskboard-start__icon {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: var(--st-primary-light);
  color: var(--st-primary);
  font-size: 22px;
}
.taskboard-start__main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.taskboard-start__title {
  font-size: 15px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.taskboard-start__desc {
  font-size: 12px;
  color: var(--st-text-secondary);
}
.taskboard-tabs {
  margin-bottom: 4px;
}
.plan-views {
  margin-top: 2px;
}
.plan-views__hint {
  margin: -4px 4px 0;
  color: var(--st-text-secondary);
  font-size: 11px;
}
.taskboard-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
}
.taskboard-count {
  width: fit-content;
}
.taskboard-pref {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  text-align: left;
  cursor: pointer;
}
.taskboard-pref__icon {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: var(--st-primary-light);
  color: var(--st-primary);
  font-size: 18px;
}
.taskboard-pref__main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
}
.taskboard-pref__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.taskboard-pref__desc {
  font-size: 12px;
  color: var(--st-text-secondary);
}
.st-search__input {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  color: var(--st-text-primary);
  font-size: 14px;
  outline: none;
}
.st-search__input::placeholder {
  color: #7fa8db;
}
.st-search__clear {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: none;
  background: transparent;
  color: #7fa8db;
  font-size: 16px;
  cursor: pointer;
}
.st-hero {
  width: 100%;
  border: none;
  text-align: left;
  cursor: pointer;
}

/* ---------------- 学习驾驶舱 ---------------- */
.st-greeting__side {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
}

.dash-stage {
  padding: 4px 10px;
  border: 1px solid rgba(40, 120, 229, 0.22);
  border-radius: 999px;
  background: var(--st-primary-light);
  color: var(--st-primary);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.weekly-hero {
  border: 1px solid rgba(40, 120, 229, 0.18);
  background:
    radial-gradient(circle at 100% 0%, rgba(40, 120, 229, 0.16), transparent 58%),
    var(--st-bg-card);
}
.weekly-hero__eyebrow {
  margin: 0;
  color: var(--st-primary);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.6px;
}
.weekly-hero__title {
  margin: 4px 0 0;
  color: var(--st-text-primary);
  font-size: 18px;
  font-weight: 700;
}
.weekly-hero__desc {
  margin: 0;
  color: var(--st-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}

.dash-today {
  display: flex;
  flex-direction: column;
  gap: 8px;
  border: 1px solid rgba(40, 120, 229, 0.18);
  background:
    radial-gradient(circle at 100% 0%, rgba(40, 120, 229, 0.12), transparent 55%),
    var(--st-bg-card);
}

.dash-today__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.dash-today__eyebrow {
  color: var(--st-primary);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.4px;
}

.dash-today__title {
  margin: 0;
  color: var(--st-text-primary);
  font-size: 18px;
  font-weight: 700;
  line-height: 1.4;
}

.dash-today__next {
  margin: 0;
  color: var(--st-text-regular);
  font-size: 13px;
}

.dash-progress {
  display: flex;
  align-items: center;
  gap: 10px;
}

.dash-progress__bar {
  flex: 1;
  height: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--st-primary-light);
}

.dash-progress__bar i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, #2878e5, #5aa0f2);
  transition: width 600ms var(--st-ease-decelerate);
}

.dash-progress__text {
  flex: none;
  color: var(--st-text-secondary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.dash-today__cta {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  width: 100%;
  margin-top: 2px;
}

.dash-stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.dash-stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 12px 10px;
  text-align: center;
}

.dash-stat__value {
  color: var(--st-text-primary);
  font-size: 22px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

.dash-stat__value small {
  margin-left: 2px;
  color: var(--st-text-secondary);
  font-size: 11px;
  font-weight: 500;
}

.dash-stat__label {
  color: var(--st-text-secondary);
  font-size: 11px;
}

.dash-week__bars {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  height: 104px;
  margin-top: 12px;
  border-bottom: 1px solid var(--st-border-lighter);
}

.dash-week__col {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  height: 100%;
}

.dash-week__track {
  display: flex;
  flex: 1;
  align-items: flex-end;
  width: 100%;
  overflow: hidden;
}

.dash-week__track i {
  display: block;
  width: 100%;
  min-height: 2px;
  border-radius: 6px 6px 0 0;
  background: linear-gradient(180deg, #5aa0f2, #2878e5);
  transition: height 600ms var(--st-ease-decelerate);
}

.dash-week__col--zero i {
  display: none;
}

.dash-week__day {
  color: var(--st-text-secondary);
  font-size: 10px;
  white-space: nowrap;
}

.dash-advice__head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.dash-advice__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  background: var(--st-primary);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
}

.dash-advice__source {
  margin-left: auto;
  color: var(--st-text-tertiary);
  font-size: 11px;
}
.dash-advice__text {
  margin: 0 0 10px;
  color: var(--st-text-regular);
  font-size: 13px;
  line-height: 1.7;
}

.dash-feedback__score {
  color: var(--st-primary);
  font-size: 20px;
  font-weight: 700;
}

.dash-feedback__text {
  margin: 8px 0 0;
  color: var(--st-text-regular);
  font-size: 13px;
  line-height: 1.7;
}

/* ---- 三段式计划 ---- */
.plan-steps {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 4px 0 12px;
}

.plan-step {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 6px;
  color: var(--st-text-secondary);
  font-size: 11px;
}

.plan-step__dot {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border: 1px solid var(--st-border-base);
  border-radius: 50%;
  background: #fff;
  color: var(--st-text-secondary);
  font-size: 11px;
  font-weight: 600;
}

.plan-step--active {
  color: var(--st-primary);
  font-weight: 600;
}

.plan-step--active .plan-step__dot {
  border-color: var(--st-primary);
  background: var(--st-primary);
  color: #fff;
}

.plan-step--done {
  color: var(--st-primary);
}

.plan-step--done .plan-step__dot {
  border-color: var(--st-primary);
  background: var(--st-primary-light);
  color: var(--st-primary);
}

.plan-basis {
  padding: 10px 12px;
  border-radius: 10px;
  background: #f7f9fc;
}

.plan-basis__title {
  margin: 0 0 4px;
  color: var(--st-text-primary);
  font-size: 13px;
  font-weight: 600;
}

.plan-basis__desc {
  margin: 0;
  color: var(--st-text-regular);
  font-size: 12px;
  line-height: 1.6;
}

.plan-basis__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.plan-summary {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 8px 12px;
  padding: 12px;
  border-radius: 10px;
  background: #f7f9fc;
}

.plan-summary__label {
  color: var(--st-text-secondary);
  font-size: 12px;
}

.plan-summary__value {
  color: var(--st-text-primary);
  font-size: 12px;
  font-weight: 600;
  text-align: right;
}

.plan-why {
  padding: 12px;
  border: 1px solid rgba(40, 120, 229, 0.16);
  border-radius: 10px;
  background: var(--st-primary-light);
}

.plan-why__title {
  margin: 0 0 6px;
  color: var(--st-primary);
  font-size: 13px;
  font-weight: 600;
}

.plan-why__list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding-left: 18px;
  color: var(--st-text-regular);
  font-size: 12px;
  line-height: 1.6;
}

.plan-actions {
  display: flex;
  gap: 8px;
}

.plan-actions .st-btn {
  flex: 1;
}

@media (prefers-reduced-motion: reduce) {
  .dash-progress__bar i,
  .dash-week__track i {
    transition: none;
  }
}
</style>
