<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { showToast } from 'vant'
import { fetchTurnSteps, type TurnStep } from '@/api/steps'
import {
  createSubmission,
  fetchSubmissions,
  type Submission
} from '@/api/submissions'

const props = defineProps<{ turnId: string }>()

const content = ref('')
const nodeRef = ref('')
const steps = ref<TurnStep[]>([])
const items = ref<Submission[]>([])
const loading = ref(false)
const busy = ref(false)
const message = ref('')

const canSubmit = computed(
  () => content.value.trim() !== '' && !busy.value && content.value.length <= 4000
)

function nodeOptions(): { text: string; value: string }[] {
  const seen = new Set<string>()
  return steps.value
    .filter((step) => {
      if (seen.has(step.nodeRef)) {
        return false
      }
      seen.add(step.nodeRef)
      return true
    })
    .map((step) => ({ text: step.nodeRef, value: step.nodeRef }))
}

async function load(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  loading.value = true
  const snapshot = await fetchSubmissions(props.turnId)
  loading.value = false
  if (!snapshot.ok || !snapshot.data) {
    message.value = snapshot.error?.message ?? '提交记录读取失败'
    return
  }
  items.value = snapshot.data.items
  if (steps.value.length === 0) {
    const stepsResult = await fetchTurnSteps(props.turnId)
    if (stepsResult.ok && stepsResult.data) {
      steps.value = stepsResult.data.steps
    }
  }
}

async function onSubmit(): Promise<void> {
  if (!canSubmit.value) {
    return
  }
  busy.value = true
  const result = await createSubmission(
    props.turnId,
    content.value,
    nodeRef.value === '' ? null : nodeRef.value
  )
  busy.value = false
  if (!result.ok) {
    message.value = result.error?.message ?? '提交失败'
    return
  }
  message.value = ''
  content.value = ''
  showToast('已提交，批改时可按证据编号引用')
  await load()
}

watch(
  () => props.turnId,
  () => void load()
)

onMounted(() => void load())
</script>

<template>
  <section class="submit">
    <div class="submit__head">
      <h3 class="submit__title">提交我的思路 / 作业</h3>
      <span class="submit__count">{{ items.length }} 份</span>
    </div>
    <p class="submit__desc">
      提交后进入证据目录，教师批改与 AI 草稿会按
      <strong>E 编号</strong> 引用它——所以请写能核对的过程，而不只是答案。
    </p>
    <van-field
      v-model="content"
      class="submit__input"
      type="textarea"
      rows="3"
      maxlength="4000"
      show-word-limit
      placeholder="写下你的推导、卡住的地方或结论，便于教师核对"
    />
    <div class="submit__row">
      <van-field
        v-model="nodeRef"
        class="submit__select"
        is-link
        readonly
        label="关联节点"
        placeholder="可不选"
        @click="showToast('在下方列表中选择')"
      />
      <van-button
        class="submit__button"
        type="primary"
        size="small"
        :disabled="!canSubmit"
        :loading="busy"
        @click="onSubmit"
      >
        提交
      </van-button>
    </div>
    <van-radio-group v-if="nodeOptions().length > 0" v-model="nodeRef" class="submit__nodes">
      <van-radio
        v-for="option in nodeOptions()"
        :key="option.value"
        :name="option.value"
        class="submit__node"
      >
        {{ option.text }}
      </van-radio>
    </van-radio-group>
    <p v-if="message" class="submit__message">{{ message }}</p>
    <ul v-if="items.length > 0" class="submit__list">
      <li v-for="item in items" :key="item.submissionId" class="submit__item">
        <div class="submit__item-head">
          <span class="submit__item-node">{{ item.nodeRef ?? '未标注节点' }}</span>
          <span class="submit__item-meta">{{ item.charCount }} 字</span>
        </div>
        <p class="submit__item-text">{{ item.content }}</p>
      </li>
    </ul>
    <p v-else-if="!loading" class="submit__empty">
      还没有提交物。写一段思路，批改就能引用它，而不是只引用系统事件。
    </p>
  </section>
</template>

<style scoped>
.submit {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border-radius: 12px;
  background: #fff;
}
.submit__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.submit__title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}
.submit__count {
  font-size: 12px;
  color: #969799;
}
.submit__desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: #646566;
}
.submit__input {
  padding: 0;
}
.submit__row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.submit__select {
  flex: 1;
  padding: 0;
}
.submit__button {
  flex: none;
}
.submit__nodes {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.submit__node {
  font-size: 12px;
}
.submit__message {
  margin: 0;
  font-size: 12px;
  color: #ee0a24;
}
.submit__list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 4px 0 0;
  padding: 0;
  list-style: none;
}
.submit__item {
  padding: 8px;
  border-radius: 8px;
  background: #f7f8fa;
}
.submit__item-head {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: #646566;
}
.submit__item-text {
  margin: 4px 0 0;
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
.submit__empty {
  margin: 0;
  font-size: 12px;
  color: #969799;
}
</style>
