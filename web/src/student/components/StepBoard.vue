<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { showConfirmDialog } from 'vant'
import 'vant/es/dialog/style'
import { toastError, toastInfo, toastSuccess } from '@/utils/toast'
import { nodeRefLabel } from '@/utils/labels'
import {
  completeTurnStep,
  fetchTurnSteps,
  startTurnStep,
  type TurnStep
} from '@/api/steps'
import { generatePlan, rejectPlan } from '@/api/planVersions'
import { fetchSubmissions } from '@/api/submissions'
import { fetchStudentEvaluation } from '@/api/evaluations'
import { listRecentTurns } from '@/stores/recentTurns'
import { useCelebrationStore } from '@/stores/celebration'
import AppIcon from '@/shared/components/AppIcon.vue'
import TurnChain from '@/shared/components/TurnChain.vue'
import KpMasteryCard from './KpMasteryCard.vue'

const props = defineProps<{ turnId: string }>()

const router = useRouter()
const celebration = useCelebrationStore()

const steps = ref<TurnStep[]>([])
const turnStatus = ref('')
const planVersion = ref<number | null>(null)
const loading = ref(props.turnId !== '')
const busy = ref(false)
const rejecting = ref(false)
const generating = ref(false)
const goal = ref('')
const generateNotice = ref('')
const message = ref('')
const revisionOpen = ref(false)
const revisionText = ref('')
const revisionSubmitted = ref(false)

const STATUS_LABELS: Record<string, string> = {
  PENDING: '待开始',
  RUNNING: '进行中',
  DONE: '已完成'
}

const TURN_STATUS_LABELS: Record<string, string> = {
  DRAFT: '草稿',
  PENDING_GATE: '待放行',
  READY: '可开始',
  RUNNING: '进行中',
  DONE: '已完成'
}

const ACTIVE_TURN_STATUSES = new Set(['READY', 'RUNNING'])

const current = computed<TurnStep | null>(() => {
  return (
    steps.value.find((step) => step.status === 'RUNNING') ??
    steps.value.find((step) => step.status === 'PENDING') ??
    null
  )
})

const doneCount = computed(() => steps.value.filter((step) => step.status === 'DONE').length)
const progressPercent = computed(() =>
  steps.value.length === 0 ? 0 : Math.round((doneCount.value / steps.value.length) * 100)
)

const canAct = computed(() => {
  return (
    current.value !== null &&
    ACTIVE_TURN_STATUSES.has(turnStatus.value) &&
    !busy.value
  )
})

const actionLabel = computed(() =>
  current.value?.status === 'RUNNING' ? '完成本步' : '开始本步'
)

const canReject = computed(
  () => turnStatus.value === 'PENDING_GATE' && !rejecting.value
)

/** 还没落过任何版本、回合又停在草稿：这时才需要"生成计划"。 */
const needsPlan = computed(
  () => planVersion.value === null && turnStatus.value === 'DRAFT' && !loading.value
)

/** 已经有过版本、却回到草稿：说明这一版被退回修订（旧版仍保留，可回滚）。 */
const rejectedPlan = computed(
  () => planVersion.value !== null && turnStatus.value === 'DRAFT'
)

const statusTone = computed(() => {
  const status = turnStatus.value
  if (status === 'DONE') {
    return 'st-tag--success'
  }
  if (status === 'PENDING_GATE') {
    return 'st-tag--warning'
  }
  if (status === 'RUNNING' || status === 'READY') {
    return 'st-tag--primary'
  }
  return 'st-tag--info'
})

