<script setup lang="ts">
import { nodeRefLabel } from '@/utils/labels'
import { computed, onMounted, ref, watch } from 'vue'
import { toastSuccess } from '@/utils/toast'
import { fetchCurrentPlan } from '@/api/planVersions'
import { useCelebrationStore } from '@/stores/celebration'
import {
  fetchAssessmentForm,
  fetchAssessments,
  submitAssessment,
  type Assessment,
  type AssessmentForm,
  type AssessmentJudgement,
  type AssessmentLevel
} from '@/api/assessments'

const props = defineProps<{ turnId: string }>()

const celebration = useCelebrationStore()

const form = ref<AssessmentForm | null>(null)
const answers = ref<Record<string, string>>({})
const items = ref<Assessment[]>([])
const judgements = ref<AssessmentJudgement[]>([])
const loading = ref(false)
const busy = ref(false)
const message = ref('')

const answeredCount = computed(
  () => Object.values(answers.value).filter((value) => value !== '').length
)
const canSubmit = computed(
  () => form.value !== null && answeredCount.value > 0 && !busy.value
)

const LEVEL_LABELS: Record<AssessmentLevel, string> = {
  mastered: '已掌握',
  needs_review: '需要复习',
  unknown: '还不确定'
}

const VERDICT_LABELS: Record<string, string> = {
  correct: '对',
  wrong: '错',
  unknown: '未答 / 不确定'
}

function levelLabel(level: AssessmentLevel): string {
  return LEVEL_LABELS[level]
}

function verdictLabel(verdict: string): string {
  return VERDICT_LABELS[verdict] ?? verdict
}

function optionsOf(questionId: string): { text: string; value: string }[] {
  const question = form.value?.questions.find((item) => item.id === questionId)
  if (!question) {
    return []
  }
  return Object.entries(question.options).map(([value, text]) => ({ value, text }))
}

async function loadForm(): Promise<void> {
  const [result, planResult] = await Promise.all([
    fetchAssessmentForm(props.turnId),
    fetchCurrentPlan(props.turnId)
  ])
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '题库读取失败'
    return
  }
  const planRefs =
    planResult.ok && planResult.data?.available === true
      ? new Set(planResult.data.nodes.map((node) => node.nodeRef))
      : new Set<string>()
  form.value = {
    ...result.data,
    questions: result.data.questions.filter((question) => planRefs.has(question.nodeRef))
  }
}

async function loadAssessments(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  const result = await fetchAssessments(props.turnId)
  if (!result.ok || !result.data) {
    // 还没提交过时后端返回空列表而不是错误；真错了就安静一点，别打断课堂流
    return
  }
  items.value = result.data.items
}

async function load(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  loading.value = true
  await Promise.all([loadForm(), loadAssessments()])
  loading.value = false
}

async function onSubmit(): Promise<void> {
  if (!canSubmit.value) {
    return
  }
  busy.value = true
  const result = await submitAssessment(props.turnId, answers.value)
  busy.value = false
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '提交失败'
    return
  }
  items.value = result.data.items
  judgements.value = result.data.judgements
  message.value = ''
  toastSuccess('起点已记录，系统会按这个判断安排路径')
  celebration.celebrate({
    title: '起点已记录',
    detail: '系统会按这份前测安排学习路径',
    tone: 'submit'
  })
}

onMounted(() => {
  void load()
})

watch(
  () => props.turnId,
  () => {
    void load()
  }
)
</script>

