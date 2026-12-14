<script setup lang="ts">
import { computed } from 'vue'
import type {
  PlanDiff,
  PlanDiffChange,
  PlanDiffModifiedNode
} from '@/api/planVersions'

const props = defineProps<{
  diff: PlanDiff | null
  loading: boolean
  errorText: string
  fromVersion: number | null
  toVersion: number | null
}>()

const FIELD_ORDER = ['node_ref', 'title'] as const
const FIELD_LABELS: Record<string, string> = {
  node_ref: '节点引用',
  title: '标题'
}

function displayText(value: string | null): string {
  return value === null || value.trim() === '' ? '—' : value
}

function fieldRows(
  node: PlanDiffModifiedNode
): { key: string; label: string; change: PlanDiffChange }[] {
  const rows: { key: string; label: string; change: PlanDiffChange }[] = []
  for (const key of FIELD_ORDER) {
    const change = node.changes[key]
    if (change === undefined) {
      continue
    }
    rows.push({ key, label: FIELD_LABELS[key], change })
  }
  return rows
}

function changeText(change: PlanDiffChange): string {
  return `${displayText(change.from)} → ${displayText(change.to)}`
}

const summaryItems = computed(() => {
  const diff = props.diff
  if (diff === null) {
    return []
  }
  return [
    { key: 'node_added', label: '节点新增', value: diff.summary.nodeAdded },
    { key: 'node_removed', label: '节点移除', value: diff.summary.nodeRemoved },
    { key: 'node_modified', label: '节点修改', value: diff.summary.nodeModified },
    { key: 'dependency_added', label: '依赖新增', value: diff.summary.dependencyAdded },
    {
      key: 'dependency_removed',
      label: '依赖移除',
      value: diff.summary.dependencyRemoved
    }
  ]
})

const totalChanges = computed(() =>
  summaryItems.value.reduce((total, item) => total + item.value, 0)
)

const identical = computed(
  () => props.diff !== null && props.diff.available && totalChanges.value === 0
)

const missingSide = computed(() => {
  const diff = props.diff
  if (diff === null) {
    return ''
  }
  const sides: string[] = []
  if (diff.fromContentState !== 'complete') {
    sides.push(`v${diff.fromVersion}`)
  }
  if (diff.toContentState !== 'complete') {
    sides.push(`v${diff.toVersion}`)
  }
  return sides.join('、')
})
</script>

<template>
  <div class="diff">
    <p v-if="loading" class="diff__state">正在比对…</p>
    <p v-else-if="errorText" class="diff__state diff__state--error">{{ errorText }}</p>
    <p v-else-if="diff === null" class="diff__state">请选择版本后比对</p>
    <p v-else-if="!diff.available" class="diff__state">
      该版本未保存内容快照，无法比对{{ missingSide ? `（${missingSide}）` : '' }}
    </p>
    <p v-else-if="identical" class="diff__state">两版本内容一致</p>
    <template v-else>
      <ul class="diff__summary">
        <li v-for="item in summaryItems" :key="item.key" class="diff__summary-item">
          <span class="diff__summary-label">{{ item.label }}</span>
          <span class="diff__summary-value">{{ item.value }}</span>
        </li>
      </ul>

      <section v-if="diff.nodes.added.length > 0" class="diff__section">
        <h4 class="diff__title">新增节点</h4>
        <ul class="diff__list">
          <li
            v-for="item in diff.nodes.added"
            :key="item.nodeId"
            class="diff__row diff__row--added"
          >
            <span class="diff__ref" :title="displayText(item.nodeRef)">
              {{ displayText(item.nodeRef) }}
            </span>
            <span class="diff__text" :title="displayText(item.title)">
              {{ displayText(item.title) }}
            </span>
          </li>
        </ul>
      </section>

      <section v-if="diff.nodes.removed.length > 0" class="diff__section">
        <h4 class="diff__title">移除节点</h4>
        <ul class="diff__list">
          <li
            v-for="item in diff.nodes.removed"
            :key="item.nodeId"
            class="diff__row diff__row--removed"
          >
            <span class="diff__ref" :title="displayText(item.nodeRef)">
              {{ displayText(item.nodeRef) }}
            </span>
            <span class="diff__text" :title="displayText(item.title)">
              {{ displayText(item.title) }}
            </span>
          </li>
        </ul>
      </section>

      <section v-if="diff.nodes.modified.length > 0" class="diff__section">
        <h4 class="diff__title">修改节点</h4>
        <ul class="diff__list">
          <li
            v-for="item in diff.nodes.modified"
            :key="item.nodeId"
            class="diff__row diff__row--modified"
          >
            <span class="diff__ref">{{ item.nodeId }}</span>
            <ul class="diff__changes">
              <li v-for="row in fieldRows(item)" :key="row.key" class="diff__change">
                <span class="diff__change-label">{{ row.label }}：</span>
                <span :title="changeText(row.change)">{{ changeText(row.change) }}</span>
              </li>
            </ul>
          </li>
        </ul>
      </section>

      <section v-if="diff.dependencies.added.length > 0" class="diff__section">
        <h4 class="diff__title">依赖新增</h4>
        <ul class="diff__list">
          <li
            v-for="item in diff.dependencies.added"
            :key="`${item.fromNode}-${item.toNode}`"
            class="diff__row diff__row--added"
          >
            <span>{{ displayText(item.fromNode) }} → {{ displayText(item.toNode) }}</span>
          </li>
        </ul>
      </section>

      <section v-if="diff.dependencies.removed.length > 0" class="diff__section">
        <h4 class="diff__title">依赖移除</h4>
        <ul class="diff__list">
          <li
            v-for="item in diff.dependencies.removed"
            :key="`${item.fromNode}-${item.toNode}`"
            class="diff__row diff__row--removed"
          >
            <span>{{ displayText(item.fromNode) }} → {{ displayText(item.toNode) }}</span>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.diff {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
}
.diff__state {
  margin: 0;
  font-size: 13px;
  color: #969799;
}
.diff__state--error {
  color: var(--st-danger);
}
.diff__summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.diff__summary-item {
  display: flex;
  gap: 6px;
  font-size: 13px;
  color: #646566;
}
.diff__summary-value {
  font-weight: 600;
  color: #323233;
}
.diff__section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.diff__title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #323233;
}
.diff__list,
.diff__changes {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.diff__row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 6px 10px;
  font-size: 13px;
  border-radius: 6px;
}
.diff__row--added {
  color: var(--st-success);
  background: #f0fff6;
}
.diff__row--removed {
  color: var(--st-danger);
  background: #fff2f4;
  text-decoration: line-through;
}
.diff__row--modified {
  color: #ed6a0c;
  background: #fffaf0;
}
.diff__ref {
  font-weight: 600;
}
.diff__text {
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.diff__change {
  font-size: 12px;
}
.diff__change-label {
  color: #646566;
}
</style>