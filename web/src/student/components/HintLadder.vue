<script setup lang="ts">
import { computed, ref } from 'vue'
import { toastError, toastInfo, toastSuccess } from '@/utils/toast'
import { fetchHint, submitHintGate, type HintResult } from '@/api/hints'
import AppIcon from '@/shared/components/AppIcon.vue'

const props = defineProps<{ turnId: string }>()

const MIN_REFLECTION_CHARS = 10
const MAX_REFLECTION_CHARS = 500

const hint = ref<HintResult | null>(null)
const asking = ref(false)
const reflection = ref('')
const submitting = ref(false)
const gateSubmitted = ref(false)
const exhausted = ref(false)
const blockedReason = ref('')

const level = computed(() => hint.value?.level ?? 0)
const gate = computed(() => hint.value?.gate ?? null)
const remaining = computed(() => hint.value?.hintsRemaining ?? 3)
/** 闸门未提交时禁止再要提示：两次提示必进闸门。 */
const gateBlocking = computed(
  () => gate.value !== null && !gateSubmitted.value
)
const askDisabled = computed(
  () => asking.value || exhausted.value || gateBlocking.value
)

const steps = computed(() => [
  { key: 1, label: '提示 1', done: level.value >= 1 },
  { key: 2, label: '提示 2', done: level.value >= 2 },
  { key: 3, label: '交思考', done: gateSubmitted.value },
  { key: 4, label: '提示 3', done: level.value >= 3 }
])

function explain(status: number, code: string): string {
  if (code === 'HINT_GATE_PENDING') {
    return '先写下你的思路，提交后才能继续要提示'
  }
  if (code === 'HINTS_EXHAUSTED') {
    return '提示已经用完，试着自己走完这一步'
  }
  if (code === 'TURN_NOT_RUNNING') {
    return '这段学习还没进入执行阶段，暂时不能要提示'
  }
  if (code === 'TURN_NOT_FOUND') {
    return '找不到这段学习记录'
  }
  if (status === 503) {
    return '服务暂不可用，请稍后重试'
  }
  return '暂时拿不到提示，请稍后重试'
}

async function onAsk(): Promise<void> {
  if (askDisabled.value) {
    return
  }
  asking.value = true
  blockedReason.value = ''
  const result = await fetchHint(props.turnId)
  asking.value = false
  if (!result.ok) {
    const code = result.error?.code ?? ''
    blockedReason.value = explain(result.status, code)
    if (code === 'HINTS_EXHAUSTED') {
      exhausted.value = true
    }
    if (code === 'HINT_GATE_PENDING') {
      gateSubmitted.value = false
    }
    return
  }
  const next = result.data
  if (!next) {
    blockedReason.value = explain(result.status, 'UNKNOWN')
    return
  }
  if (next.gate !== null && next.gate.gateId !== gate.value?.gateId) {
    gateSubmitted.value = false
    reflection.value = ''
  }
  hint.value = next
  if (next.fallbackUsed) {
    toastInfo('原提示未通过安全校验，已换成更保守的提示')
  }
}

async function onSubmit(): Promise<void> {
  const current = gate.value
  if (current === null || submitting.value) {
    return
  }
  const text = reflection.value.trim()
  if (text.length < MIN_REFLECTION_CHARS) {
    toastInfo(`至少写 ${MIN_REFLECTION_CHARS} 个字，说说你打算怎么做`)
    return
  }
  if (text.length > MAX_REFLECTION_CHARS) {
    toastInfo(`思考最多 ${MAX_REFLECTION_CHARS} 个字`)
    return
  }
  submitting.value = true
  const result = await submitHintGate(props.turnId, current.gateId, text)
  submitting.value = false
  if (!result.ok) {
    const code = result.error?.code ?? ''
    if (code === 'GATE_ALREADY_SUBMITTED') {
      gateSubmitted.value = true
      toastInfo('这份思考已经提交过了')
      return
    }
    if (code === 'REFLECTION_TOO_SHORT' || code === 'REFLECTION_TOO_LONG') {
      toastError(result.error?.message ?? '思考长度不符合要求')
      return
    }
    toastError(explain(result.status, code))
    return
  }
  gateSubmitted.value = true
  toastSuccess('已提交，继续下一步吧')
}
</script>