async function onGenerate(): Promise<void> {
  if (generating.value) {
    return
  }
  const trimmed = goal.value.trim()
  if (trimmed === '') {
    toastInfo('先写下这次想学什么')
    return
  }
  generating.value = true
  generateNotice.value = ''
  const result = await generatePlan(props.turnId, trimmed)
  generating.value = false
  if (!result.ok) {
    if (result.error?.code === 'MODEL_UNAVAILABLE') {
      // 这一码不是"系统坏了"，是"还没配模型"：给配置指引，别弹红字报错。
      generateNotice.value =
        '未配置模型：生成计划需要 PLAN_MODEL_BASE_URL 与 PLAN_MODEL_API_KEY。配置后点"生成计划"重试；也可以等教师导入计划。'
      return
    }
    if (result.error?.code === 'PLAN_WHITELIST_MISSING') {
      generateNotice.value =
        '课程白名单未配置：这门课允许引用哪些知识点还没定义。请教师设置 PLAN_NODE_WHITELIST（逗号分隔）后再生成。'
      return
    }
    toastError(result.error?.message ?? '生成失败，请稍后重试')
    return
  }
  toastSuccess(
    `计划已生成（v${result.data?.planVersion ?? ''}，${result.data?.nodeCount ?? 0} 个节点）`
  )
  await load()
  // 生成后不再停留在执行页：学伴页统一承载 KP、提示、AI 与审批等待态。
  await router.replace({ path: '/replay', query: { turn: props.turnId } })
}

/** 待确认状态下学生可以否掉这一版计划：后端落新版本（PENDING）并记修订指令。 */
function openRevision(): void {
  if (!canReject.value) {
    return
  }
  revisionText.value = ''
  revisionOpen.value = true
}

async function onReject(): Promise<void> {
  if (!canReject.value) {
    return
  }
  const reason = revisionText.value.trim()
  if (reason === '') {
    toastInfo('请写明修订要求')
    return
  }
  rejecting.value = true
  const result = await rejectPlan(props.turnId, reason)
  rejecting.value = false
  if (!result.ok) {
    toastError(result.error?.message ?? '提交失败，请稍后重试')
    await load()
    return
  }
  revisionOpen.value = false
  revisionSubmitted.value = true
  toastSuccess(`已提交修订请求 v${result.data?.version ?? ''}，等待生效`)
  await load()
}

async function load(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  loading.value = true
  const result = await fetchTurnSteps(props.turnId)
  loading.value = false
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '执行图加载失败'
    return
  }
  message.value = ''
  steps.value = result.data.steps
  turnStatus.value = result.data.turnStatus
  planVersion.value = result.data.planVersion
  if (props.turnId !== '' && goal.value.trim() === '') {
    // 回合详情接口不带主题，只能从本机最近记录里取（取不到就留空让学生自己写）。
    const recent = listRecentTurns().find((item) => item.turnId === props.turnId)
    goal.value = recent?.topic ?? ''
  }
  void loadChain()
}

/** 链路进度条用的提交数 / 评价分（与步骤数据并行取，失败就显示"—"）。 */
const submissionCount = ref<number | null>(null)
const evaluationScore = ref<number | null>(null)

async function loadChain(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  const [submissions, evaluation] = await Promise.all([
    fetchSubmissions(props.turnId),
    fetchStudentEvaluation(props.turnId)
  ])
  submissionCount.value = submissions.ok ? submissions.data?.total ?? 0 : null
  evaluationScore.value = evaluation.ok ? evaluation.data?.score ?? null : null
}

async function onAct(): Promise<void> {
  const step = current.value
  if (step === null || !canAct.value) {
    return
  }
  const wasFinished = steps.value.length > 0 && steps.value.every((item) => item.status === 'DONE')
  const completing = step.status === 'RUNNING'
  if (completing) {
    try {
      await showConfirmDialog({
        title: '完成本步',
        message: `确认完成「${step.nodeTitle || nodeRefLabel(step.nodeRef)}」？完成后会推进到下一步，并写入学习记录。`,
        confirmButtonText: '完成本步',
        cancelButtonText: '再想想'
      })
    } catch {
      return
    }
  }
  busy.value = true
  const result = completing
    ? await completeTurnStep(props.turnId, step.orderNo)
    : await startTurnStep(props.turnId, step.orderNo)
  busy.value = false
  if (!result.ok) {
    toastError(result.error?.message ?? '操作失败')
    // 409 常因游标过期：统一重新拉一次，让界面回到服务端事实。
    await load()
    return
  }
  if (completing) {
    celebration.celebrate({
      title: '太棒了！',
      detail: `完成第 ${step.orderNo} 步`,
      tone: 'step'
    })
  }
  await load()
  const allDone = steps.value.length > 0 && steps.value.every((item) => item.status === 'DONE')
  if (!wasFinished && allDone) {
    celebration.celebrate({
      title: '全部完成！',
      detail: '执行图已走完，去提交一份复盘吧',
      tone: 'finish'
    })
  }
}

