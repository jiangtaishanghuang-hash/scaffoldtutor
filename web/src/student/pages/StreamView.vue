<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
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
import { getLearningMode, rememberLearningMode } from '@/stores/recentTurns'
import type { NormalizedError } from '@/types'

const route = useRoute()
const learningMode = ref<'class' | 'after_class'>('class')

const chunks = ref<string[]>([])
const loading = ref(true)
const errorMessage = ref('')
const evaluation = ref<EvaluationSummary | null>(null)
const modelMode = ref<'model' | 'stub' | null>(null)
const stubReason = ref('')
const stepBoardRef = ref<InstanceType<typeof StepBoard> | null>(null)

function onMapSelect(nodeRef: string): void {
  stepBoardRef.value?.focusNode(nodeRef)
}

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

onMounted(() => {
  const id = currentTurnId()
  learningMode.value = getLearningMode(id)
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
  <section class="page">
    <div class="page__body">
      <section class="page__mode-switch" aria-label="学习节奏">
        <div class="page__mode-buttons">
          <van-button
            size="small"
            :type="learningMode === 'class' ? 'primary' : 'default'"
            @click="learningMode = 'class'"
          >
            课上学习
          </van-button>
          <van-button
            size="small"
            :type="learningMode === 'after_class' ? 'primary' : 'default'"
            @click="learningMode = 'after_class'"
          >
            课后复习
          </van-button>
        </div>
        <p class="page__mode-hint">
          {{ learningMode === 'class' ? '按步骤学习并阶段性提交思路。' : '查看教师反馈，修订作业并回看提交历史。' }}
        </p>
      </section>
      <div v-if="loading" class="page__loading">
        <van-loading size="20px" vertical>正在生成</van-loading>
      </div>
      <p v-if="modelMode" class="page__mode" :class="`page__mode--${modelMode}`">
        {{ modeText }}
      </p>
      <p v-for="(text, index) in chunks" :key="index" class="page__chunk">
        {{ text }}
      </p>
      <p v-if="errorMessage" class="page__error">{{ errorMessage }}</p>

      <AssessmentCard v-if="turnId !== '' && learningMode === 'class'" :turn-id="turnId" />

      <StepBoard v-if="learningMode === 'class'" ref="stepBoardRef" :turn-id="turnId" />

      <StudentConfirmedPath v-if="turnId !== '' && learningMode === 'after_class'" :turn-id="turnId" />

      <SubmissionBox
        v-if="turnId !== ''"
        :turn-id="turnId"
        :mode="learningMode"
      />

      <ProgressPanel v-if="turnId !== '' && learningMode === 'after_class'" :turn-id="turnId" />

      <KnowledgeMap
        v-if="turnId !== '' && learningMode === 'after_class'"
        :turn-id="turnId"
        @select="onMapSelect"
      />

      <TrendPanel v-if="turnId !== '' && learningMode === 'after_class'" :turn-id="turnId" />

      <section v-if="evaluation && learningMode === 'after_class'" class="page__eval">
        <div class="page__eval-head">
          <h3 class="page__eval-title">教师评价</h3>
          <span class="page__eval-score">{{ evaluation.score }} 分</span>
        </div>
        <p v-if="evaluation.comment" class="page__eval-text">
          {{ evaluation.comment }}
        </p>
        <p v-if="evaluation.feedback" class="page__eval-text page__eval-text--weak">
          {{ evaluation.feedback }}
        </p>
        <p class="page__eval-refs">
          依据：{{ evaluation.evidenceRefs.join('、') || '无' }}
        </p>
      </section>

      <HintLadder v-if="turnId !== '' && learningMode === 'class'" :turn-id="turnId" />
    </div>
  </section>
</template>

<style scoped>
.page {
  min-height: 100%;
  box-sizing: border-box;
  padding: 16px;
}
.page__body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.page__mode-switch {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border: 1px solid #ebedf0;
  border-radius: 12px;
  background: #fff;
}
.page__mode-buttons {
  display: flex;
  gap: 8px;
}
.page__mode-hint {
  margin: 0;
  font-size: 12px;
  color: #646566;
}
.page__loading {
  display: flex;
  justify-content: center;
  padding: 24px 0;
  color: #969799;
}
.page__chunk {
  margin: 0;
  font-size: 15px;
  line-height: 1.7;
  color: #323233;
  white-space: pre-wrap;
  word-break: break-word;
}
.page__error {
  margin: 0;
  padding: 8px 12px;
  font-size: 13px;
  color: #ee0a24;
  background: #fff1f0;
  border-radius: 6px;
}
.page__mode {
  margin: 0;
  align-self: flex-start;
  padding: 4px 10px;
  font-size: 12px;
  line-height: 1.6;
  border-radius: 999px;
}
.page__mode--model {
  color: #07c160;
  background: #f0fff5;
  border: 1px solid #b7ebc6;
}
.page__mode--stub {
  color: #ad6800;
  background: #fffbe6;
  border: 1px solid #ffe58f;
}
.page__eval {
  padding: 14px;
  border: 1px solid #ebedf0;
  border-radius: 12px;
  background: #fff;
}
.page__eval-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.page__eval-title {
  margin: 0;
  font-size: 16px;
  color: #323233;
}
.page__eval-score {
  font-size: 18px;
  font-weight: 600;
  color: #1989fa;
}
.page__eval-text {
  margin: 8px 0 0;
  font-size: 14px;
  line-height: 1.7;
  color: #323233;
}
.page__eval-text--weak {
  color: #646566;
}
.page__eval-refs {
  margin: 8px 0 0;
  font-size: 12px;
  color: #969799;
}
</style>
