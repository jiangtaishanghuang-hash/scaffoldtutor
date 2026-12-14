<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showConfirmDialog } from 'vant'
import 'vant/es/dialog/style'
import { toastError, toastInfo, toastSuccess } from '@/utils/toast'
import { sleep } from '@/utils/timing'
import { nodeRefLabel } from '@/utils/labels'
import {
  approvePlan,
  createPlanVersion,
  fetchCurrentPlan,
  fetchPlanDiff,
  fetchPlanVersions,
  fetchTeacherTurns,
  rejectPlan,
  rollbackPlanVersion,
  type CurrentPlan,
  type PlanDiff,
  type PlanMode,
  type PlanVersion,
  type TeacherTurn
} from '@/api/planVersions'
import { buildLoginRedirect } from '@/auth/redirect'
import { useAuthStore } from '@/stores/auth'
import { fetchTurnSteps } from '@/api/steps'
import PlanDiffPanel from '@/teacher/components/PlanDiffPanel.vue'
import PlanDagView from '@/teacher/components/PlanDagView.vue'
import PlanTimeline from '@/teacher/components/PlanTimeline.vue'
import TurnHeatmap from '@/teacher/components/TurnHeatmap.vue'
import PathAdjustmentPanel from '@/teacher/components/PathAdjustmentPanel.vue'
import PlanVersionStrip from '@/teacher/components/PlanVersionStrip.vue'
import TurnChain from '@/shared/components/TurnChain.vue'
import KnowledgeMap from '@/student/components/KnowledgeMap.vue'
import AppIcon from '@/shared/components/AppIcon.vue'
import EmptyArt from '@/shared/components/EmptyArt.vue'
import RippleLoader from '@/shared/components/RippleLoader.vue'

type ListTab = 'pending' | 'approved' | 'rejected' | 'all'
type DetailTab = 'structure' | 'diff' | 'timeline' | 'path'
type View = 'list' | 'detail'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const PAGE_SIZE = 8

const view = ref<View>('list')
const activeTab = ref<ListTab>('all')
const detailTab = ref<DetailTab>('structure')
const keyword = ref('')
const page = ref(1)

const turns = ref<TeacherTurn[]>([])
const turnsLoading = ref(true)
const selected = ref<TeacherTurn | null>(null)
const peekTurn = ref<TeacherTurn | null>(null)
/** 时间轴点事件后在计划结构里高亮的知识点；没有 node_ref 的事件置空。 */
const activeNodeRef = ref('')
/** 命中的步骤序号（用于在卡片上标"第 N 步"）。 */
const activeOrderNo = ref<number | null>(null)
/** 本回合执行图：order_no → node_ref，用于只有 order_no 的事件反查节点。 */
const nodeRefByOrder = ref(new Map<number, string>())
/** 节点 → 该节点的步骤序号列表，卡片上显示"第 1–2 步"。 */
const ordersByRef = ref(new Map<string, number[]>())

function onTimelineSelect(payload: { nodeRef: string | null; orderNo: number | null }): void {
  const resolved =
    payload.nodeRef ?? (payload.orderNo === null ? null : nodeRefByOrder.value.get(payload.orderNo) ?? null)
  activeOrderNo.value = payload.orderNo
  if (resolved === null) {
    activeNodeRef.value = ''
    return
  }
  // 同一个节点连续点两次也要重新触发滚动：先清空再赋值
  activeNodeRef.value = ''
  void Promise.resolve().then(() => {
    activeNodeRef.value = resolved
  })
}
const versions = ref<PlanVersion[]>([])
const currentPlan = ref<CurrentPlan | null>(null)
const detailLoading = ref(false)
const submitting = ref(false)
const approving = ref(false)
const rejecting = ref(false)
const rollbackTarget = ref<PlanVersion | null>(null)
/** 刚放行成功的行：非"待放行"页签下绿底强调一次。 */
const flashRowId = ref('')
/** "待放行"页签里刚放行的行：先淡出 180ms，再随刷新消失。 */
const leavingRowId = ref('')

function flashRow(id: string): void {
  flashRowId.value = id
  window.setTimeout(() => {
    if (flashRowId.value === id) {
      flashRowId.value = ''
    }
  }, 900)
}

const diff = ref<PlanDiff | null>(null)
const diffLoading = ref(false)
const diffErrorText = ref('')
const fromVersion = ref<number | null>(null)
const toVersion = ref<number | null>(null)
const diffSeq = ref(0)

const canCompare = computed(() => versions.value.length >= 2)

const mode = ref<PlanMode>('suggest')
const planJson = ref('')
const reason = ref('')

const pendingTurns = computed(() =>
  turns.value.filter((turn) => turn.status === 'PENDING_GATE')
)
const approvedTurns = computed(() =>
  turns.value.filter((turn) =>
    ['READY', 'RUNNING', 'DONE'].includes(turn.status)
  )
)
/** 已驳回：计划已生成又回到草稿态的回合（plan_version 仍在）。 */
const rejectedTurns = computed(() =>
  turns.value.filter(
    (turn) => turn.status === 'DRAFT' && turn.planVersion !== null
  )
)

const tabItems = computed(() => [
  { key: 'all' as const, label: '全部', count: turns.value.length },
  { key: 'pending' as const, label: '待放行', count: pendingTurns.value.length },
  { key: 'approved' as const, label: '已放行', count: approvedTurns.value.length },
  { key: 'rejected' as const, label: '已驳回', count: rejectedTurns.value.length }
])