<template>
  <section class="assess">
    <header class="assess__head">
      <h3 class="assess__title">先说说你的起点</h3>
      <p class="assess__desc">
        只考当前计划覆盖的知识点，答完系统会标出哪些已掌握、哪些要复习；这决定学习路径从哪开始。
        不确定的题可以不答，不答会记为"还不确定"，而不是答错。
      </p>
    </header>

    <p v-if="loading" class="assess__hint">正在读取题目…</p>
    <p v-else-if="message !== ''" class="assess__error">{{ message }}</p>
    <p
      v-else-if="form !== null && form.questions.length === 0 && items.length === 0"
      class="assess__hint"
    >
      该计划暂无匹配前测，可直接开始学习。
    </p>

    <div v-if="form !== null && form.questions.length > 0" class="assess__list">
      <div
        v-for="question in form.questions"
        :key="question.id"
        class="assess__item"
      >
        <p class="assess__prompt">{{ question.prompt }}</p>
        <van-radio-group v-model="answers[question.id]" class="assess__options">
          <van-radio
            v-for="option in optionsOf(question.id)"
            :key="option.value"
            :name="option.value"
          >
            {{ option.text }}
          </van-radio>
        </van-radio-group>
      </div>
      <div class="assess__actions">
        <span class="assess__count">已答 {{ answeredCount }} / {{ form.questions.length }}</span>
        <van-button
          type="primary"
          size="small"
          :loading="busy"
          :disabled="!canSubmit"
          @click="onSubmit"
        >
          记录起点
        </van-button>
      </div>
    </div>

    <ul v-if="judgements.length > 0" class="assess__results">
      <li v-for="judgement in judgements" :key="judgement.nodeRef" class="assess__result">
        <span class="assess__node">{{ nodeRefLabel(judgement.nodeRef) }}</span>
        <span class="assess__level" :class="`assess__level--${judgement.level}`">
          {{ levelLabel(judgement.level) }}
        </span>
        <span class="assess__score">{{ judgement.correct }} / {{ judgement.total }}</span>
        <ul class="assess__details">
          <li
            v-for="question in judgement.questions"
            :key="question.questionId"
            class="assess__detail"
          >
            {{ question.questionId }}：{{ verdictLabel(question.verdict) }}
            <span v-if="question.verdict === 'wrong'" class="assess__expected">
              （正确答案 {{ question.expected }}，你选 {{ question.answer || '—' }}）
            </span>
          </li>
        </ul>
      </li>
    </ul>

    <p v-else-if="items.length > 0" class="assess__hint">
      已记录起点；重新作答会按知识点覆盖，不追加。
    </p>
  </section>
</template>

<style scoped>
.assess {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 12px;
  background: #fff;
}

.assess__title {
  margin: 0 0 6px;
  font-size: 16px;
  font-weight: 600;
}

.assess__desc {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--st-text-secondary);
}

.assess__item {
  padding: 10px 0;
  border-top: 1px solid var(--st-bg-page);
}

.assess__prompt {
  margin: 0 0 8px;
  font-size: 14px;
  line-height: 1.5;
}

.assess__options {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.assess__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12px;
}

.assess__count {
  font-size: 12px;
  color: var(--st-text-secondary);
}

.assess__results {
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}

.assess__result {
  padding: 8px 0;
  border-top: 1px solid var(--st-bg-page);
  font-size: 13px;
}

.assess__node {
  font-weight: 600;
}

.assess__level {
  margin-left: 8px;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 12px;
  background: var(--st-bg-page);
  color: var(--st-text-regular);
}

.assess__level--mastered {
  background: var(--st-success-light);
  color: var(--st-success);
}

.assess__level--needs_review {
  background: var(--st-warning-light);
  color: var(--st-warning);
}

.assess__level--unknown {
  background: var(--st-bg-page);
  color: var(--st-text-secondary);
}

.assess__score {
  margin-left: 8px;
  color: var(--st-text-secondary);
}

.assess__details {
  margin: 6px 0 0;
  padding-left: 16px;
  color: var(--st-text-regular);
}

.assess__expected {
  color: var(--st-danger);
}

.assess__hint {
  margin: 12px 0 0;
  font-size: 12px;
  color: var(--st-text-secondary);
}

.assess__error {
  margin: 12px 0 0;
  font-size: 12px;
  color: var(--st-danger);
}
</style>
