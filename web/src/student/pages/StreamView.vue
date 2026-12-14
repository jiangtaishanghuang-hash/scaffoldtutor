<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { apiClient } from '@/api/client'
import { fetchStudentEvaluation, type EvaluationSummary } from '@/api/evaluations'
import HintLadder from '@/student/components/HintLadder.vue'
import AssessmentCard from '@/student/components/AssessmentCard.vue'
import StepBoard from '@/student/components/StepBoard.vue'
import StudentConfirmedPath from '@/student/components/StudentConfirmedPath.vue'
import SubmissionBox from '@/student/components/SubmissionBox.vue'
import ProgressPanel from '@/student/components/ProgressPanel.vue'
import KnowledgeMap from '@/student/components/KnowledgeMap.vue'
import TrendPanel from '@/student/components/TrendPanel.vue'
import TextReveal from '@/shared/components/TextReveal.vue'
import {
  getLearningMode,
  listRecentTurns,
  rememberLearningMode
} from '@/stores/recentTurns'
import type { NormalizedError } from '@/types'

const route = useRoute()
const router = useRouter()
const learningMode = ref<'class' | 'after_class'>('class')

const chunks = ref<string[]>([])
const loading = ref(true)
const errorMessage = ref('')
const evaluation = ref<EvaluationSummary | null>(null)
const modelMode = ref<'model' | 'stub' | null>(null)
const stubReason = ref('')
const stepBoardRef = ref<InstanceType<typeof StepBoard> | null>(null)
const activeTab = ref('step')

const CLASS_TABS = [
  { key: 'step', label: '本步' },
  { key: 'explain', label: '讲解' },
  { key: 'submit', label: '提交' }
]
const AFTER_TABS = [
  { key: 'review', label: '评价' },
  { key: 'progress', label: '进度' },
  { key: 'map', label: '地图' }
]

const tabs = computed(() => (learningMode.value === 'class' ? CLASS_TABS : AFTER_TABS))

const modeText = computed(() => {
  if (modelMode.value === 'model') {
    return '真实模型生成'
  }
  const reasons: Record<string, string> = {
    stub_requested: '演示模式（本次强制桩文本）',
    model_unavailable: '桩模式：未配置模型或不支持，以下为演示文本'
  }
  return reasons[stubReason.value] ?? '桩模式：以下为演示文本'
})

const modelBadge = computed(() => {
  if (modelMode.value === null) {
    return ''
  }
  return modelMode.value === 'model' ? '模型生成' : '演示文本'
})

const topicLabel = computed(() => {
  const recent = listRecentTurns().find((item) => item.turnId === turnId.value)
  return recent?.topic?.trim() || '学习回合'
})

const shortTurnId = computed(() =>
  turnId.value === '' ? '' : turnId.value.slice(0, 8)
)

function onMeta(meta: { model_mode: 'model' | 'stub'; reason?: string }): void {
  modelMode.value = meta.model_mode
  stubReason.value = meta.reason ?? ''
}

let controller: AbortController | undefined
let active = true
let nextSeq = 1
// 乱序缓冲：收到 seq 超前的帧先存起来，等缺口补上再按序落屏。
// 直接丢弃会让"丢一帧 = 后面全丢"，界面从此不再增长。
const pending = new Map<number, string>()

function currentTurnId(): string {
  const raw = route.params.turnId
  return Array.isArray(raw) ? (raw[0] ?? '') : raw
}

const turnId = computed(() => currentTurnId())

watch(turnId, (id) => {
  learningMode.value = getLearningMode(id)
})

watch(learningMode, (mode) => {
  rememberLearningMode(turnId.value, mode)
  activeTab.value = mode === 'class' ? 'step' : 'review'
})

async function loadEvaluation(): Promise<void> {
  if (turnId.value === '') {
    return
  }
  const result = await fetchStudentEvaluation(turnId.value)
  if (result.ok) {
    evaluation.value = result.data ?? null
  }
}

function flush(): void {
  for (;;) {
    const text = pending.get(nextSeq)
    if (text === undefined) {
      return
    }
    pending.delete(nextSeq)
    chunks.value.push(text)
    nextSeq += 1
  }
}

function onChunk(chunk: { seq: number; text: string }): void {
  if (chunk.seq < nextSeq) {
    return
  }
  pending.set(chunk.seq, chunk.text)
  flush()
}