const filteredTurns = computed(() => {
  const text = keyword.value.trim().toLowerCase()
  const source =
    activeTab.value === 'pending'
      ? pendingTurns.value
      : activeTab.value === 'approved'
        ? approvedTurns.value
        : activeTab.value === 'rejected'
          ? rejectedTurns.value
          : turns.value
  if (text === '') {
    return source
  }
  return source.filter(
    (turn) =>
      turn.studentName.toLowerCase().includes(text) ||
      turn.topic.toLowerCase().includes(text)
  )
})

const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredTurns.value.length / PAGE_SIZE))
)
const pagedTurns = computed(() => {
  const current = Math.min(page.value, totalPages.value)
  return filteredTurns.value.slice(
    (current - 1) * PAGE_SIZE,
    current * PAGE_SIZE
  )
})
const pageNumbers = computed(() => {
  const total = totalPages.value
  const current = Math.min(page.value, total)
  const start = Math.max(1, Math.min(current - 2, total - 4))
  const end = Math.min(total, start + 4)
  const numbers: number[] = []
  for (let index = start; index <= end; index += 1) {
    numbers.push(index)
  }
  return numbers
})

function statusLabel(status: string): string {
  if (status === 'PENDING_GATE') return '待放行'
  if (status === 'READY') return '已放行'
  if (status === 'RUNNING') return '进行中'
  if (status === 'DONE') return '已完成'
  if (status === 'DRAFT') return '草稿'
  return status
}

function statusTone(status: string): string {
  if (status === 'PENDING_GATE') return 'tch-tag--orange'
  if (status === 'READY') return 'tch-tag--blue'
  if (status === 'RUNNING') return 'tch-tag--green'
  if (status === 'DONE') return 'tch-tag--gray'
  return 'tch-tag--gray'
}