onMounted(() => {
  void load()
})
watch(
  () => props.turnId,
  () => {
    steps.value = []
    turnStatus.value = ''
    focusedRef.value = ''
    void load()
  }
)

const focusedRef = ref<string>('')
const rowRefs = new Map<string, HTMLElement>()

function setRowRef(nodeRef: string, element: unknown): void {
  if (element instanceof HTMLElement) {
    rowRefs.set(nodeRef, element)
  }
}

/**
 * 供知识地图调用：点节点后把执行图滚到对应步骤并短暂高亮。
 * 没找到对应步骤（比如该节点还没进计划）时静默返回，不打断阅读。
 */
function focusNode(nodeRef: string): void {
  focusedRef.value = nodeRef
  const target = rowRefs.get(nodeRef)
  if (target !== undefined) {
    target.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
}

defineExpose({
  focusNode,
  activate: onAct,
  canAct,
  actionLabel,
  busy,
  hasCurrent: computed(() => current.value !== null)
})
</script>

<template>
  <section class="st-card step-board">
    <TurnChain
      class="step-board__chain"
      flat
      :version="planVersion"
      :status="turnStatus"
      :steps-done="doneCount"
      :steps-total="steps.length"
      :submission-count="submissionCount"
      :score="evaluationScore"
    />

    <div class="st-card__head step-board__head">
      <h3 class="st-card__title">执行图</h3>
      <span class="st-tag" :class="statusTone">
        {{ TURN_STATUS_LABELS[turnStatus] ?? (turnStatus || '加载中') }}
      </span>
    </div>

    <section v-if="rejectedPlan" class="st-gate-card st-gate-card--rejected">
      <div class="st-gate-card__head">
        <AppIcon name="draft" class="st-gate-card__icon" />
        <p class="st-gate-card__title">计划已退回修订（v{{ planVersion }}）</p>
      </div>
      <p class="st-gate-card__desc">
        修订要求已提交，新版本生成后会再次进入待确认；教师代改后重新放行，执行图才会展开。
        之前的版本不会被删除，教师端可以随时回滚。
      </p>
    </section>

    <section v-if="turnStatus === 'PENDING_GATE'" class="st-gate-card">
      <div class="st-gate-card__head">
        <AppIcon name="lock" class="st-gate-card__icon" />
        <p class="st-gate-card__title">计划待教师确认</p>
      </div>
      <p class="st-gate-card__desc">
        计划已提交，教师放行后会展开成步骤。不同意就提修订，系统会生成新版本，不会直接覆盖这一版。
      </p>
      <p v-if="revisionSubmitted" class="st-gate-card__note">
        修订已提交：教师会看到你的修订要求，新版本生成后会再次进入待确认。
      </p>
      <div v-if="revisionOpen" class="step-board__revision">
        <textarea
          v-model="revisionText"
          class="st-textarea"
          rows="3"
          maxlength="500"
          placeholder="例如：第二步太跳跃，希望先补一个例题；第三节内容可以删掉。"
        ></textarea>
        <div class="st-btn-row">
          <button class="st-btn st-btn--ghost" type="button" @click="revisionOpen = false">
            取消
          </button>
          <button class="st-btn" type="button" :disabled="rejecting" @click="onReject">
            {{ rejecting ? '提交中…' : '提交修订' }}
          </button>
        </div>
      </div>
      <button
        v-else
        class="st-btn st-btn--ghost st-btn--sm"
        type="button"
        :disabled="!canReject"
        @click="openRevision"
      >
        计划不合适，提修订
      </button>
    </section>

    <div v-if="steps.length > 0" class="step-board__progress">
      <div class="step-board__progress-head">
        <span>已完成 {{ doneCount }} / {{ steps.length }} 步</span>
        <span class="step-board__percent">{{ progressPercent }}%</span>
      </div>
      <div class="step-board__bar">
        <span
          class="step-board__bar-fill"
          :style="{ transform: `scaleX(${progressPercent / 100})` }"
        ></span>
      </div>
    </div>

    <div v-if="loading && steps.length === 0" class="step-board__skeleton" aria-hidden="true">
      <span class="st-skeleton st-skeleton--line"></span>
      <span class="st-skeleton st-skeleton--line"></span>
      <span class="st-skeleton st-skeleton--line"></span>
    </div>

    <p v-if="message" class="step-board__empty">{{ message }}</p>
    <p v-else-if="steps.length === 0 && !needsPlan && !loading" class="step-board__empty">
      还没有执行图：计划被教师放行后会按拓扑序展开成步骤。
    </p>

    <section v-if="needsPlan" class="step-board__generate">
      <p class="step-board__generate-title">还没有学习计划</p>
      <p class="step-board__generate-hint">
        写下这次的目标，AI 生成一版可校验的计划；它先停在待确认，教师放行后才展开成步骤。
      </p>
      <textarea
        v-model="goal"
        class="st-textarea"
        rows="2"
        maxlength="2000"
        placeholder="例如：两周内学会二次函数的图像与性质，基础一般"
      ></textarea>
      <button class="st-btn st-btn--sm" type="button" :disabled="generating" @click="onGenerate">
        {{ generating ? '生成中…' : '生成计划' }}
      </button>
      <p v-if="generateNotice" class="step-board__generate-notice">
        {{ generateNotice }}
      </p>
    </section>

    <KpMasteryCard
      v-if="current !== null"
      :turn-id="turnId"
      :order-no="current.orderNo"
      :node-ref="current.nodeRef"
      :node-title="current.nodeTitle"
      :step-status="current.status"
    />

    <ol v-if="steps.length > 0" class="step-board__list">
      <li
        v-for="step in steps"
        :key="step.stepId"
        :ref="(element) => setRowRef(step.nodeRef, element)"
        class="step-board__item"
        :class="[
          `step-board__item--${step.status.toLowerCase()}`,
          { 'step-board__item--focused': step.nodeRef === focusedRef }
        ]"
      >
        <span class="step-board__order">
          <AppIcon v-if="step.status === 'DONE'" name="check" />
          <template v-else>{{ step.orderNo }}</template>
        </span>
        <span class="step-board__main">
          <span class="step-board__title">{{ step.nodeTitle || nodeRefLabel(step.nodeRef) }}</span>
          <span class="step-board__step-status">{{ STATUS_LABELS[step.status] ?? step.status }}</span>
        </span>
        <AppIcon
          v-if="step.status === 'RUNNING'"
          name="arrowRight"
          class="step-board__running-arrow"
        />
      </li>
    </ol>

    <p v-if="steps.length > 0 && current === null" class="step-board__hint">
      执行图已全部完成，可以到「提交」写下复盘，或回到课后模式查看评价。
    </p>
  </section>
