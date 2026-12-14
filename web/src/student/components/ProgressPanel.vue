<script setup lang="ts">
import { nodeRefLabel } from '@/utils/labels'
import { computed, onMounted, ref, watch } from 'vue'
import {
  fetchProgress,
  LEVEL_LABELS,
  type ProgressLevel,
  type ProgressSummary
} from '@/api/progress'

const props = defineProps<{ turnId: string }>()

const summary = ref<ProgressSummary | null>(null)
const loading = ref(false)
const message = ref('')
const expanded = ref<Record<string, boolean>>({})

const ORDER: ProgressLevel[] = ['needs_review', 'in_progress', 'not_started', 'mastered', 'insufficient']

const nodes = computed(() => {
  if (summary.value === null) {
    return []
  }
  // 需要复习的排前面：摘要的第一用途是"现在该看哪个"，而不是流水账。
  return [...summary.value.nodes].sort(
    (left, right) => ORDER.indexOf(left.level) - ORDER.indexOf(right.level)
  )
})

const counts = computed(() => {
  const result: Record<string, number> = {}
  for (const node of nodes.value) {
    result[node.level] = (result[node.level] ?? 0) + 1
  }
  return result
})

function toggle(nodeRef: string): void {
  expanded.value = { ...expanded.value, [nodeRef]: !expanded.value[nodeRef] }
}

function levelClass(level: ProgressLevel): string {
  return `progress__level--${level}`
}

function sourceLine(sources: string[]): string {
  if (sources.length === 0) {
    return '没有任何证据'
  }
  const labels: Record<string, string> = {
    assessment: '前测',
    step: '步骤',
    hint: '提示',
    failed: '未通过',
    submission: '提交物'
  }
  return sources
    .map((item) => {
      const [kind, ...rest] = item.split(':')
      return `${labels[kind] ?? kind} ${rest.join(':')}`
    })
    .join(' · ')
}

async function load(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  loading.value = true
  const result = await fetchProgress(props.turnId)
  loading.value = false
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '状态摘要读取失败'
    return
  }
  message.value = ''
  summary.value = result.data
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
  <section class="progress">
    <header class="progress__head">
      <h3 class="progress__title">你的进度</h3>
      <p class="progress__desc">
        每个知识点的状态由已有证据推算：前测、步骤完成情况、提示与未通过次数、提交物。
        需要复习的排在前面。
      </p>
    </header>

    <p v-if="loading" class="progress__hint">正在汇总…</p>
    <p v-else-if="message !== ''" class="progress__error">{{ message }}</p>

    <template v-else-if="nodes.length > 0">
      <div class="progress__counts">
        <span
          v-for="level in ORDER"
          :key="level"
          class="progress__count"
          :class="levelClass(level)"
        >
          {{ LEVEL_LABELS[level] }} {{ counts[level] ?? 0 }}
        </span>
      </div>

      <ul class="progress__list">
        <li v-for="node in nodes" :key="node.nodeRef" class="progress__item">
          <button class="progress__row" type="button" @click="toggle(node.nodeRef)">
            <span class="progress__node">
              {{ node.title ?? nodeRefLabel(node.nodeRef) }}
            </span>
            <span class="progress__level" :class="levelClass(node.level)">
              {{ LEVEL_LABELS[node.level] }}
            </span>
            <span class="progress__evidence">
              {{ node.evidenceCount }} 条证据
            </span>
          </button>
          <p v-if="expanded[node.nodeRef]" class="progress__detail">
            {{ sourceLine(node.sources) }}
            <span v-if="node.hintCount > 0"> · 提示 {{ node.hintCount }} 次</span>
            <span v-if="node.failedCount > 0"> · 未通过 {{ node.failedCount }} 次</span>
          </p>
        </li>
      </ul>
    </template>

    <p v-else class="progress__hint">还没有可以汇总的学习记录。</p>
  </section>
</template>

<style scoped>
.progress {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 12px;
  background: #fff;
}

.progress__title {
  margin: 0 0 6px;
  font-size: 16px;
  font-weight: 600;
}

.progress__desc {
  margin: 0 0 10px;
  color: var(--st-text-regular);
  font-size: 13px;
  line-height: 1.6;
}

.progress__hint,
.progress__error {
  margin: 0;
  font-size: 13px;
  color: var(--st-text-secondary);
}

.progress__error {
  color: var(--st-danger, var(--st-danger));
}

.progress__counts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}

.progress__count {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  background: var(--st-bg-page);
  color: var(--st-text-regular);
}

.progress__item {
  border-top: 1px solid var(--st-bg-page);
}

.progress__item:first-child {
  border-top: 0;
}

.progress__row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 10px 0;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.progress__node {
  flex: 1;
  font-size: 14px;
  color: var(--st-text-primary);
}

.progress__ref {
  margin-left: 6px;
  color: var(--st-text-secondary);
  font-size: 12px;
}

.progress__level {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 12px;
  white-space: nowrap;
}

.progress__level--mastered {
  background: var(--st-success-light);
  color: var(--st-ok, var(--st-success));
}

.progress__level--needs_review {
  background: var(--st-danger-light);
  color: var(--st-danger, var(--st-danger));
}

.progress__level--in_progress {
  background: var(--st-primary-light);
  color: var(--st-brand, var(--st-primary));
}

.progress__level--not_started {
  background: var(--st-bg-page);
  color: var(--st-text-regular);
}

.progress__level--insufficient {
  background: var(--st-warning-light);
  color: var(--st-warn, var(--st-warning));
}

.progress__evidence {
  color: var(--st-text-secondary);
  font-size: 12px;
  white-space: nowrap;
}

.progress__detail {
  margin: 0 0 10px;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--st-bg-page);
  color: var(--st-text-regular);
  font-size: 12px;
  line-height: 1.6;
}
</style>