function formatTime(value: string | null): string {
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

function failMessage(status: number, fallback: string): string {
  if (status === 403) return '当前账号无权执行该操作'
  if (status === 404) return '未找到相关记录'
  if (status === 409) return '计划版本冲突，请刷新后重试'
  if (status === 422) return '提交内容不合规，请检查后重试'
  return fallback
}

function handleAuth(status: number): boolean {
  if (status === 401) {
    auth.clear()
    void router.replace(buildLoginRedirect(route.fullPath))
    return true
  }
  return false
}

function defaultVersionPair(): { from: number | null; to: number | null } {
  const list = versions.value
  if (list.length === 0) {
    return { from: null, to: null }
  }
  let maxVersion = list[0].version
  for (const item of list) {
    if (item.version > maxVersion) {
      maxVersion = item.version
    }
  }
  const target = currentPlan.value?.planVersion ?? maxVersion
  let source: number | null = null
  for (const item of list) {
    if (item.version < target && (source === null || item.version > source)) {
      source = item.version
    }
  }
  return { from: source ?? target, to: target }
}

function diffFailMessage(status: number): string {
  if (status === 403) {
    return '当前账号无权执行该操作'
  }
  if (status === 404) {
    return '未找到相关记录'
  }
  if (status === 422) {
    return '提交内容不合规，请检查后重试'
  }
  return '差异比对失败，请稍后重试'
}

async function loadDiff(): Promise<void> {
  const turn = selected.value
  const from = fromVersion.value
  const to = toVersion.value
  if (turn === null || from === null || to === null || !canCompare.value) {
    return
  }
  diffSeq.value += 1
  const seq = diffSeq.value
  diffLoading.value = true
  diffErrorText.value = ''

  const result = await fetchPlanDiff(turn.turnId, from, to)
  if (seq !== diffSeq.value) {
    return
  }
  diffLoading.value = false

  if (result.ok && result.data) {
    diff.value = result.data
    return
  }

  diff.value = null
  if (handleAuth(result.status)) {
    return
  }
  diffErrorText.value = diffFailMessage(result.status)
}

function applyDeepLink(): boolean {
  const raw = route.query.turn
  const turnId = typeof raw === 'string' ? raw : ''
  if (turnId === '') {
    return false
  }
  const turn = turns.value.find((item) => item.turnId === turnId)
  if (!turn) {
    return false
  }
  view.value = 'detail'
  detailTab.value = 'structure'
  void selectTurn(turn)
  return true
}

async function loadTurns(): Promise<void> {
  turnsLoading.value = true
  const result = await fetchTeacherTurns()
  turnsLoading.value = false
  if (result.ok) {
    turns.value = result.data ?? []
    if (turns.value.length === 0) {
      return
    }
    if (applyDeepLink()) {
      return
    }
    const keep = selected.value
    if (keep && turns.value.some((item) => item.turnId === keep.turnId)) {
      await selectTurn(turns.value.find((item) => item.turnId === keep.turnId) ?? keep)
    }
    return
  }
  if (!handleAuth(result.status)) {
    toastError(failMessage(result.status, '回合列表加载失败'))
  }
}

async function selectTurn(turn: TeacherTurn): Promise<void> {
  selected.value = turn
  detailLoading.value = true
  versions.value = []
  currentPlan.value = null
  planJson.value = ''
  diff.value = null
  diffErrorText.value = ''
  diffLoading.value = false
  diffSeq.value += 1
  fromVersion.value = null
  toVersion.value = null
  activeNodeRef.value = ''
  activeOrderNo.value = null
  nodeRefByOrder.value = new Map()
  ordersByRef.value = new Map()
  chainDone.value = 0
  chainTotal.value = 0
  rollbackTarget.value = null

  const [versionResult, planResult, stepsResult] = await Promise.all([
    fetchPlanVersions(turn.turnId),
    fetchCurrentPlan(turn.turnId),
    fetchTurnSteps(turn.turnId)
  ])
  detailLoading.value = false

  if (stepsResult.ok && stepsResult.data) {
    const byOrder = new Map<number, string>()
    const byRef = new Map<string, number[]>()
    for (const step of stepsResult.data.steps) {
      byOrder.set(step.orderNo, step.nodeRef)
      const orders = byRef.get(step.nodeRef) ?? []
      orders.push(step.orderNo)
      byRef.set(step.nodeRef, orders)
    }
    nodeRefByOrder.value = byOrder
    ordersByRef.value = byRef
    chainTotal.value = stepsResult.data.steps.length
    chainDone.value = stepsResult.data.steps.filter((step) => step.status === 'DONE').length
  }

  if (versionResult.ok && versionResult.data) {
    versions.value = versionResult.data.versions
  } else if (handleAuth(versionResult.status)) {
    return
  }
  if (planResult.ok && planResult.data) {
    currentPlan.value = planResult.data
  }

  const pair = defaultVersionPair()
  fromVersion.value = pair.from
  toVersion.value = pair.to
  if (canCompare.value) {
    await loadDiff()
  }
}

function openDetail(turn: TeacherTurn): void {
  peekTurn.value = null
  view.value = 'detail'
  detailTab.value = 'structure'
  page.value = 1
  void selectTurn(turn)
}

function openPeek(turn: TeacherTurn): void {
  peekTurn.value = turn
  void selectTurn(turn)
}

function openPeekDetail(): void {
  const turn = peekTurn.value
  if (turn !== null) {
    openDetail(turn)
  }
}

function backToList(): void {
  view.value = 'list'
  peekTurn.value = null
  if (typeof route.query.turn === 'string') {
    void router.replace({ path: route.path })
  }
}

function switchTab(tab: ListTab): void {
  activeTab.value = tab
  page.value = 1
}

function focusAdjustForm(): void {
  detailTab.value = 'path'
  void Promise.resolve().then(() => {
    document.getElementById('plan-adjust-form')?.scrollIntoView({
      behavior: 'smooth',
      block: 'start'
    })
  })
}

async function refreshAfterApprove(turnId: string): Promise<void> {
  const fresh = await fetchTeacherTurns()
  if (!fresh.ok) {
    return
  }
  turns.value = fresh.data ?? []
  const current = turns.value.find((item) => item.turnId === turnId)
  if (current) {
    await selectTurn(current)
  }
}

async function approve(): Promise<void> {
  const turn = selected.value
  if (turn === null || approving.value) {
    return
  }

  if (currentPlan.value === null) {
    toastInfo('计划内容还在加载，请稍后再放行')
    return
  }
  const nodes = currentPlan.value.nodes
  const nodeText = nodes.length > 0
    ? nodes.map((node) => node.title ?? nodeRefLabel(node.nodeRef)).join('、')
    : '暂无节点'

  try {
    await showConfirmDialog({
      title: '放行计划',
      message: `放行 ${turn.studentName} 的「${turn.topic}」？计划节点：${nodeText}。放行后按当前待生效版本展开执行图。`,
      confirmButtonText: '已核对，放行',
      cancelButtonText: '再看一眼'
    })
  } catch {
    return
  }

  approving.value = true
  const result = await approvePlan(turn.turnId)
  approving.value = false

  if (result.ok && result.data) {
    toastSuccess(`已放行 v${result.data.planVersion ?? '—'}，展开 ${result.data.stepsCreated} 步`)
    // 从抽屉里放行的，放完就收起抽屉，让教师看到列表里的结果。
    peekTurn.value = null
    if (activeTab.value === 'pending') {
      leavingRowId.value = turn.turnId
      await sleep(180)
      await refreshAfterApprove(turn.turnId)
      leavingRowId.value = ''
    } else {
      flashRow(turn.turnId)
      await refreshAfterApprove(turn.turnId)
    }
    return
  }
  if (!handleAuth(result.status)) {
    toastError(failMessage(result.status, '放行失败，请稍后重试'))
  }
}

async function rejectFromRow(turn: TeacherTurn): Promise<void> {
  await selectTurn(turn)
  await rejectCurrentPlan()
}

async function rejectCurrentPlan(): Promise<void> {
  const turn = selected.value
  if (turn === null || rejecting.value) {
    return
  }

  try {
    await showConfirmDialog({
      title: '驳回计划',
      message: `驳回 ${turn.studentName} 的「${turn.topic}」？驳回后回合回到草稿，学生需要重新生成，教师再放行。`,
      confirmButtonText: '驳回',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }

  rejecting.value = true
  const result = await rejectPlan(turn.turnId, '教师驳回：请按课堂目标重新生成')
  rejecting.value = false

  if (result.ok) {
    toastSuccess('已驳回，学生可重新生成')
    peekTurn.value = null
    await refreshAfterApprove(turn.turnId)
    return
  }
  if (!handleAuth(result.status)) {
    toastError(failMessage(result.status, '驳回失败，请稍后重试'))
  }
}

async function onPathApplied(): Promise<void> {
  const turn = selected.value
  if (turn !== null) {
    await selectTurn(turn)
    toastInfo('路径审批结果和计划版本已刷新')
  }
}

function parsePlan(): Record<string, unknown> | null {
  const text = planJson.value.trim()
  if (text === '') {
    toastInfo('请填写计划 JSON（nodes / dependencies）')
    return null
  }
  try {
    const parsed: unknown = JSON.parse(text)
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      toastError('计划必须是一个 JSON 对象')
      return null
    }
    return parsed as Record<string, unknown>
  } catch {
    toastError('计划 JSON 解析失败，请检查格式')
    return null
  }
}

async function submit(): Promise<void> {
  const turn = selected.value
  if (turn === null || submitting.value) {
    return
  }
  const plan = parsePlan()
  if (plan === null) {
    return
  }
  const trimmed = reason.value.trim()
  if (mode.value === 'direct' && trimmed === '') {
    toastInfo('代改必须填写理由')
    return
  }

  submitting.value = true
  const result = await createPlanVersion(turn.turnId, {
    mode: mode.value,
    plan,
    reason: trimmed === '' ? undefined : trimmed
  })
  submitting.value = false

  if (result.ok && result.data) {
    toastSuccess(
      mode.value === 'suggest'
        ? `已提交建议 v${result.data.version}，待采纳`
        : `已代改 v${result.data.version}，放行时生效`
    )
    planJson.value = ''
    reason.value = ''
    await selectTurn(turn)
    return
  }
  if (!handleAuth(result.status)) {
    toastError(failMessage(result.status, '提交失败，请稍后重试'))
  }
}

function askRollback(target: PlanVersion): void {
  // 回滚表单在「版本差异」页签里；从版本轨迹点进来时先切过去再滚到位。
  detailTab.value = 'diff'
  rollbackTarget.value = target
  void Promise.resolve().then(() => {
    document
      .querySelector('.plans__rollback')
      ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  })
}

/** 点版本轨迹里的某一版：直接对比"它 vs 上一版"。 */
function onVersionSelect(target: PlanVersion): void {
  detailTab.value = 'diff'
  if (!canCompare.value) {
    return
  }
  const previous = target.rebasedFrom ?? target.version - 1
  fromVersion.value = Math.max(1, previous)
  toVersion.value = target.version
  void loadDiff()
}

/** 被学生退回修订的回合：DRAFT 但已经有过计划版本。 */
function isRejectedTurn(turn: TeacherTurn): boolean {
  return turn.status === 'DRAFT' && turn.planVersion !== null
}

/** 链路进度条：执行到第几步（教师端只看计划→放行→执行）。 */
const chainDone = ref(0)
const chainTotal = ref(0)

/** 当前挂着的"退回修订"请求（pending + 只有元数据）。 */
const revisionRequest = computed(
  () =>
    versions.value.find(
      (item) => item.status === 'pending' && item.contentState === 'metadata_only'
    ) ?? null
)

const VERSION_STATE_LABELS: Record<string, string> = {
  applied: '已生效',
  pending: '待生效',
  superseded: '已被替代'
}

const VERSION_SOURCE_LABELS: Record<string, string> = {
  initial: '初始生成',
  suggest: '建议',
  direct: '代改',
  rollback: '回滚',
  revise: '修订'
}

/** 最新一版的来源：退回修订单独说，不要显示成"代改"。 */
function latestSourceLabel(): string {
  const latest = versions.value[0]
  if (latest === undefined) {
    return '—'
  }
  if (latest.status === 'pending' && latest.contentState === 'metadata_only') {
    return '退回修订'
  }
  return VERSION_SOURCE_LABELS[latest.source] ?? latest.source
}

function contentStateLabel(state: string | null | undefined): string {
  if (state === 'complete') {
    return '完整内容'
  }
  if (state === 'metadata_only') {
    return '仅元数据（修订记录）'
  }
  return state ?? '—'
}

function versionStateLabel(item: PlanVersion): string {
  if (item.status === 'pending' && item.contentState === 'metadata_only') {
    return '退回修订'
  }
  return VERSION_STATE_LABELS[item.status] ?? item.status
}

function versionStateTone(item: PlanVersion): string {
  if (item.status === 'applied') {
    return 'tch-tag--blue'
  }
  if (item.status === 'pending') {
    return item.contentState === 'metadata_only' ? 'tch-tag--red' : 'tch-tag--orange'
  }
  return 'tch-tag--gray'
}

async function confirmRollback(): Promise<void> {
  const target = rollbackTarget.value
  if (target === null) {
    return
  }
  await rollback(target)
  rollbackTarget.value = null
}

async function rollback(target: PlanVersion): Promise<void> {
  const turn = selected.value
  if (turn === null || submitting.value) {
    return
  }
  const trimmed = reason.value.trim()
  if (trimmed === '') {
    toastInfo('回滚必须填写理由')
    return
  }

  submitting.value = true
  const result = await rollbackPlanVersion(turn.turnId, target.version, trimmed)
  submitting.value = false

  if (result.ok && result.data) {
    toastSuccess(`已提交回滚 v${result.data.version}`)
    reason.value = ''
    await selectTurn(turn)
    return
  }
  if (!handleAuth(result.status)) {
    toastError(failMessage(result.status, '回滚失败，请稍后重试'))
  }
}

onMounted(() => {
  void loadTurns()
})
</script>

<template>
  <div class="tch-stack plans">
    <div class="tch-page-head">
      <div>
        <h2 class="tch-page-head__title">
          {{ view === 'list' ? '计划审批' : '计划详情' }}
        </h2>
        <p class="tch-page-head__desc">
          {{
            view === 'list'
              ? '查看学生回合与计划版本，待放行的计划由教师确认后展开执行图。'
              : '计划结构、版本差异、推演时间轴与路径调整集中在这里。'
          }}
        </p>
      </div>
      <div class="tch-page-head__actions">
        <button v-if="view === 'detail'" class="tch-btn" type="button" @click="backToList">
          返回列表
        </button>
        <button class="tch-btn" type="button" :disabled="turnsLoading" @click="loadTurns">
          刷新数据
        </button>
      </div>
    </div>

    <template v-if="view === 'list'">
      <section class="tch-card tch-card--flush plans__table-card">
        <div class="plans__toolbar">
          <div class="tch-tabs">
            <button
              v-for="tab in tabItems"
              :key="tab.key"
              class="tch-tab"
              :class="{ 'tch-tab--active': activeTab === tab.key }"
              type="button"
              @click="switchTab(tab.key)"
            >
              {{ tab.label }}
              <span class="tch-tab__count">{{ tab.count }}</span>
            </button>
          </div>
          <div class="plans__filter">
            <input
              v-model="keyword"
              class="tch-input"
              type="text"
              placeholder="搜索学生或主题"
              @input="page = 1"
            />
            <button class="tch-btn" type="button" @click="keyword = ''; page = 1">
              重置
            </button>
          </div>
        </div>

        <div v-if="turnsLoading" class="plans__skeleton">
          <p class="st-sr-only" role="status">正在加载学生回合…</p>
          <span
            v-for="index in 5"
            :key="index"
            class="st-skeleton st-skeleton--line"
            aria-hidden="true"
          ></span>
        </div>
        <div v-else-if="turns.length === 0" class="tch-empty">
          <EmptyArt variant="plans" />
          <p class="tch-empty__title">还没有学生回合</p>
          <p class="tch-empty__desc">学生提交学习主题后，这里会出现待审批的计划。</p>
        </div>
        <div v-else-if="filteredTurns.length === 0" class="tch-empty">
          <EmptyArt variant="search" />
          <p class="tch-empty__title">没有匹配的回合</p>
          <p class="tch-empty__desc">换个页签或关键词试试。</p>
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
            <tbody :key="`${activeTab}-${page}`">
              <tr
                v-for="turn in pagedTurns"
                :key="turn.turnId"
                class="plans__row"
                :class="{
                  'tch-row--flash': flashRowId === turn.turnId,
                  'tch-row--leaving': leavingRowId === turn.turnId,
                  'plans__row--rejected': isRejectedTurn(turn)
                }"
                @click="openPeek(turn)"
              >
                <td>{{ turn.studentName }}</td>
                <td>
                  <span class="tch-table__title">{{ turn.topic }}</span>
                </td>
                <td>{{ turn.planVersion === null ? '—' : `v${turn.planVersion}` }}</td>
                <td>
                  <span v-if="isRejectedTurn(turn)" class="tch-tag tch-tag--red">已驳回</span>
                  <span v-else class="tch-tag" :class="statusTone(turn.status)">
                    {{ statusLabel(turn.status) }}
                  </span>
                </td>
                <td>{{ formatTime(turn.updatedAt) }}</td>
                <td>
                  <div class="tch-table__actions" @click.stop>
                    <button class="tch-btn tch-btn--text" type="button" @click="openDetail(turn)">
                      查看
                    </button>
                    <button
                      v-if="turn.status === 'PENDING_GATE'"
                      class="tch-btn tch-btn--text"
                      type="button"
                      @click="openPeek(turn)"
                    >
                      放行
                    </button>
                    <button
                      v-if="turn.status === 'PENDING_GATE'"
                      class="tch-btn tch-btn--text tch-btn--danger-text"
                      type="button"
                      @click="rejectFromRow(turn)"
                    >
                      驳回
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="!turnsLoading && filteredTurns.length > 0" class="tch-pagination">
          <span class="tch-card__extra">共 {{ filteredTurns.length }} 个回合</span>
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
      </section>
    </template>

    <template v-else>
      <div v-if="selected" class="tch-card plans__detail-head">
        <div class="plans__detail-main">
          <p class="plans__detail-title">
            {{ selected.studentName }}
            <span class="plans__detail-topic">· {{ selected.topic }}</span>
          </p>
          <div class="plans__detail-tags">
            <span class="tch-tag" :class="statusTone(selected.status)">
              {{ statusLabel(selected.status) }}
            </span>
            <span class="tch-tag tch-tag--gray">
              v{{ selected.planVersion ?? '—' }}
            </span>
            <span v-if="revisionRequest" class="tch-tag tch-tag--red">
              已提修订 v{{ revisionRequest.version }}
            </span>
            <span class="tch-tag tch-tag--gray">{{ selected.turnId }}</span>
          </div>
          <p v-if="revisionRequest" class="plans__revision-note">
            学生的修订要求：{{ revisionRequest.reason }}
          </p>
        </div>
        <div class="tch-page-head__actions">
          <button
            v-if="selected.status === 'PENDING_GATE'"
            class="tch-btn tch-btn--danger"
            type="button"
            :disabled="approving || rejecting"
            @click="rejectCurrentPlan"
          >
            {{ rejecting ? '驳回中…' : '驳回计划' }}
          </button>
          <button
            v-if="selected.status === 'PENDING_GATE'"
            v-magnetic="6"
            class="tch-btn tch-btn--primary"
            type="button"
            :disabled="approving || rejecting"
            @click="approve"
          >
            <RippleLoader v-if="approving" />
            <AppIcon v-else name="shield" class="tch-btn__icon" />
            {{ approving ? '放行中…' : '放行计划' }}
          </button>
          <button class="tch-btn" type="button" @click="focusAdjustForm">
            <AppIcon name="edit" class="tch-btn__icon" />
            代改计划
          </button>
        </div>
      </div>

      <PlanVersionStrip
        v-if="selected && versions.length > 0"
        :versions="versions"
        :current-version="currentPlan?.planVersion ?? null"
        @select="onVersionSelect"
        @rollback="askRollback"
      />

      <TurnChain
        v-if="selected"
        class="plans__chain"
        flat
        :version="currentPlan?.planVersion ?? null"
        :status="selected.status"
        :steps-done="chainDone"
        :steps-total="chainTotal"
        :show-submit="false"
        :show-score="false"
      />

      <div v-if="selected" class="tch-tabs">
        <button
          class="tch-tab"
          :class="{ 'tch-tab--active': detailTab === 'structure' }"
          type="button"
          @click="detailTab = 'structure'"
        >
          计划结构
        </button>
        <button
          class="tch-tab"
          :class="{ 'tch-tab--active': detailTab === 'diff' }"
          type="button"
          @click="detailTab = 'diff'"
        >
          版本差异
        </button>
        <button
          class="tch-tab"
          :class="{ 'tch-tab--active': detailTab === 'timeline' }"
          type="button"
          @click="detailTab = 'timeline'"
        >
          推演时间轴
        </button>
        <button
          class="tch-tab"
          :class="{ 'tch-tab--active': detailTab === 'path' }"
          type="button"
          @click="detailTab = 'path'"
        >
          路径调整
        </button>
      </div>

      <div v-if="detailLoading" class="tch-loading">正在加载计划…</div>

      <template v-else-if="selected">
        <template v-if="detailTab === 'structure'">
          <section class="plans__detail-grid">
            <article class="tch-card">
              <div class="tch-card__head">
                <h3 class="tch-card__title">执行图</h3>
                <span class="tch-card__extra">
                  节点 {{ currentPlan?.nodeCount ?? '—' }} · 依赖
                  {{ currentPlan?.dependencyCount ?? '—' }}
                </span>
              </div>
              <PlanDagView
                v-if="currentPlan"
                :nodes="currentPlan.nodes"
                :dependencies="currentPlan.dependencies"
                :available="currentPlan.available"
                :content-state="currentPlan.contentState"
                :active-ref="activeNodeRef"
                :active-order-no="activeOrderNo"
                :orders-by-ref="ordersByRef"
              />
              <div v-else class="tch-empty">
                <p class="tch-empty__desc">该回合还没有可读取的计划内容。</p>
              </div>
            </article>

            <aside class="tch-card plans__aside">
              <h3 class="tch-card__title">计划摘要</h3>
              <dl class="plans__kv">
                <div class="plans__kv-row">
                  <dt>当前版本</dt>
                  <dd>v{{ currentPlan?.planVersion ?? '—' }}</dd>
                </div>
                <div class="plans__kv-row">
                  <dt>内容状态</dt>
                  <dd>{{ contentStateLabel(currentPlan?.contentState) }}</dd>
                </div>
                <div class="plans__kv-row">
                  <dt>版本数量</dt>
                  <dd>{{ versions.length }}</dd>
                </div>
                <div class="plans__kv-row">
                  <dt>来源</dt>
                  <dd>{{ latestSourceLabel() }}</dd>
                </div>
                <div class="plans__kv-row">
                  <dt>最近更新</dt>
                  <dd>{{ formatTime(selected.updatedAt) }}</dd>
                </div>
              </dl>
              <p v-if="selected.status === 'PENDING_GATE'" class="plans__gate">
                该回合的计划停在待确认。学生可提修订，教师可先代改再放行；放行后按当前待生效版本展开执行图。
              </p>
              <p v-else class="tch-card__desc">
                已开始的回合应用新版本只改版本指针，不会重建学生执行图。
              </p>
            </aside>
          </section>
        </template>

        <template v-else-if="detailTab === 'diff'">
          <section class="tch-card">
            <div class="tch-card__head">
              <h3 class="tch-card__title">版本差异</h3>
              <span class="tch-card__extra">对比两个计划版本的节点与依赖变化</span>
            </div>
            <div v-if="versions.length === 0 || currentPlan?.planVersion === null" class="tch-empty">
              <p class="tch-empty__desc">暂无版本记录。</p>
            </div>
            <template v-else>
              <div class="plans__diff-controls">
                <label class="plans__diff-field">
                  <span>起始版本</span>
                  <select
                    v-model.number="fromVersion"
                    class="tch-select"
                    :disabled="!canCompare"
                    @change="loadDiff"
                  >
                    <option v-for="item in versions" :key="item.version" :value="item.version">
                      v{{ item.version }}
                    </option>
                  </select>
                </label>
                <label class="plans__diff-field">
                  <span>目标版本</span>
                  <select
                    v-model.number="toVersion"
                    class="tch-select"
                    :disabled="!canCompare"
                    @change="loadDiff"
                  >
                    <option v-for="item in versions" :key="item.version" :value="item.version">
                      v{{ item.version }}
                    </option>
                  </select>
                </label>
              </div>
              <p v-if="!canCompare" class="tch-card__desc">至少需要 2 个版本才能比对。</p>
              <PlanDiffPanel
                v-else
                :diff="diff"
                :loading="diffLoading"
                :error-text="diffErrorText"
                :from-version="fromVersion"
                :to-version="toVersion"
              />
            </template>
          </section>

          <section class="tch-card tch-card--flush">
            <div class="tch-card__head">
              <h3 class="tch-card__title">版本历史</h3>
            </div>
            <div v-if="versions.length === 0" class="tch-empty">
              <p class="tch-empty__desc">暂无版本。</p>
            </div>
            <div v-else class="tch-table-wrap">
              <table class="tch-table">
                <thead>
                  <tr>
                    <th>版本</th>
                    <th>状态</th>
                    <th>来源</th>
                    <th>规模</th>
                    <th>理由</th>
                    <th>时间</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in versions" :key="item.version">
                    <td>v{{ item.version }}</td>
                    <td>
                      <span class="tch-tag" :class="versionStateTone(item)">
                        {{ versionStateLabel(item) }}
                      </span>
                    </td>
                    <td>{{ VERSION_SOURCE_LABELS[item.source] ?? item.source }}</td>
                    <td>{{ item.nodeCount }} 节点 / {{ item.dependencyCount }} 依赖</td>
                    <td>
                      <span class="tch-table__muted">{{ item.reason ?? '—' }}</span>
                    </td>
                    <td>{{ formatTime(item.createdAt) }}</td>
                    <td>
                      <button
                        v-if="item.status === 'applied'"
                        class="tch-btn tch-btn--text"
                        type="button"
                        @click="askRollback(item)"
                      >
                        回滚
                      </button>
                      <span v-else class="tch-table__muted">—</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section v-if="rollbackTarget" class="tch-card plans__rollback">
            <h3 class="tch-card__title">回滚到 v{{ rollbackTarget.version }}</h3>
            <p class="tch-card__desc">回滚会创建新版本，必须填写理由；已开始的回合不会打断学生当前节点。</p>
            <textarea
              v-model="reason"
              class="tch-textarea"
              rows="2"
              maxlength="500"
              placeholder="回滚理由（必填）"
            ></textarea>
            <div class="tch-page-head__actions">
              <button class="tch-btn" type="button" @click="rollbackTarget = null">取消</button>
              <button
                class="tch-btn tch-btn--primary"
                type="button"
                :disabled="submitting"
                @click="confirmRollback"
              >
                {{ submitting ? '提交中…' : '确认回滚' }}
              </button>
            </div>
          </section>
        </template>

        <template v-else-if="detailTab === 'timeline'">
          <div class="tch-grid-2">
            <section class="tch-card">
              <div class="tch-card__head">
                <h3 class="tch-card__title">推演时间轴</h3>
              </div>
              <PlanTimeline
                :turn-id="selected.turnId"
                @select-entry="onTimelineSelect"
              />
            </section>
            <section class="tch-card">
              <div class="tch-card__head">
                <h3 class="tch-card__title">卡点热力图</h3>
              </div>
              <TurnHeatmap :turn-id="selected.turnId" />
            </section>
          </div>
        </template>

        <template v-else>
          <div class="tch-grid-2">
            <section class="tch-card">
              <div class="tch-card__head">
                <h3 class="tch-card__title">路径调整</h3>
                <span class="tch-card__extra">建议经教师批准后落地</span>
              </div>
              <PathAdjustmentPanel
                :turn-id="selected.turnId"
                @applied="onPathApplied"
              />
            </section>
            <section class="tch-card">
              <div class="tch-card__head">
                <h3 class="tch-card__title">知识地图</h3>
              </div>
              <KnowledgeMap :turn-id="selected.turnId" />
            </section>
          </div>

          <section id="plan-adjust-form" class="tch-card plans__form">
            <div class="tch-card__head">
              <h3 class="tch-card__title">调整计划</h3>
              <span class="tch-card__extra">建议待采纳；代改在放行时生效</span>
            </div>
            <div class="plans__modes">
              <label class="plans__mode">
                <input v-model="mode" type="radio" value="suggest" /> 建议（待采纳）
              </label>
              <label class="plans__mode">
                <input v-model="mode" type="radio" value="direct" /> 代改（必填理由）
              </label>
            </div>
            <textarea
              v-model="planJson"
              class="tch-textarea"
              rows="6"
              placeholder='{"nodes":[{"node_id":"n1","node_ref":"lesson"}],"dependencies":[]}'
            ></textarea>
            <textarea
              v-model="reason"
              class="tch-textarea"
              rows="2"
              maxlength="500"
              placeholder="调整理由（代改/回滚必填）"
            ></textarea>
            <div class="tch-page-head__actions">
              <button
                class="tch-btn tch-btn--primary"
                type="button"
                :disabled="submitting || approving"
                @click="submit"
              >
                {{ submitting ? '提交中…' : '提交调整' }}
              </button>
            </div>
          </section>
        </template>
      </template>
    </template>

    <Transition name="drawer-veil" :duration="{ enter: 180, leave: 160 }">
      <div v-if="peekTurn" class="tch-mask" @click="peekTurn = null"></div>
    </Transition>
    <Transition name="drawer-panel" :duration="{ enter: 280, leave: 200 }">
      <aside v-if="peekTurn" class="tch-drawer" role="dialog" aria-modal="true">
        <header class="tch-drawer__head">
          <div>
            <h3 class="tch-drawer__title">计划摘要</h3>
            <p class="tch-card__extra">
              {{ peekTurn.studentName }} · {{ peekTurn.topic }}
            </p>
          </div>
          <button class="tch-drawer__close" type="button" aria-label="关闭" @click="peekTurn = null">
            <van-icon name="cross" />
          </button>
        </header>
        <div class="tch-drawer__body">
          <span class="tch-tag" :class="statusTone(peekTurn.status)">
            {{ statusLabel(peekTurn.status) }}
          </span>
          <dl class="plans__kv">
            <div class="plans__kv-row">
              <dt>当前版本</dt>
              <dd>v{{ peekTurn.planVersion ?? '—' }}</dd>
            </div>
            <div class="plans__kv-row">
              <dt>节点 / 依赖</dt>
              <dd>
                {{ currentPlan?.nodeCount ?? '—' }} / {{ currentPlan?.dependencyCount ?? '—' }}
              </dd>
            </div>
            <div class="plans__kv-row">
              <dt>版本数量</dt>
              <dd>{{ versions.length }}</dd>
            </div>
            <div class="plans__kv-row">
              <dt>最近更新</dt>
              <dd>{{ formatTime(peekTurn.updatedAt) }}</dd>
            </div>
          </dl>
          <p v-if="peekTurn.status === 'PENDING_GATE'" class="plans__gate">
            待放行：放行后按当前待生效版本展开执行图。
          </p>
        </div>
        <footer class="tch-drawer__foot">
          <button class="tch-btn" type="button" @click="openPeekDetail">
            完整详情
          </button>
          <button
            v-if="peekTurn.status === 'PENDING_GATE'"
            class="tch-btn tch-btn--danger"
            type="button"
            :disabled="approving || rejecting"
            @click="rejectCurrentPlan"
          >
            {{ rejecting ? '驳回中…' : '驳回' }}
          </button>
          <button
            v-if="peekTurn.status === 'PENDING_GATE'"
            v-magnetic="6"
            class="tch-btn tch-btn--primary"
            type="button"
            :disabled="approving || rejecting"
            @click="approve"
          >
            <RippleLoader v-if="approving" />
            <AppIcon v-else name="shield" class="tch-btn__icon" />
            {{ approving ? '放行中…' : '放行计划' }}
          </button>
        </footer>
      </aside>
    </Transition>
  </div>
</template>

<style scoped>
.plans__table-card {
  overflow: hidden;
}
.plans__skeleton {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 22px 20px 28px;
}
.plans__skeleton .st-skeleton {
  width: 100%;
}
.plans .tch-card--flush > .tch-card__head {
  padding: 20px 20px 0;
}
.plans__table-card .tch-pagination {
  padding: 16px 20px;
}
.plans__toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 20px 0;
  border-bottom: 1px solid var(--st-border-light);
}
.plans__toolbar .tch-tabs {
  border-bottom: none;
}
.plans__filter {
  display: flex;
  gap: 8px;
  align-items: center;
  padding-bottom: 8px;
}
.plans__filter .tch-input {
  width: 200px;
}
.plans__row {
  cursor: pointer;
}
.plans__row--rejected > td:first-child {
  box-shadow: inset 3px 0 0 var(--st-danger);
}
.plans__row--rejected > td {
  background: #fffafa;
}
.plans__chain {
  margin: 10px 0 2px;
}

