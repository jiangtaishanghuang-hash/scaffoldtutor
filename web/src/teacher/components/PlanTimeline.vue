<script setup lang="ts">
import { ref, watch } from 'vue'
import {
  describeReplayError,
  fetchTurnReplay,
  isUnreachable
} from '@/api/turnReplay'
import {
  emptyTimelineModel,
  nextPageStart,
  type TimelineEntry,
  type TimelineModel
} from './timeline'

const props = defineProps<{
  turnId: string
  pageSize?: number
}>()

const emit = defineEmits<{
  (event: 'select-entry', payload: { nodeRef: string | null; orderNo: number | null }): void
}>()

const selectedSeq = ref<number | null>(null)

function onEntryClick(entry: TimelineEntry): void {
  selectedSeq.value = entry.seq
  emit('select-entry', { nodeRef: entry.nodeRef, orderNo: entry.orderNo })
}

const DEFAULT_PAGE_SIZE = 20

const header = ref<TimelineModel>(emptyTimelineModel())
const entries = ref<TimelineEntry[]>([])
const loading = ref(false)
const errorText = ref('')
/** 目标序号失效只回落到 max_seq 一次，避免无限重试。 */
const fallbackUsed = ref(false)

function pageLimit(): number {
  return props.pageSize !== undefined && props.pageSize > 0
    ? props.pageSize
    : DEFAULT_PAGE_SIZE
}

async function loadPage(afterSeq: number): Promise<void> {
  loading.value = true
  errorText.value = ''
  const result = await fetchTurnReplay(props.turnId, {
    afterSeq,
    limit: pageLimit()
  })
  loading.value = false

  if (!result.ok) {
    errorText.value = describeReplayError(result.error)
    if (isUnreachable(result.error) && !fallbackUsed.value) {
      fallbackUsed.value = true
      await loadPage(0)
    }
    return
  }

  const view = result.data
  if (view === undefined) {
    errorText.value = describeReplayError('UNKNOWN')
    return
  }
  // 翻页只追加条目，结论字段始终来自最新一次响应，保证"翻页不改结论"。
  entries.value =
    afterSeq === 0
      ? view.timeline.entries
      : [...entries.value, ...view.timeline.entries]
  header.value = { ...view.timeline, entries: entries.value }
}

function loadMore(): void {
  if (loading.value || !header.value.hasMore) {
    return
  }
  void loadPage(nextPageStart(header.value))
}

/** 导出当前时间轴为 Markdown（教研复盘用；纯前端生成，不额外请求）。 */
function exportReport(): void {
  const model = header.value
  const rows = model.entries.map((item) => {
    const after = item.isDivergence
      ? '中断'
      : item.isTransition
        ? (item.toStateText ?? '不可知')
        : '不变'
    return `| ${item.seq} | ${item.typeText} | ${item.fromStateText ?? '—'} | ${after} |`
  })
  const lines = [
    `# 回合推演报告（${props.turnId}）`,
    '',
    `- 目标序号：${model.targetSeq} / 共 ${model.maxSeq} 条`,
    `- 结论：${model.consistent ? '一致' : '存在分歧'}`,
    `- 状态：${model.stateText ?? '不可知'}`,
    model.matchesCurrent === null
      ? '- 与当前记录：未比对（非末态）'
      : `- 与当前记录：${model.matchesCurrent ? '吻合' : '不吻合'}`,
    model.reasonText === ''
      ? ''
      : `- 首个分歧 #${model.firstDivergence}：${model.reasonText}`,
    '',
    '| # | 事件 | 前状态 | 后状态 |',
    '| --- | --- | --- | --- |',
    ...rows
  ].filter((line) => line !== '')
  const blob = new Blob(['\ufeff', lines.join('\n')], {
    type: 'text/markdown;charset=utf-8'
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `replay-${props.turnId}.md`
  link.click()
  URL.revokeObjectURL(url)
}

watch(
  () => props.turnId,
  () => {
    fallbackUsed.value = false
    header.value = emptyTimelineModel()
    entries.value = []
    void loadPage(0)
  },
  { immediate: true }
)
</script>

<template>
  <div class="plan-timeline">
    <p v-if="loading && header.eventCount === 0" class="plan-timeline__state">
      正在推演…
    </p>
    <p v-else-if="errorText !== ''" class="plan-timeline__error">
      {{ errorText }}
    </p>

    <template v-if="header.eventCount > 0">
      <p class="plan-timeline__summary">
        目标 #{{ header.targetSeq }} / 共 {{ header.maxSeq }} 条 ·
        状态 {{ header.stateText ?? '不可知' }} ·
        <span
          :class="[
            'plan-timeline__badge',
            header.consistent ? 'is-ok' : 'is-bad'
          ]"
        >
          {{ header.consistent ? '一致' : '存在分歧' }}
        </span>
        <template v-if="header.matchesCurrent !== null">
          · 与当前记录{{ header.matchesCurrent ? '吻合' : '不吻合' }}
        </template>
      </p>

      <p v-if="header.reasonText !== ''" class="plan-timeline__reason">
        首个分歧 #{{ header.firstDivergence }}：{{ header.reasonText }}
      </p>

      <button type="button" class="plan-timeline__export" @click="exportReport">
        导出为教研报告（Markdown）
      </button>

      <ol class="plan-timeline__list">
        <li
          v-for="item in header.entries"
          :key="item.seq"
          :class="[
            'plan-timeline__item',
            {
              'is-divergence': item.isDivergence,
              'is-selected': item.seq === selectedSeq,
              'is-linked': item.nodeRef !== null
            }
          ]"
          :title="item.nodeRef === null ? '' : `点击在计划结构中定位 ${item.nodeRef}`"
          @click="onEntryClick(item)"
        >
          <span class="plan-timeline__seq">#{{ item.seq }}</span>
          <span class="plan-timeline__type">{{ item.typeText }}</span>
          <span v-if="item.isDivergence" class="plan-timeline__break">断点</span>
          <span class="plan-timeline__flow">
            <template v-if="item.isDivergence">
              {{ item.fromStateText ?? '—' }} → 中断
            </template>
            <template v-else-if="item.isTransition && item.isKnown">
              {{ item.fromStateText }} → {{ item.toStateText }}
            </template>
            <template v-else-if="!item.isTransition">状态不变</template>
            <template v-else>状态不可知</template>
          </span>
        </li>
      </ol>

      <button
        v-if="header.hasMore"
        class="plan-timeline__more"
        type="button"
        :disabled="loading"
        @click="loadMore"
      >
        {{ loading ? '加载中…' : '加载后续事件' }}
      </button>
    </template>

    <p
      v-else-if="!loading && errorText === '' && header.eventCount === 0"
      class="plan-timeline__state"
    >
      该回合还没有事件，暂时无法推演。
    </p>
  </div>
