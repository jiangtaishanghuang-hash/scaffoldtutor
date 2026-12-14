<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { toastInfo, toastSuccess } from '@/utils/toast'
import { fetchTurnSteps, type TurnStep } from '@/api/steps'
import {
  createSubmission,
  fetchSubmissions,
  type Submission
} from '@/api/submissions'
import AppIcon from '@/shared/components/AppIcon.vue'
import { useCelebrationStore } from '@/stores/celebration'

const props = withDefaults(
  defineProps<{ turnId: string; mode?: 'class' | 'after_class' }>(),
  { mode: 'class' }
)

const celebration = useCelebrationStore()

const content = ref('')
const nodeRef = ref('')
const steps = ref<TurnStep[]>([])
const items = ref<Submission[]>([])
const loading = ref(false)
const busy = ref(false)
const message = ref('')
const revisionTarget = ref<Submission | null>(null)
const latest = computed(() => items.value[items.value.length - 1] ?? null)
const olderItems = computed(() => items.value.slice(0, -1).reverse())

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
    nodeRef.value === '' ? null : nodeRef.value,
    revisionTarget.value?.submissionId
  )
  busy.value = false
  if (!result.ok) {
    message.value = result.error?.message ?? '提交失败'
    return
  }
  message.value = ''
  content.value = ''
  revisionTarget.value = null
  toastSuccess('已提交，批改时可按证据编号引用')
  celebration.celebrate({
    title: '复盘已提交',
    detail: '教师批改时可以按证据编号引用',
    tone: 'submit'
  })
  await load()
}

function startRevision(item: Submission): void {
  revisionTarget.value = item
  content.value = ''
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
      <h3 class="submit__title">
        <AppIcon name="draft" class="submit__title-icon" />
        提交我的思路 / 作业
      </h3>
      <span class="submit__count">{{ items.length }} 份</span>
    </div>
    <p class="submit__desc">
      提交后进入证据目录，教师批改与 AI 草稿会按
      <strong>E 编号</strong> 引用它——所以请写能核对的过程，而不只是答案。
    </p>
    <p class="submit__loop">
      复盘不只是小结：教师确认评价后，它会成为下一轮计划的依据（薄弱点、练习方向都会参考这次提交）。
    </p>
    <p v-if="revisionTarget" class="submit__revision-note">
      正在修订第 {{ revisionTarget.revisionNo }} 版。原提交会保留在历史中。
      <van-button size="mini" plain @click="revisionTarget = null">取消修订</van-button>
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
        @click="toastInfo('在下方列表中选择')"
      />
      <van-button
        class="submit__button"
        type="primary"
        size="small"
        :disabled="!canSubmit"
        :loading="busy"
        @click="onSubmit"
      >
        {{ revisionTarget ? '\u63d0\u4ea4\u4fee\u8ba2' : '\u63d0\u4ea4' }}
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
    <section v-if="latest" class="submit__latest">
      <div class="submit__item-head">
        <strong>最新提交 · 第 {{ latest.revisionNo }} 版</strong>
        <span class="submit__item-meta">{{ new Date(latest.createdAt).toLocaleString() }}</span>
      </div>
      <p class="submit__item-text">{{ latest.content }}</p>
      <van-button
        v-if="mode === 'after_class'"
        size="small"
        plain
        @click="startRevision(latest)"
      >
        根据反馈提交修订版
      </van-button>
    </section>
    <details v-if="mode === 'after_class' && olderItems.length > 0" class="submit__history">
      <summary>查看历史提交（{{ olderItems.length }} 条）</summary>
      <ul class="submit__list">
      <li v-for="item in olderItems" :key="item.submissionId" class="submit__item">
        <div class="submit__item-head">
          <span class="submit__item-node">第 {{ item.revisionNo }} 版 · {{ item.nodeRef ?? '未标注节点' }}</span>
          <span class="submit__item-meta">{{ new Date(item.createdAt).toLocaleString() }}</span>
        </div>
        <p class="submit__item-text">{{ item.content }}</p>
        <p v-if="item.supersedesId" class="submit__item-meta">修订自前一版</p>
      </li>
      </ul>
    </details>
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
.submit__loop {
  margin: 0;
  padding: 8px 10px;
  border-left: 3px solid var(--st-primary);
  border-radius: 0 8px 8px 0;
  background: var(--st-primary-light);
  color: var(--st-primary);
  font-size: 12px;
  line-height: 1.6;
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
.submit__title-icon {
  margin-right: 4px;
  color: var(--st-primary);
}
.submit__count {
  font-size: 12px;
  color: var(--st-text-secondary);
}
.submit__desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--st-text-regular);
}
.submit__revision-note {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 0;
  font-size: 12px;
  color: var(--st-primary);
}
.submit__latest {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px;
  border: 1px solid #c8e2ff;
  border-radius: 8px;
  background: var(--st-primary-light);
}
.submit__history summary {
  padding: 8px 0;
  color: var(--st-primary);
  font-size: 12px;
  cursor: pointer;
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
  color: var(--st-danger);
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
  background: var(--st-bg-page);
}
.submit__item-head {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--st-text-regular);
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
  color: var(--st-text-secondary);
}
</style>
