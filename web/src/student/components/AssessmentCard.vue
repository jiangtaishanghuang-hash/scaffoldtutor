<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { showToast } from 'vant'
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
  const result = await fetchAssessmentForm()
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '题库读取失败'
    return
  }
  form.value = result.data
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
  showToast('起点已记录，系统会按这个判断安排路径')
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
        五道小题，答完系统会标出哪些已掌握、哪些要复习；这决定学习路径从哪开始。
        不确定的题可以不答，不答会记为"还不确定"，而不是答错。
      </p>
    </header>

    <p v-if="loading" class="assess__hint">正在读取题目…</p>
    <p v-else-if="message !== ''" class="assess__error">{{ message }}</p>

    <div v-if="form !== null" class="assess__list">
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
        <span class="assess__node">{{ judgement.nodeRef }}</span>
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
  border: 1px solid #ebedf0;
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
  color: #969799;
}

.assess__item {
  padding: 10px 0;
  border-top: 1px solid #f2f3f5;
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
  color: #969799;
}

.assess__results {
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}

.assess__result {
  padding: 8px 0;
  border-top: 1px solid #f2f3f5;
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
  background: #f2f3f5;
  color: #646566;
}

.assess__level--mastered {
  background: #e8f7ee;
  color: #07c160;
}

.assess__level--needs_review {
  background: #fff4e5;
  color: #ff976a;
}

.assess__level--unknown {
  background: #f2f3f5;
  color: #969799;
}

.assess__score {
  margin-left: 8px;
  color: #969799;
}

.assess__details {
  margin: 6px 0 0;
  padding-left: 16px;
  color: #646566;
}

.assess__expected {
  color: #ee0a24;
}

.assess__hint {
  margin: 12px 0 0;
  font-size: 12px;
  color: #969799;
}

.assess__error {
  margin: 12px 0 0;
  font-size: 12px;
  color: #ee0a24;
}
</style>
