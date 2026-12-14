<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { nodeRefLabel } from '@/utils/labels'
import { fetchMastery, checkMastery, type MasteryCriterion, type MasteryState } from '@/api/mastery'
import { toastError, toastSuccess } from '@/utils/toast'

const props = defineProps<{
  turnId: string
  orderNo: number
  nodeRef: string
  nodeTitle: string
  stepStatus: string
}>()

const state = ref<MasteryState | null>(null)
const answers = ref<Record<string, string>>({})
const loading = ref(false)
const busy = ref(false)

const criteria = computed<MasteryCriterion[]>(() => state.value?.criteria ?? [])
const missing = computed(() => state.value?.latest?.missing ?? [])
const passed = computed(() => state.value?.status === 'PASSED')
const active = computed(() => props.stepStatus === 'RUNNING')

function optionsOf(criterion: MasteryCriterion): { value: string; text: string }[] {
  return Object.entries(criterion.options ?? {}).map(([value, text]) => ({ value, text }))
}

function answerOf(id: string): string {
  return answers.value[id] ?? ''
}

function setAnswer(id: string, value: string): void {
  answers.value = { ...answers.value, [id]: value }
}

function onTextInput(id: string, event: Event): void {
  const target = event.target as HTMLInputElement | HTMLTextAreaElement | null
  setAnswer(id, target?.value ?? '')
}

async function load(): Promise<void> {
  if (!active.value) {
    return
  }
  loading.value = true
  const result = await fetchMastery(props.turnId, props.orderNo)
  loading.value = false
  if (!result.ok || !result.data) {
    toastError(result.error?.message ?? '过关条件加载失败')
    return
  }
  state.value = result.data
  const latest = result.data.latest
  if (latest) {
    const seeded: Record<string, string> = {}
    for (const c of latest.criteria) {
      if (c.answer) seeded[c.id] = c.answer
    }
    answers.value = seeded
  }
}

async function submit(): Promise<void> {
  if (!state.value || !active.value || busy.value) {
    return
  }
  const blank = criteria.value.find((c) => !answerOf(c.id).trim())
  if (blank) {
    toastError('先把每道过关题都答完整')
    return
  }
  busy.value = true
  const result = await checkMastery(props.turnId, props.orderNo, answers.value)
  busy.value = false
  if (!result.ok || !result.data) {
    toastError(result.error?.message ?? '判定失败，请稍后重试')
    return
  }
  state.value = result.data
  if (result.data.status === 'PASSED') {
    toastSuccess('过关条件已满足，可以完成本步')
  } else {
    toastError('还没过关，看看下面还差哪一项')
  }
}

onMounted(load)
watch(
  () => [props.turnId, props.orderNo, props.stepStatus],
  () => {
    state.value = null
    answers.value = {}
    void load()
  }
)
</script>