</template>

<style scoped>
.plan-timeline {
  margin-top: 12px;
  padding: 12px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fafafa;
}

.plan-timeline__state {
  margin: 0;
  color: #6b7280;
  font-size: 13px;
}

.plan-timeline__error {
  margin: 0 0 8px;
  color: #b91c1c;
  font-size: 13px;
}

.plan-timeline__summary {
  margin: 0 0 6px;
  color: #374151;
  font-size: 13px;
}

.plan-timeline__badge {
  display: inline-block;
  padding: 0 6px;
  border-radius: 999px;
  font-size: 12px;
}

.plan-timeline__badge.is-ok {
  color: #047857;
  background: #ecfdf5;
}

.plan-timeline__badge.is-bad {
  color: #b91c1c;
  background: #fef2f2;
}

.plan-timeline__reason {
  margin: 0 0 8px;
  padding: 6px 10px;
  color: var(--st-warn);
  font-size: 13px;
  background: var(--st-warn-soft);
  border-left: 3px solid var(--st-warn);
  border-radius: 4px;
}

.plan-timeline__export {
  margin: 0 0 10px;
  padding: 6px 12px;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  background: #f9fafb;
  color: #374151;
  font-size: 13px;
  cursor: pointer;
}

.plan-timeline__export:hover {
  border-color: #9ca3af;
  background: #f3f4f6;
}

.plan-timeline__list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.plan-timeline__item {
  display: flex;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px dashed #e5e7eb;
  font-size: 13px;
  color: #374151;
}

.plan-timeline__item.is-linked {
  cursor: pointer;
}

.plan-timeline__item.is-linked:hover {
  background: #f8fafc;
}

.plan-timeline__item.is-selected {
  background: #eff6ff;
  box-shadow: inset 3px 0 0 #2563eb;
}

.plan-timeline__item.is-divergence {
  padding-left: 8px;
  background: var(--st-danger-soft);
  border-left: 3px solid var(--st-danger);
  border-radius: 4px;
}

.plan-timeline__break {
  flex: none;
  align-self: center;
  padding: 0 6px;
  font-size: 12px;
  color: var(--st-danger);
  background: #fff;
  border: 1px solid var(--st-danger);
  border-radius: 999px;
}

.plan-timeline__seq {
  min-width: 44px;
  color: #6b7280;
}

.plan-timeline__type {
  min-width: 84px;
}

.plan-timeline__flow {
  flex: 1;
}

.plan-timeline__more {
  margin-top: 10px;
  padding: 6px 12px;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  background: #fff;
  color: #374151;
  font-size: 13px;
  cursor: pointer;
}

.plan-timeline__more:disabled {
  cursor: not-allowed;
  color: #9ca3af;
}
</style>