function onDone(): void {
  if (!active) {
    return
  }
  // 收尾：若仍有缺口，按 seq 顺序把已收到的补上，避免整段内容丢失。
  for (const seq of [...pending.keys()].sort((a, b) => a - b)) {
    chunks.value.push(pending.get(seq) as string)
  }
  pending.clear()
  loading.value = false
}

function onError(error: NormalizedError): void {
  if (!active) {
    return
  }
  loading.value = false
  errorMessage.value = error.message
}

function goBack(): void {
  void router.push('/replay')
}

function switchMode(mode: 'class' | 'after_class'): void {
  if (learningMode.value === mode) {
    return
  }
  learningMode.value = mode
}

async function onMapSelect(nodeRef: string): Promise<void> {
  learningMode.value = 'class'
  activeTab.value = 'step'
  await nextTick()
  stepBoardRef.value?.focusNode(nodeRef)
}

function submitCurrentStep(): void {
  void stepBoardRef.value?.activate()
}

onMounted(() => {
  const id = currentTurnId()
  learningMode.value = getLearningMode(id)
  activeTab.value = learningMode.value === 'class' ? 'step' : 'review'
  if (id === '') {
    loading.value = false
    errorMessage.value = '未找到相关记录'
    return
  }
  controller = new AbortController()
  void loadEvaluation()
  void apiClient.streamTurn(
    id,
    { onChunk, onDone, onError, onMeta },
    controller.signal
  )
})

onBeforeUnmount(() => {
  active = false
  controller?.abort()
})
</script>