<template>
  <section v-if="state" class="kp-mastery" aria-label="知识点过关">
    <header class="kp-mastery__head">
      <div>
        <p class="kp-mastery__eyebrow">当前知识点</p>
        <h3>{{ nodeTitle || state.nodeTitle || nodeRefLabel(state.nodeRef) }}</h3>
        <p class="kp-mastery__hint">{{ state.configured ? '过关不是打分：按标准答对，系统才允许完成本步。' : '本知识点暂未配置过关题；完成本步不拦截。' }}</p>
      </div>
      <span class="kp-mastery__status" :class="{ 'is-passed': passed, 'is-optional': !state.configured }">
        {{ !state.configured ? '无需过关' : passed ? '已过关' : '待过关' }}
      </span>
    </header>

    <div v-if="loading" class="kp-mastery__loading">正在加载过关条件…</div>

    <template v-else-if="state.configured">
    <div class="kp-mastery__list">
      <div v-for="(criterion, index) in criteria" :key="criterion.id" class="kp-mastery__item">
        <p class="kp-mastery__prompt">
          <span>{{ index + 1 }}</span>{{ criterion.prompt }}
        </p>

        <div v-if="criterion.type === 'choice'" class="kp-mastery__options">
          <button
            v-for="option in optionsOf(criterion)"
            :key="option.value"
            type="button"
            class="kp-mastery__option"
            :class="{ 'is-active': answerOf(criterion.id) === option.value }"
            :disabled="!active || busy"
            @click="setAnswer(criterion.id, option.value)"
          >
            <b>{{ option.value }}</b>{{ option.text }}
          </button>
        </div>

        <input
          v-else-if="criterion.type === 'fill'"
          class="kp-mastery__input"
          :value="answerOf(criterion.id)"
          :disabled="!active || busy"
          placeholder="输入答案，例如 (1, 2)"
          @input="onTextInput(criterion.id, $event)"
        />

        <textarea
          v-else
          class="kp-mastery__textarea"
          :value="answerOf(criterion.id)"
          :disabled="!active || busy"
          rows="3"
          placeholder="用自己的话解释，至少写清关键步骤"
          @input="onTextInput(criterion.id, $event)"
        />
      </div>
    </div>

    <p v-if="missing.length" class="kp-mastery__missing">
      还差：{{ missing.join('、') }}
    </p>
    <p v-else-if="passed" class="kp-mastery__passed">
      三项都过了。现在可以点“完成本步”，系统会记下这次判定。
    </p>

    <button
      type="button"
      class="kp-mastery__submit"
      :disabled="!active || busy || loading"
      @click="submit"
    >
      {{ busy ? '判定中…' : passed ? '重新判定' : '提交过关判定' }}
    </button>
    <p v-if="!active" class="kp-mastery__readonly">本步不在进行中，过关条件只读。</p>
    </template>
    <p v-else class="kp-mastery__readonly">本知识点暂未配置过关题；完成本步不拦截。</p>
  </section>
</template>

<style scoped>
.kp-mastery {
  margin: 0 0 14px;
  padding: 14px;
  border: 1px solid #dbeafe;
  border-radius: 12px;
  background: linear-gradient(180deg, #f8fbff 0%, #ffffff 100%);
}
.kp-mastery__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}
.kp-mastery__eyebrow {
  margin: 0;
  color: #2563eb;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
}
.kp-mastery__head h3 {
  margin: 2px 0 4px;
  color: #0f172a;
  font-size: 15px;
}
.kp-mastery__hint {
  margin: 0;
  color: #64748b;
  font-size: 11px;
  line-height: 1.5;
}
.kp-mastery__status {
  flex: none;
  padding: 3px 8px;
  border-radius: 999px;
  background: #fef3c7;
  color: #92400e;
  font-size: 11px;
  font-weight: 700;
}
.kp-mastery__status.is-passed {
  background: #ccfbf1;
  color: #0f766e;
}
.kp-mastery__status.is-optional {
  background: #f1f5f9;
  color: #64748b;
}
.kp-mastery__loading,
.kp-mastery__readonly {
  margin: 10px 0 0;
  color: #64748b;
  font-size: 12px;
}
.kp-mastery__list {
  display: grid;
  gap: 10px;
  margin-top: 12px;
}
.kp-mastery__item {
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #fff;
}
.kp-mastery__prompt {
  display: flex;
  gap: 7px;
  margin: 0 0 8px;
  color: #1e293b;
  font-size: 12px;
  line-height: 1.55;
}
.kp-mastery__prompt span {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 17px;
  height: 17px;
  border-radius: 50%;
  background: #dbeafe;
  color: #1d4ed8;
  font-size: 10px;
  font-weight: 700;
}
.kp-mastery__options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.kp-mastery__option {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 8px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  color: #334155;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.kp-mastery__option b {
  color: #2563eb;
}
.kp-mastery__option.is-active {
  border-color: #2563eb;
  background: #eff6ff;
}
.kp-mastery__input,
.kp-mastery__textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  color: #1e293b;
  font-size: 12px;
  font-family: inherit;
}
.kp-mastery__textarea {
  resize: vertical;
}
.kp-mastery__missing,
.kp-mastery__passed {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.5;
}
.kp-mastery__missing {
  color: #b45309;
}
.kp-mastery__passed {
  color: #0f766e;
}
.kp-mastery__submit {
  width: 100%;
  margin-top: 10px;
  padding: 9px 12px;
  border: 0;
  border-radius: 8px;
  background: #2563eb;
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}
.kp-mastery__submit:disabled {
  background: #94a3b8;
  cursor: not-allowed;
}
</style>