</template>

<style scoped>
.step-board__head {
  align-items: center;
}
.step-board__progress {
  margin-bottom: 12px;
}
.step-board__progress-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
  color: var(--st-text-secondary);
  font-size: 12px;
}
.step-board__percent {
  color: var(--st-primary);
  font-weight: 600;
}
.step-board__bar {
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--st-info-light);
}
.step-board__chain {
  margin-bottom: 12px;
}
.step-board__bar-fill {
  display: block;
  width: 100%;
  height: 100%;
  border-radius: 3px;
  background: var(--st-primary);
  transform: scaleX(0);
  transform-origin: left center;
  transition: transform var(--st-duration-slow) var(--st-ease-decelerate);
}
.step-board__skeleton {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 14px 0;
}
.step-board__list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.step-board__item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--st-border-lighter);
}
.step-board__item:last-child {
  border-bottom: none;
}
.step-board__item--focused {
  border-radius: 8px;
  background: var(--st-warning-light);
}
.step-board__item--done .step-board__title,
.step-board__item--done .step-board__ref {
  color: var(--st-text-secondary);
  text-decoration: line-through;
}
.step-board__order {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: var(--st-info-light);
  color: var(--st-text-secondary);
  font-size: 12px;
  font-weight: 600;
}
.step-board__item--done .step-board__order {
  background: var(--st-success-light);
  color: var(--st-success);
  animation: st-check-pop var(--st-duration-base) var(--st-ease-decelerate) both;
}
.step-board__item--running .step-board__order {
  background: var(--st-primary);
  color: #fff;
  animation: step-breathe 2.4s var(--st-ease-standard) infinite;
}
/* "现在轮到这一步"的信号：序号圆缓慢呼吸一次 2.4s，幅度很小，不抢阅读。 */
@keyframes step-breathe {
  0%,
  100% {
    transform: scale(1);
    box-shadow: 0 0 0 0 rgba(64, 158, 255, 0.24);
  }
  50% {
    transform: scale(1.06);
    box-shadow: 0 0 0 6px rgba(64, 158, 255, 0);
  }
}
/* 当前步骤只强调一次：浅蓝底 600ms 淡出，不循环呼吸；不回填终态，避免压掉聚焦底色。 */
.step-board__item--running {
  animation: st-highlight-once 600ms var(--st-ease-standard);
}
.step-board__main {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}
.step-board__title {
  overflow: hidden;
  color: var(--st-text-primary);
  font-size: 14px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.step-board__ref {
  flex: none;
  color: var(--st-text-tertiary);
  font-size: 10px;
}
.step-board__step-status {
  flex: none;
  color: var(--st-text-secondary);
  font-size: 12px;
}
.step-board__item--running .step-board__step-status {
  color: var(--st-primary);
  font-weight: 500;
}
.step-board__running-arrow {
  flex: none;
  color: var(--st-primary);
}
.step-board__empty,
.step-board__hint {
  margin: 10px 0;
  color: var(--st-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}
.step-board__generate {
  padding: 14px;
  border: 1px dashed var(--st-primary);
  border-radius: 12px;
  background: var(--st-primary-light);
}
.step-board__generate-title {
  margin: 0;
  color: var(--st-text-primary);
  font-size: 14px;
  font-weight: 600;
}
.step-board__generate-hint {
  margin: 6px 0 10px;
  color: var(--st-text-regular);
  font-size: 12px;
  line-height: 1.6;
}
.step-board__generate .st-textarea {
  margin-bottom: 10px;
}
.step-board__generate .st-btn {
  width: 100%;
}
.step-board__generate-notice {
  margin: 10px 0 0;
  padding: 8px 10px;
  border: 1px solid #f5dab1;
  border-radius: 8px;
  background: var(--st-warning-light);
  color: var(--st-warning);
  font-size: 12px;
  line-height: 1.6;
}
.st-gate-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 4px 0 14px;
  padding: 12px 14px;
  background: var(--st-warning-light);
  border: 1px solid #f5dab1;
  border-radius: 12px;
  animation: st-rise-in var(--st-duration-slow) var(--st-ease-decelerate) both;
}
@keyframes gate-icon-pulse {
  0%,
  100% {
    transform: scale(1);
  }
  50% {
    transform: scale(1.15);
  }
}
.st-gate-card__icon {
  color: var(--st-warning);
  font-size: 16px;
  animation: gate-icon-pulse 600ms var(--st-ease-standard) 1 both;
}
.st-gate-card__head {
  display: flex;
  align-items: center;
  gap: 6px;
}
.st-gate-card__icon {
  color: var(--st-warning);
  font-size: 16px;
}
.st-gate-card__title {
  margin: 0;
  color: var(--st-warning);
  font-size: 14px;
  font-weight: 600;
}
.st-gate-card__desc {
  margin: 0;
  color: var(--st-text-regular);
  font-size: 12px;
  line-height: 1.65;
}
.st-gate-card .st-btn {
  align-self: flex-start;
}
.st-gate-card .st-btn-row {
  display: flex;
  gap: 8px;
  width: 100%;
}
.st-gate-card .st-btn-row .st-btn {
  flex: 1;
  align-self: stretch;
}
.st-gate-card--rejected {
  border-color: #fde2e2;
  background: var(--st-danger-light);
}
.st-gate-card--rejected .st-gate-card__icon,
.st-gate-card--rejected .st-gate-card__title {
  color: var(--st-danger);
}
.st-gate-card__note {
  margin: 0;
  padding: 6px 8px;
  border-radius: 8px;
  background: #fff;
  color: var(--st-danger);
  font-size: 12px;
  line-height: 1.6;
}
.step-board__revision {
  display: flex;
  flex-direction: column;
  gap: 10px;
  animation: st-rise-in var(--st-duration-base) var(--st-ease-decelerate) both;
}
.step-board__revision .st-textarea {
  background: #fff;
}
</style>