<template>
  <div class="st-page stream">
    <header class="st-hero-head stream-head">
      <div class="st-topbar">
        <button class="st-topbar__back" type="button" aria-label="返回" @click="goBack">
          <van-icon name="arrow-left" />
        </button>
        <span class="st-topbar__title">本课学习</span>
        <button class="st-topbar__more" type="button" aria-label="学习记录" @click="goBack">
          <van-icon name="records-o" />
        </button>
      </div>

      <div class="stream-head__body">
        <p class="stream-head__eyebrow">
          回合 {{ shortTurnId }}
          <span v-if="modelBadge" class="stream-head__pill">{{ modelBadge }}</span>
        </p>
        <h1 class="stream-head__title">{{ topicLabel }}</h1>
        <p class="stream-head__sub">
          {{ learningMode === 'class' ? '跟着步骤走，每一步都能回头看' : '看评价、看作答轨迹，把这次学明白' }}
        </p>
      </div>

      <div class="stream-mode" role="tablist" aria-label="学习节奏">
        <button
          type="button"
          class="stream-mode__item"
          :class="{ 'stream-mode__item--on': learningMode === 'class' }"
          role="tab"
          :aria-selected="learningMode === 'class'"
          @click="switchMode('class')"
        >
          课上学习
        </button>
        <button
          type="button"
          class="stream-mode__item"
          :class="{ 'stream-mode__item--on': learningMode === 'after_class' }"
          role="tab"
          :aria-selected="learningMode === 'after_class'"
          @click="switchMode('after_class')"
        >
          课后复习
        </button>
      </div>
    </header>

    <div class="st-sheet stream-sheet">
      <div class="st-content stream-body">
        <div class="st-tabs stream-tabs" role="tablist">
          <button
            v-for="tab in tabs"
            :key="tab.key"
            type="button"
            class="st-tab"
            :class="{ 'st-tab--active': activeTab === tab.key }"
            role="tab"
            :aria-selected="activeTab === tab.key"
            @click="activeTab = tab.key"
          >
            {{ tab.label }}
          </button>
        </div>

        <!-- 课上 · 本步：学习任务中心 -->
        <template v-if="learningMode === 'class' && activeTab === 'step'">
          <section class="st-card task-center">
            <div class="task-center__head">
              <span class="task-center__eyebrow">学习任务中心</span>
              <span class="st-tag st-tag--primary">今日任务</span>
            </div>
            <h2 class="task-center__title">{{ topicLabel }}</h2>
            <p class="task-center__criteria">
              完成标准：走完全部步骤 → 提交 1 份复盘 → 收到教师评价
            </p>
          </section>
          <AssessmentCard :turn-id="turnId" />
          <StepBoard ref="stepBoardRef" :turn-id="turnId" />
          <section class="task-center__assistant">
            <div class="task-center__assistant-head">
              <span class="task-center__assistant-badge">提示助手</span>
              <span class="task-center__assistant-sub">卡点提示 · 先给方向，再给线索</span>
            </div>
            <HintLadder :turn-id="turnId" />
          </section>
        </template>

        <!-- 课上 · 讲解 -->
        <template v-else-if="learningMode === 'class' && activeTab === 'explain'">
          <div v-if="loading" class="stream-loading">
            <van-loading size="20px" vertical>正在生成讲解</van-loading>
          </div>
          <p v-if="modelMode" class="stream-mode-tag" :class="`stream-mode-tag--${modelMode}`">
            {{ modeText }}
          </p>
          <p v-if="errorMessage" class="stream-error">{{ errorMessage }}</p>
          <article v-if="chunks.length > 0" class="st-card stream-explain">
            <p
              v-for="(text, index) in chunks"
              :key="index"
              class="stream-explain__para"
            >
              {{ text }}
            </p>
            <p v-if="loading" class="stream-explain__cursor">
              <van-loading size="14px">继续生成…</van-loading>
            </p>
          </article>
          <p v-else-if="!loading && !errorMessage" class="stream-hint">
            这一回合还没有讲解内容：计划被放行后，讲解会按步骤逐步生成。
          </p>
        </template>

        <!-- 课上 · 提交 -->
        <template v-else-if="learningMode === 'class' && activeTab === 'submit'">
          <SubmissionBox v-if="turnId !== ''" :turn-id="turnId" mode="class" />
        </template>

        <!-- 课后 · 评价 -->
        <template v-else-if="activeTab === 'review'">
          <section v-if="evaluation" class="st-card stream-eval">
            <div class="stream-eval__head">
              <div>
                <p class="stream-eval__eyebrow">教师评价</p>
                <h3 class="stream-eval__title">
                  {{ evaluation.comment ? '这次做得不错' : '评价已确认' }}
                </h3>
              </div>
              <span class="st-num stream-eval__score">{{ evaluation.score }}<small>分</small></span>
            </div>
            <p v-if="evaluation.comment" class="stream-eval__text">
              <TextReveal :text="evaluation.comment" :step="10" />
            </p>
            <p v-if="evaluation.feedback" class="stream-eval__text stream-eval__text--weak">
              {{ evaluation.feedback }}
            </p>
            <div class="stream-eval__refs">
              <span class="stream-eval__refs-label">依据</span>
              <span>{{ evaluation.evidenceRefs.join('、') || '无' }}</span>
            </div>
          </section>
          <section v-else class="st-empty">
            <van-icon name="comment-o" class="st-empty__icon" />
            <p class="st-empty__title">评价还没确认</p>
            <p class="st-empty__hint">教师确认后，分数与讲评会出现在这里。</p>
          </section>
          <SubmissionBox v-if="turnId !== ''" :turn-id="turnId" mode="after_class" />
          <StudentConfirmedPath v-if="turnId !== ''" :turn-id="turnId" />
        </template>

        <!-- 课后 · 进度 -->
        <template v-else-if="activeTab === 'progress'">
          <ProgressPanel v-if="turnId !== ''" :turn-id="turnId" />
          <TrendPanel v-if="turnId !== ''" :turn-id="turnId" />
        </template>

        <!-- 课后 · 地图 -->
        <template v-else-if="activeTab === 'map'">
          <KnowledgeMap v-if="turnId !== ''" :turn-id="turnId" @select="onMapSelect" />
        </template>
      </div>
    </div>

    <div
      v-if="learningMode === 'class' && activeTab === 'step' && stepBoardRef?.hasCurrent"
      class="st-bottom-action stream-action"
    >
      <button
        class="st-btn stream-action__btn"
        type="button"
        :disabled="!stepBoardRef?.canAct"
        @click="submitCurrentStep"
      >
        {{ stepBoardRef?.busy ? '提交中…' : stepBoardRef?.actionLabel }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.stream {
  padding-bottom: 88px;
}
.stream-head {
  padding-bottom: 0;
}
.stream-head__body {
  padding: 4px 16px 14px;
}
.stream-head__eyebrow {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: rgba(255, 255, 255, 0.72);
  font-size: 12px;
}
.stream-head__pill {
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.18);
  color: #fff;
  font-size: 11px;
}
.stream-head__title {
  margin: 6px 0 0;
  color: #fff;
  font-size: 22px;
  font-weight: 600;
  line-height: 1.35;
}
.stream-head__sub {
  margin: 6px 0 0;
  color: rgba(255, 255, 255, 0.78);
  font-size: 12px;
  line-height: 1.5;
}
.stream-mode {
  display: flex;
  gap: 6px;
  margin: 2px 16px 14px;
  padding: 3px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.16);
}
.stream-mode__item {
  flex: 1;
  padding: 8px 0;
  border: none;
  border-radius: 9px;
  background: transparent;
  color: rgba(255, 255, 255, 0.85);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background var(--st-duration-fast) var(--st-ease-standard),
    color var(--st-duration-fast) var(--st-ease-standard);
}
.stream-mode__item--on {
  background: #fff;
  color: var(--st-primary);
  font-weight: 600;
}
.stream-sheet {
  margin-top: -16px;
}
.stream-body {
  padding-top: 8px;
}
/* 页签内容切换：新挂载的块淡入 + 上移 8px，页签条本身不动。 */
.stream-body > :not(.stream-tabs) {
  animation: stream-panel-in var(--st-duration-base) var(--st-ease-decelerate) both;
}
@keyframes stream-panel-in {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
.stream-tabs {
  margin-bottom: 12px;
}

/* ---- 学习任务中心 ---- */
.task-center {
  border: 1px solid rgba(40, 120, 229, 0.18);
  background:
    radial-gradient(circle at 100% 0%, rgba(40, 120, 229, 0.12), transparent 55%),
    var(--st-bg-card);
}

.task-center__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.task-center__eyebrow {
  color: var(--st-primary);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.4px;
}

.task-center__title {
  margin: 6px 0 4px;
  color: var(--st-text-primary);
  font-size: 16px;
  font-weight: 700;
  line-height: 1.4;
}

.task-center__criteria {
  margin: 0;
  color: var(--st-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}

.task-center__assistant {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.task-center__assistant-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.task-center__assistant-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--st-primary);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
}

.task-center__assistant-sub {
  color: var(--st-text-secondary);
  font-size: 11px;
}

.stream-loading {
  display: flex;
  justify-content: center;
  padding: 28px 0;
  color: var(--st-text-secondary);
}
.stream-mode-tag {
  align-self: flex-start;
  margin: 0;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 1.6;
}
.stream-mode-tag--model {
  background: var(--st-success-light);
  color: var(--st-success);
}
.stream-mode-tag--stub {
  background: var(--st-warning-light);
  color: var(--st-warning);
}
.stream-error {
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--st-danger-light);
  color: var(--st-danger);
  font-size: 12px;
  line-height: 1.6;
}
.stream-hint {
  margin: 0;
  color: var(--st-text-secondary);
  font-size: 12px;
  line-height: 1.7;
}
.stream-explain {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.stream-explain__para {
  margin: 0;
  color: var(--st-text-primary);
  font-size: 15px;
  line-height: 1.8;
  white-space: pre-wrap;
  word-break: break-word;
  animation: stream-chunk-in 160ms var(--st-ease-standard) both;
}
/* SSE 每来一段只做 4px 上移+淡入；不做逐字打字机，避免长文本卡顿。 */
@keyframes stream-chunk-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
.stream-explain__cursor {
  margin: 0;
  color: var(--st-text-secondary);
  font-size: 12px;
}
.stream-eval__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.stream-eval__eyebrow {
  margin: 0;
  color: var(--st-text-secondary);
  font-size: 12px;
}
.stream-eval__title {
  margin: 4px 0 0;
  color: var(--st-text-primary);
  font-size: 17px;
  font-weight: 600;
}
.stream-eval__score {
  color: var(--st-primary);
  font-size: 28px;
  font-weight: 700;
  line-height: 1;
}
.stream-eval__score small {
  margin-left: 2px;
  font-size: 12px;
  font-weight: 500;
}
.stream-eval__text {
  margin: 10px 0 0;
  color: var(--st-text-primary);
  font-size: 14px;
  line-height: 1.75;
}
.stream-eval__text--weak {
  color: var(--st-text-regular);
}
.stream-eval__refs {
  display: flex;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--st-border-lighter);
  color: var(--st-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}
.stream-eval__refs-label {
  flex: none;
  color: var(--st-text-placeholder);
}
.stream-action {
  position: fixed;
  bottom: 0;
  left: 50%;
  z-index: 6;
  box-sizing: border-box;
  width: 100%;
  max-width: 430px;
  margin: 0;
  padding: 10px 16px calc(10px + env(safe-area-inset-bottom));
  background: linear-gradient(180deg, rgba(255, 255, 255, 0) 0%, #fff 30%);
  transform: translateX(-50%);
}
.stream-action__btn {
  width: 100%;
}
</style>
