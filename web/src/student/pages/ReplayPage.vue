<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { nodeRefLabel } from '@/utils/labels'
import { fetchTurnSteps, type TurnStep } from '@/api/steps'
import { fetchTurnReplay, type ReplayView } from '@/api/turnReplay'
import { listRecentTurns, type RecentTurn } from '@/stores/recentTurns'
import AiTutorChat from '@/student/components/AiTutorChat.vue'
import HintLadder from '@/student/components/HintLadder.vue'
import KpMasteryCard from '@/student/components/KpMasteryCard.vue'
import EmptyArt from '@/shared/components/EmptyArt.vue'

const router = useRouter()
const route = useRoute()
const recent = ref<RecentTurn[]>([])
const selectedId = ref('')
const loading = ref(false)
const errorText = ref('')
const steps = ref<TurnStep[]>([])
const turnStatus = ref('')
const planVersion = ref<number | null>(null)
const replay = ref<ReplayView | null>(null)

const TURN_LABELS: Record<string, string> = {
  DRAFT: '草稿',
  PENDING_GATE: '待教师放行',
  READY: '待开始',
  RUNNING: '进行中',
  DONE: '已完成',
  FAILED: '失败'
}
const STEP_LABELS: Record<string, string> = {
  PENDING: '待开始',
  RUNNING: '进行中',
  DONE: '已完成'
}

const selected = computed(() => recent.value.find((item) => item.turnId === selectedId.value) ?? null)
const doneCount = computed(() => steps.value.filter((step) => step.status === 'DONE').length)
const currentStep = computed(() => steps.value.find((step) => step.status === 'RUNNING') ?? null)
const progress = computed(() =>
  steps.value.length === 0 ? 0 : Math.round((doneCount.value / steps.value.length) * 100)
)
const statusLabel = computed(() => TURN_LABELS[turnStatus.value] ?? '状态未知')
const statusTone = computed(() => {
  if (turnStatus.value === 'DONE') return 'st-tag--success'
  if (turnStatus.value === 'PENDING_GATE') return 'st-tag--warning'
  if (turnStatus.value === 'RUNNING') return 'st-tag--primary'
  return ''
})
const entries = computed(() => replay.value?.timeline.entries ?? [])
const kpList = computed(() => {
  const seen = new Set<string>()
  const list: Array<{ ref: string; title: string }> = []
  for (const step of steps.value) {
    if (seen.has(step.nodeRef)) continue
    seen.add(step.nodeRef)
    list.push({ ref: step.nodeRef, title: step.nodeTitle || step.nodeRef })
  }
  return list
})
const replaySummary = computed(() => {
  if (replay.value === null) return ''
  const consistent = replay.value.consistent ? '事件一致' : '存在分歧'
  return `${consistent} · ${replay.value.eventCount} 条事件`
})

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  const hour = `${date.getHours()}`.padStart(2, '0')
  const minute = `${date.getMinutes()}`.padStart(2, '0')
  return `${month}-${day} ${hour}:${minute}`
}

function stepLabel(status: string): string {
  return STEP_LABELS[status] ?? status
}

async function loadTurn(turnId: string): Promise<void> {
  if (turnId === '') return
  loading.value = true
  errorText.value = ''
  replay.value = null

  const [stepResult, replayResult] = await Promise.all([
    fetchTurnSteps(turnId),
    fetchTurnReplay(turnId, { limit: 20 })
  ])

  if (!stepResult.ok || stepResult.data === undefined) {
    loading.value = false
    errorText.value = stepResult.error?.message ?? '这条计划暂时读不到'
    steps.value = []
    turnStatus.value = ''
    planVersion.value = null
    return
  }

  steps.value = stepResult.data.steps
  turnStatus.value = stepResult.data.turnStatus
  planVersion.value = stepResult.data.planVersion
  if (replayResult.ok) {
    replay.value = replayResult.data ?? null
  }
  loading.value = false
}

function selectTurn(item: RecentTurn): void {
  if (item.turnId === selectedId.value) return
  selectedId.value = item.turnId
  void loadTurn(item.turnId)
}

function selectFromQuery(): void {
  const queryTurn = typeof route.query.turn === 'string' ? route.query.turn : ''
  if (queryTurn === '') return
  const found = recent.value.find((item) => item.turnId === queryTurn)
  if (found !== undefined) {
    selectTurn(found)
  }
}

