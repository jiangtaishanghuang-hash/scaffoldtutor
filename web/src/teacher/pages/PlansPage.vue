<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import {
  approvePlan,
  createPlanVersion,
  fetchCurrentPlan,
  fetchPlanDiff,
  fetchPlanVersions,
  fetchTeacherTurns,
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
import KnowledgeMap from '@/student/components/KnowledgeMap.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const turns = ref<TeacherTurn[]>([])
const turnsLoading = ref(true)
const selected = ref<TeacherTurn | null>(null)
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

async function loadTurns(): Promise<void> {
  turnsLoading.value = true
  const result = await fetchTeacherTurns()
  turnsLoading.value = false
  if (result.ok) {
    turns.value = result.data ?? []
    if (turns.value.length > 0) {
      await selectTurn(turns.value[0])
    }
    return
  }
  if (!handleAuth(result.status)) {
    showToast(failMessage(result.status, '回合列表加载失败'))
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

async function onPathApplied(): Promise<void> {
  const turn = selected.value
  if (turn !== null) {
    await selectTurn(turn)
    showToast('路径审批结果和计划版本已刷新')
  }
}

function parsePlan(): Record<string, unknown> | null {
  const text = planJson.value.trim()
  if (text === '') {
    showToast('请填写计划 JSON（nodes / dependencies）')
    return null
  }
  try {
    const parsed: unknown = JSON.parse(text)
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      showToast('计划必须是一个 JSON 对象')
      return null
    }
    return parsed as Record<string, unknown>
  } catch {
    showToast('计划 JSON 解析失败，请检查格式')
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
    showToast('代改必须填写理由')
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
    showToast(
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
    showToast(failMessage(result.status, '提交失败，请稍后重试'))
  }
}

async function approve(): Promise<void> {
  const turn = selected.value
  if (turn === null || approving.value) {
    return
  }

  approving.value = true
  const result = await approvePlan(turn.turnId)
  approving.value = false

  if (result.ok && result.data) {
    showToast(`已放行 v${result.data.planVersion ?? '—'}，展开 ${result.data.stepsCreated} 步`)
    const fresh = await fetchTeacherTurns()
    if (fresh.ok) {
      turns.value = fresh.data ?? []
      const current = turns.value.find((item) => item.turnId === turn.turnId)
      if (current) {
        await selectTurn(current)
      }
    }
    return
  }
  if (!handleAuth(result.status)) {
    showToast(failMessage(result.status, '放行失败，请稍后重试'))
  }
}

async function rollback(target: PlanVersion): Promise<void> {
  const turn = selected.value
  if (turn === null || submitting.value) {
    return
  }
  const trimmed = reason.value.trim()
  if (trimmed === '') {
    showToast('回滚必须填写理由')
    return
  }

  submitting.value = true
  const result = await rollbackPlanVersion(turn.turnId, target.version, trimmed)
  submitting.value = false

  if (result.ok && result.data) {
    showToast(`已提交回滚 v${result.data.version}`)
    reason.value = ''
    await selectTurn(turn)
    return
  }
  if (!handleAuth(result.status)) {
    showToast(failMessage(result.status, '回滚失败，请稍后重试'))
  }
}

onMounted(() => {
  void loadTurns()
})
</script>

<template>
  <section class="plans">
    <p class="plans__desc">
      选择学生回合 → 查看当前计划与版本 → 提出调整建议或代改。待确认计划由教师放行后生效；
      其余变更在阶段/闸门边界生效，不会打断学生当前节点。
    </p>

    <div class="plans__grid">
      <aside class="plans__panel">
        <h2 class="plans__panel-title">学生回合</h2>
        <p v-if="turnsLoading" class="plans__state">正在加载…</p>
        <p v-else-if="turns.length === 0" class="plans__state">暂无学生回合</p>
        <ul v-else class="plans__list">
          <li
            v-for="turn in turns"
            :key="turn.turnId"
            class="plans__item"
            :class="{ 'plans__item--active': selected?.turnId === turn.turnId }"
            @click="selectTurn(turn)"
          >
            <span class="plans__item-title">{{ turn.studentName }}</span>
            <span class="plans__item-sub">{{ turn.topic }}</span>
            <span class="plans__item-meta">
              {{ turn.status }} · v{{ turn.planVersion ?? '—' }}
            </span>
          </li>
        </ul>
      </aside>

      <div class="plans__panel plans__panel--main">
        <h2 class="plans__panel-title">当前计划</h2>
        <p v-if="detailLoading" class="plans__state">正在加载…</p>
        <p v-else-if="currentPlan === null" class="plans__state">请选择左侧回合</p>
        <template v-else>
          <p class="plans__summary">
            版本 v{{ currentPlan.planVersion ?? '—' }} ·
            节点 {{ currentPlan.nodeCount }} · 依赖 {{ currentPlan.dependencyCount }} ·
            {{ currentPlan.available ? '内容可读' : '仅元数据' }}
          </p>

          <div v-if="selected?.status === 'PENDING_GATE'" class="plans__gate">
            <p class="plans__gate-text">
              该回合的计划停在待确认。学生可提修订，教师可先代改再放行；
              放行后按当前待生效版本展开执行图。
            </p>
            <van-button
              type="primary"
              block
              round
              :loading="approving"
              :disabled="submitting"
              @click="approve"
            >
              放行计划
            </van-button>
          </div>

          <h3 class="plans__subtitle">计划结构</h3>
          <PlanDagView
            :nodes="currentPlan.nodes"
            :dependencies="currentPlan.dependencies"
            :available="currentPlan.available"
            :content-state="currentPlan.contentState"
            :active-ref="activeNodeRef"
            :active-order-no="activeOrderNo"
            :orders-by-ref="ordersByRef"
          />

          <h3 class="plans__subtitle">版本差异</h3>
          <template v-if="versions.length === 0 || currentPlan.planVersion === null">
            <p class="plans__state">暂无版本记录</p>
          </template>
          <template v-else>
            <div class="plans__diff-controls">
              <label class="plans__diff-field">
                <span>起始版本</span>
                <select
                  v-model.number="fromVersion"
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
                  :disabled="!canCompare"
                  @change="loadDiff"
                >
                  <option v-for="item in versions" :key="item.version" :value="item.version">
                    v{{ item.version }}
                  </option>
                </select>
              </label>
            </div>
            <p v-if="!canCompare" class="plans__state">至少需要 2 个版本才能比对</p>
            <PlanDiffPanel
              v-else
              :diff="diff"
              :loading="diffLoading"
              :error-text="diffErrorText"
              :from-version="fromVersion"
              :to-version="toVersion"
            />
          </template>

          <h3 class="plans__subtitle">版本历史</h3>
          <ul class="plans__versions">
            <li v-for="item in versions" :key="item.version" class="plans__version">
              <span class="plans__version-tag">v{{ item.version }}</span>
              <span class="plans__version-status">{{ item.status }}</span>
              <span class="plans__version-meta">
                {{ item.source }} · 节点 {{ item.nodeCount }} · 依赖 {{ item.dependencyCount }}
              </span>
              <span v-if="item.reason" class="plans__version-reason">{{ item.reason }}</span>
              <van-button
                v-if="item.status === 'applied'"
                size="mini"
                type="default"
                @click="rollback(item)"
              >
                回滚到此版本
              </van-button>
            </li>
          </ul>

          <h3 class="plans__subtitle">推演时间轴</h3>
          <PlanTimeline v-if="selected" :turn-id="selected.turnId" @select-entry="onTimelineSelect" />

          <h3 class="plans__subtitle">卡点热力图</h3>
          <TurnHeatmap v-if="selected" :turn-id="selected.turnId" />

          <h3 class="plans__subtitle">路径调整</h3>
          <PathAdjustmentPanel v-if="selected" :turn-id="selected.turnId" @applied="onPathApplied" />

          <h3 class="plans__subtitle">知识地图</h3>
          <KnowledgeMap v-if="selected" :turn-id="selected.turnId" />

          <h3 class="plans__subtitle">调整计划</h3>
          <div class="plans__form">
            <div class="plans__modes">
              <label class="plans__mode">
                <input v-model="mode" type="radio" value="suggest" /> 建议（待采纳）
              </label>
              <label class="plans__mode">
                <input v-model="mode" type="radio" value="direct" /> 代改（必填理由）
              </label>
            </div>
            <van-field
              v-model="planJson"
              type="textarea"
              rows="6"
              autosize
              placeholder='{"nodes":[{"node_id":"n1","node_ref":"lesson"}],"dependencies":[]}'
            />
            <van-field
              v-model="reason"
              type="textarea"
              rows="2"
              autosize
              maxlength="500"
              show-word-limit
              placeholder="调整理由（代改/回滚必填）"
            />
            <van-button
              type="primary"
              block
              round
              :loading="submitting"
              @click="submit"
            >
              提交调整
            </van-button>
          </div>
        </template>
      </div>
    </div>
  </section>
</template>

<style scoped>
.plans {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.plans__desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: #969799;
}
.plans__grid {
  display: grid;
  grid-template-columns: 280px 1fr;
  gap: 16px;
  align-items: start;
}
@media (max-width: 1180px) {
  .plans__grid {
    grid-template-columns: 1fr;
  }
}
.plans__panel {
  padding: 20px;
  background: #fff;
  border: 1px solid #ebedf0;
  border-radius: 8px;
}
.plans__panel-title {
  margin: 0 0 12px;
  font-size: 15px;
  font-weight: 600;
  color: #323233;
}
.plans__subtitle {
  margin: 20px 0 8px;
  font-size: 14px;
  font-weight: 600;
  color: #323233;
}
.plans__state {
  margin: 0;
  font-size: 13px;
  color: #969799;
}
.plans__summary {
  margin: 0;
  font-size: 13px;
  color: #646566;
}
.plans__gate {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
  margin: 12px 0 4px;
  background: #fff7e6;
  border: 1px solid #ffd591;
  border-radius: 6px;
}
.plans__gate-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: #ad6800;
}
.plans__diff-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin: 4px 0 8px;
}
.plans__diff-field {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #323233;
}
.plans__diff-field select {
  padding: 4px 8px;
  font-size: 13px;
  border: 1px solid #dcdee0;
  border-radius: 4px;
  background: #fff;
}
.plans__diff-field select:disabled {
  color: #c8c9cc;
  background: #f7f8fa;
}
.plans__list,
.plans__versions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.plans__item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  cursor: pointer;
  border: 1px solid #ebedf0;
  border-radius: 6px;
}
.plans__item--active {
  border-color: #1989fa;
  background: #ecf5ff;
}
.plans__item-title {
  font-size: 14px;
  font-weight: 600;
  color: #323233;
}
.plans__item-sub {
  font-size: 12px;
  color: #646566;
}
.plans__item-meta {
  font-size: 12px;
  color: #969799;
}
.plans__version {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  font-size: 13px;
  border: 1px solid #ebedf0;
  border-radius: 6px;
}
.plans__version-tag {
  font-weight: 600;
  color: #323233;
}
.plans__version-status {
  color: #1989fa;
}
.plans__version-meta {
  color: #969799;
}
.plans__version-reason {
  flex-basis: 100%;
  color: #646566;
}
.plans__form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.plans__modes {
  display: flex;
  gap: 20px;
  font-size: 13px;
  color: #323233;
}
.plans__mode {
  display: flex;
  align-items: center;
  gap: 6px;
}
</style>