<template>
  <section class="hint-ladder">
    <header class="hint-ladder__head">
      <h3 class="hint-ladder__title">
        <AppIcon name="question" class="hint-ladder__title-icon" />
        卡点提示
      </h3>
      <span class="hint-ladder__remaining">还剩 {{ remaining }} 级</span>
    </header>

    <ol class="hint-ladder__steps">
      <li
        v-for="step in steps"
        :key="step.key"
        class="hint-ladder__step"
        :class="{ 'hint-ladder__step--done': step.done }"
      >
        {{ step.label }}
      </li>
    </ol>

    <p v-if="hint" class="hint-ladder__text">{{ hint.text }}</p>
    <p v-else class="hint-ladder__text hint-ladder__text--idle">
      卡住的时候点一下「要提示」：先给方向，再给线索，不会替你作答。
    </p>

    <p v-if="blockedReason" class="hint-ladder__blocked">{{ blockedReason }}</p>

    <div v-if="gate && !gateSubmitted" class="hint-ladder__gate">
      <p class="hint-ladder__gate-title">先说说你的思路，再继续</p>
      <ul v-if="gate.checklist.length > 0" class="hint-ladder__checklist">
        <li v-for="(item, index) in gate.checklist" :key="index">{{ item }}</li>
      </ul>
      <textarea
        v-model="reflection"
        class="hint-ladder__input"
        rows="3"
        :maxlength="MAX_REFLECTION_CHARS"
        placeholder="你打算先做什么、再看什么？"
      />
      <van-button
        size="small"
        type="primary"
        :loading="submitting"
        @click="onSubmit"
      >
        提交思考
      </van-button>
    </div>

    <p v-else-if="gateSubmitted" class="hint-ladder__done">
      思考已提交，可以继续要下一级提示。
    </p>

    <van-button
      size="small"
      :disabled="askDisabled"
      :loading="asking"
      block
      round
      class="hint-ladder__ask"
      @click="onAsk"
    >
      {{ gateBlocking ? '先提交思考' : exhausted ? '提示已用完' : '要提示' }}
    </van-button>
  </section>
</template>

<style scoped>
.hint-ladder {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 12px;
  background: #fff;
}
.hint-ladder__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.hint-ladder__title {
  margin: 0;
  font-size: 16px;
  color: var(--st-text-primary);
}
.hint-ladder__title-icon {
  margin-right: 4px;
  color: var(--st-primary);
}
.hint-ladder__remaining {
  font-size: 12px;
  color: var(--st-text-secondary);
}
.hint-ladder__steps {
  display: flex;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.hint-ladder__step {
  flex: 1;
  padding: 4px 0;
  border-radius: 999px;
  background: var(--st-bg-page);
  font-size: 12px;
  color: var(--st-text-secondary);
  text-align: center;
}
.hint-ladder__step--done {
  background: var(--st-primary-light);
  color: var(--st-primary);
}
.hint-ladder__text {
  margin: 0;
  font-size: 14px;
  line-height: 1.7;
  color: var(--st-text-primary);
}
.hint-ladder__text--idle {
  color: var(--st-text-secondary);
}
.hint-ladder__blocked {
  margin: 0;
  font-size: 13px;
  color: var(--st-danger);
}
.hint-ladder__gate {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border-radius: 10px;
  background: var(--st-bg-page);
}
.hint-ladder__gate-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.hint-ladder__checklist {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--st-text-regular);
}
.hint-ladder__input {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 1px solid var(--st-border-light);
  border-radius: 8px;
  font-size: 14px;
  line-height: 1.6;
  resize: vertical;
}
.hint-ladder__done {
  margin: 0;
  font-size: 13px;
  color: #07c160;
}
.hint-ladder__ask {
  margin-top: 2px;
}
</style>