function openTurn(): void {
  if (selected.value === null) return
  void router.push(`/stream/${encodeURIComponent(selected.value.turnId)}`)
}

function startPlan(): void {
  void router.push('/task-board')
}

onMounted(() => {
  recent.value = listRecentTurns()
  const queryTurn = typeof route.query.turn === 'string' ? route.query.turn : ''
  const initial = recent.value.find((item) => item.turnId === queryTurn) ?? recent.value[0]
  if (initial !== undefined) {
    selectedId.value = initial.turnId
    void loadTurn(initial.turnId)
  }
})

watch(
  () => route.query.turn,
  () => selectFromQuery()
)
</script>

<template>
  <section class="st-page replay-page">
    <header class="st-hero-head">
      <p class="st-hero-head__eyebrow">支架式学伴</p>
      <h1 class="st-hero-head__title">每一步，都留得下来</h1>
      <p class="st-hero-head__meta">
        {{ recent.length > 0 ? `${recent.length} 条近期计划 · 点击左侧切换` : '还没有学习计划' }}
      </p>
    </header>

    <div class="st-sheet">
      <div class="st-content">
        <div v-if="recent.length === 0" class="st-card replay-empty">
          <EmptyArt variant="records" />
          <p class="st-empty__title">还没有学习计划</p>
          <p class="st-empty__desc">
            先在“计划”里生成一个学习计划；支架的给与退、执行和评价，都会留在这里。
          </p>
          <button class="st-btn" type="button" @click="startPlan">去生成计划</button>
        </div>

        <div v-else class="replay-layout">
          <aside class="replay-list" aria-label="近期计划">
            <button
              v-for="item in recent"
              :key="item.turnId"
              type="button"
              class="replay-list__item"
              :class="{ 'is-active': item.turnId === selectedId }"
              @click="selectTurn(item)"
            >
              <span class="replay-list__main">
                <span class="replay-list__topic">{{ item.topic }}</span>
                <span class="replay-list__meta">{{ formatTime(item.createdAt) }}</span>
              </span>
              <span class="replay-list__mode">{{ item.learningMode === 'after_class' ? '课后' : '课上' }}</span>
            </button>
          </aside>

          <section class="replay-detail">
            <p v-if="loading" class="replay-state">正在整理这条计划的轨迹…</p>
            <p v-else-if="errorText !== ''" class="replay-state replay-state--error">{{ errorText }}</p>

            <template v-else-if="selected">
              <div class="replay-detail__head">
                <div>
                  <p class="replay-detail__eyebrow">学习回合</p>
                  <h2 class="replay-detail__title">{{ selected.topic }}</h2>
                </div>
                <button
                  v-if="turnStatus === 'PENDING_GATE'"
                  class="st-btn st-btn--ghost replay-detail__open"
                  type="button"
                  disabled
                >
                  等待教师放行
                </button>
                <button v-else class="st-btn st-btn--ghost replay-detail__open" type="button" @click="openTurn">
                  进入回合
                </button>
              </div>

              <p class="replay-detail__meta">
                <span class="st-tag" :class="statusTone">{{ statusLabel }}</span>
                <span>计划版本 {{ planVersion === null ? '—' : `v${planVersion}` }}</span>
                <span>{{ doneCount }} / {{ steps.length }} 步完成</span>
              </p>
              <div v-if="turnStatus === 'PENDING_GATE'" class="replay-pending">
                <p class="replay-pending__title">计划已生成，等待教师放行</p>
                <p class="replay-pending__text">
                  教师放行后，执行图才会展开；放行前不会出现「开始本步」。
                </p>
              </div>
              <div class="replay-progress" aria-hidden="true">
                <span class="replay-progress__bar" :style="{ width: `${progress}%` }" />
              </div>

              <div v-if="kpList.length > 0" class="replay-kps">
                <span class="replay-kps__label">计划支架</span>
                <span v-for="kp in kpList" :key="kp.ref" class="replay-kp">
                  {{ kp.title }}
                  <small v-if="kp.title !== kp.ref">{{ kp.ref }}</small>
                </span>
              </div>

              <h3 class="replay-section__title">支架路径</h3>
              <p class="replay-path__legend">标题是知识点名称，括号内是课程白名单编号。</p>
              <div v-if="steps.length === 0" class="replay-state">
                这条计划还没有展开步骤，可能在等教师放行。
              </div>
              <ol v-else class="replay-path">
                <li
                  v-for="step in steps"
                  :key="step.stepId"
                  class="replay-path__item"
                  :class="`is-${step.status.toLowerCase()}`"
                >
                  <span class="replay-path__dot" />
                  <span class="replay-path__order">第 {{ step.orderNo }} 步</span>
                  <span class="replay-path__node">
                    {{ step.nodeTitle || nodeRefLabel(step.nodeRef) }}
                  </span>
                  <span class="replay-path__status">{{ stepLabel(step.status) }}</span>
                </li>
              </ol>

              <KpMasteryCard
                v-if="currentStep && selected"
                :turn-id="selected.turnId"
                :order-no="currentStep.orderNo"
                :node-ref="currentStep.nodeRef"
                :node-title="currentStep.nodeTitle"
                :step-status="currentStep.status"
              />

              <div class="replay-section__head">
                <h3 class="replay-section__title">支架留痕</h3>
                <span class="replay-section__hint">{{ replaySummary }}</span>
              </div>
              <p v-if="replay !== null && !replay.consistent" class="replay-state replay-state--error">
                事件流存在分歧：{{ replay.divergenceText || '推演中断' }}
              </p>
              <ol v-if="entries.length > 0" class="replay-events">
                <li v-for="entry in entries" :key="entry.seq" class="replay-events__item">
                  <span class="replay-events__seq">#{{ entry.seq }}</span>
                  <span class="replay-events__type">{{ entry.typeText }}</span>
                  <span class="replay-events__flow">
                    <template v-if="entry.isDivergence">中断</template>
                    <template v-else-if="entry.isTransition">
                      {{ entry.fromStateText ?? '—' }} → {{ entry.toStateText ?? '—' }}
                    </template>
                    <template v-else>状态不变</template>
                  </span>
                  <span class="replay-events__time">{{ formatTime(entry.createdAt) }}</span>
                </li>
              </ol>
              <p v-else class="replay-state">这条计划还没有可展示的事件。</p>

              <div class="replay-section__head replay-chat__head">
                <h3 class="replay-section__title">支架提示</h3>
                <span class="replay-section__hint">
                  {{ turnStatus === 'RUNNING' ? '执行中可用' : '只读' }}
                </span>
              </div>
              <HintLadder
                v-if="turnStatus === 'RUNNING' && selected"
                :key="`hint-${selected.turnId}`"
                :turn-id="selected.turnId"
              />
              <p v-else class="replay-state">
                这条回合当前是「{{ statusLabel }}」，提示只在执行中开放；进入回合后可继续要提示。
              </p>

              <div class="replay-section__head replay-chat__head">
                <h3 class="replay-section__title">AI 对话</h3>
                <span class="replay-section__hint">按计划归档</span>
              </div>
              <AiTutorChat
                v-if="planVersion !== null"
                :key="selected.turnId"
                :turn-id="selected.turnId"
                :plan-title="selected.topic"
              />
              <p v-else class="replay-state">
                这条计划生成后，这里会出现按这份计划归档的 AI 对话。
              </p>

              <p class="replay-detail__foot">
                学伴默认只读；执行中的回合并肩看，可直接要提示、提交思考；要继续执行，点右上角“进入回合”。
              </p>
            </template>
          </section>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.replay-layout {
  display: flex;
  flex-direction: column;
  gap: 14px;
  align-items: stretch;
}
.replay-list {
  display: flex;
  flex-direction: row;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 4px;
}
.replay-list__item {
  display: flex;
  flex: 0 0 220px;
  width: auto;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 12px;
  background: var(--st-bg-card);
  color: var(--st-text-primary);
  text-align: left;
  cursor: pointer;
  transition: border-color 0.18s ease, background 0.18s ease;
}
.replay-list__item.is-active {
  border-color: var(--st-primary);
  background: var(--st-primary-fade, #eef5ff);
}
.replay-list__main {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 4px;
}
.replay-list__topic {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.replay-list__meta {
  color: var(--st-text-tertiary);
  font-size: 11px;
}
.replay-list__mode {
  flex: none;
  color: var(--st-text-secondary);
  font-size: 11px;
}
.replay-detail {
  min-width: 0;
  padding: 18px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 14px;
  background: var(--st-bg-card);
}
.replay-detail__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.replay-detail__head > div {
  flex: 1;
  min-width: 0;
}
.replay-detail__eyebrow {
  margin: 0 0 4px;
  color: var(--st-text-tertiary);
  font-size: 11px;
}
.replay-detail__title {
  margin: 0;
  font-size: 18px;
  line-height: 1.35;
}
.replay-detail__open {
  flex: none;
  width: auto;
  min-height: 34px;
  padding: 0 12px;
  font-size: 12px;
}
.replay-detail__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0 8px;
  color: var(--st-text-secondary);
  font-size: 12px;
}
.replay-progress {
  height: 5px;
  overflow: hidden;
  border-radius: 99px;
  background: var(--st-border-lighter);
}
.replay-progress__bar {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--st-primary);
  transition: width 0.3s ease;
}
.replay-section__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-top: 20px;
}
.replay-section__title {
  margin: 20px 0 8px;
  font-size: 14px;
}
.replay-section__head .replay-section__title {
  margin: 0;
}
.replay-section__hint {
  color: var(--st-text-tertiary);
  font-size: 11px;
}
.replay-path,
.replay-events {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 0;
  margin: 0;
  list-style: none;
}
.replay-path__item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 34px;
  padding-left: 16px;
  border-left: 1px solid var(--st-border-lighter);
  color: var(--st-text-secondary);
  font-size: 12px;
}
.replay-path__item:last-child {
  border-left-color: transparent;
}
.replay-path__dot {
  position: absolute;
  left: -4px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--st-border);
}
.replay-path__item.is-done .replay-path__dot {
  background: #16a34a;
}
.replay-path__item.is-running .replay-path__dot {
  background: var(--st-primary);
}
.replay-path__order {
  flex: none;
  color: var(--st-text-tertiary);
  font-size: 11px;
}
.replay-path__legend {
  margin: -4px 0 6px;
  color: var(--st-text-tertiary);
  font-size: 11px;
  line-height: 1.5;
}
.replay-path__node {
  min-width: 0;
  overflow: hidden;
  color: var(--st-text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.replay-path__node small {
  color: var(--st-text-tertiary);
  font-size: 10px;
}
.replay-path__status {
  margin-left: auto;
  flex: none;
  font-size: 11px;
}
.replay-events__item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--st-border-lighter);
  font-size: 12px;
}
.replay-events__item:last-child {
  border-bottom: 0;
}
.replay-events__seq {
  flex: none;
  color: var(--st-text-tertiary);
  font-variant-numeric: tabular-nums;
}
.replay-events__type {
  flex: none;
  color: var(--st-text-primary);
  font-weight: 500;
}
.replay-events__flow {
  min-width: 0;
  overflow: hidden;
  color: var(--st-text-secondary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.replay-events__time {
  margin-left: auto;
  flex: none;
  color: var(--st-text-tertiary);
  font-size: 11px;
}
.replay-state {
  margin: 10px 0;
  color: var(--st-text-tertiary);
  font-size: 12px;
  line-height: 1.7;
}
.replay-state--error {
  color: #b45309;
}
.replay-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 24px 16px;
  text-align: center;
}
.replay-pending {
  margin: 12px 0 4px;
  padding: 12px 14px;
  border: 1px solid #fde68a;
  border-radius: 12px;
  background: #fffbeb;
}
.replay-pending__title {
  margin: 0 0 4px;
  color: #92400e;
  font-size: 13px;
  font-weight: 600;
}
.replay-pending__text {
  margin: 0;
  color: #a16207;
  font-size: 11px;
  line-height: 1.7;
}
.replay-kps {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin: 10px 0 14px;
}
.replay-kps__label {
  margin-right: 2px;
  color: var(--st-text-tertiary);
  font-size: 11px;
}
.replay-kp {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  padding: 4px 9px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 999px;
  background: var(--st-bg-subtle, #f8fafc);
  color: var(--st-text-secondary);
  font-size: 11px;
}
.replay-kp small {
  color: var(--st-text-tertiary);
  font-size: 10px;
}
.replay-chat__head {
  margin-top: 22px;
}
.replay-detail__foot {
  margin: 18px 0 0;
  color: var(--st-text-tertiary);
  font-size: 11px;
}
@media (max-width: 880px) {
  .replay-layout {
    grid-template-columns: 1fr;
  }
  .replay-list {
    flex-direction: row;
    overflow-x: auto;
    padding-bottom: 4px;
  }
  .replay-list__item {
    min-width: 220px;
  }
}
</style>