.plans__revision-note {
  margin: 8px 0 0;
  padding: 6px 10px;
  border-left: 3px solid var(--st-danger);
  border-radius: 0 6px 6px 0;
  background: var(--st-danger-light);
  color: var(--st-danger);
  font-size: 12px;
  line-height: 1.6;
}
.plans__row:hover {
  background: var(--st-bg-page);
}
.plans__detail-head {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}
.plans__detail-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.plans__detail-topic {
  font-weight: 400;
  color: var(--st-text-regular);
}
.plans__detail-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.plans__detail-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 16px;
  align-items: start;
}
@media (max-width: 1180px) {
  .plans__detail-grid {
    grid-template-columns: 1fr;
  }
}
.plans__aside {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.plans__kv {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 12px 0 0;
}
.plans__kv-row {
  display: flex;
  gap: 12px;
  align-items: baseline;
  justify-content: space-between;
  font-size: 13px;
}
.plans__kv-row dt {
  color: var(--st-text-secondary);
}
.plans__kv-row dd {
  margin: 0;
  font-weight: 600;
  color: var(--st-text-primary);
  text-align: right;
  word-break: break-all;
}
.plans__gate {
  margin: 0;
  padding: 10px 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--st-warning);
  background: var(--st-warning-light);
  border: 1px solid #f5dab1;
  border-radius: 4px;
}
.plans__diff-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin: 12px 0;
}
.plans__diff-field {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--st-text-regular);
}
.plans__modes {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
  margin: 8px 0;
}
.plans__mode {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
  color: var(--st-text-regular);
}
.plans__form .tch-textarea {
  margin-bottom: 12px;
}
.plans__rollback {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
</style>
