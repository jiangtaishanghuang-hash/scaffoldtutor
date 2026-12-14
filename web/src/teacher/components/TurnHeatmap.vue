<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  fetchTurnHeatmap,
  fetchTurnHeatmapDrilldown,
  type HeatmapStage,
  type TurnHeatmapEvent,
  type TurnHeatmapSnapshot
} from '@/api/turnHeatmap'

const props = defineProps<{ turnId: string }>()

const STAGE_LABELS: Record<HeatmapStage, string> = {
  hint: '提示',
  practice: '练习',
  gate: '门禁'
}

const TYPE_LABELS: Record<string, string> = {
  HINT_SHOWN: '接收提示',
  STEP_FAILED: '步骤未通过',
  GATE_REJECTED: '驳回门禁'
}

const snapshot = ref<TurnHeatmapSnapshot | null>(null)
const loading = ref(false)
const failed = ref(false)
const drill = ref<{
  nodeRef: string
  items: TurnHeatmapEvent[]
  total: number
  truncated: boolean
} | null>(null)
const drillLoading = ref(false)

const groups = computed(() => snapshot.value?.groups ?? [])
const top = computed(() => snapshot.value?.top ?? [])
const isEmpty = computed(() => !loading.value && !failed.value && groups.value.length === 0)

function detailText(item: TurnHeatmapEvent): string {
  if (item.hintLevel !== null) {
    return `L${item.hintLevel}`
  }
  if (item.failedReason) {
    return item.failedReason
  }
  if (item.attempt !== null) {
    return `第 ${item.attempt} 次`
  }
  return ''
}

async function load(turnId: string): Promise<void> {
  drill.value = null
  snapshot.value = null
  failed.value = false
  if (!turnId) {
    return
  }
  loading.value = true
  const result = await fetchTurnHeatmap(turnId)
  loading.value = false
  if (!result.ok || !result.data) {
    failed.value = true
    return
  }
  snapshot.value = result.data
}

async function onNodeClick(nodeRef: string, stage: HeatmapStage): Promise<void> {
  if (drill.value?.nodeRef === nodeRef) {
    drill.value = null
    return
  }
  drillLoading.value = true
  const result = await fetchTurnHeatmapDrilldown(props.turnId, nodeRef, { stage })
  drillLoading.value = false
  if (!result.ok || !result.data) {
    drill.value = null
    return
  }
  const data = result.data
  drill.value = {
    nodeRef,
    items: data.items,
    total: data.total,
    truncated: data.truncated
  }
}

watch(
  () => props.turnId,
  (turnId) => {
    void load(turnId)
  },
  { immediate: true }
)
</script>

<template>
  <section class="plan-heat">
    <p v-if="loading" class="plan-heat__note">加载中…</p>
    <p v-else-if="failed" class="plan-heat__note">卡点数据加载失败</p>
    <p v-else-if="isEmpty" class="plan-heat__note">
      本回合暂无卡点事件（提示 / 步骤未通过 / 门禁驳回）
    </p>
    <template v-else>
      <ul class="plan-heat__list">
        <li v-for="item in groups" :key="`${item.nodeRef}-${item.stage}`" class="plan-heat__item">
          <button class="plan-heat__row" type="button" @click="onNodeClick(item.nodeRef, item.stage)">
            <span class="plan-heat__node">{{ item.nodeRef }}</span>
            <span class="plan-heat__stage">{{ STAGE_LABELS[item.stage] }}</span>
            <span class="plan-heat__count">
              提示 {{ item.hintCount }} · 未通过 {{ item.failedCount }} · 驳回 {{ item.rejectedCount }}
            </span>
            <span class="plan-heat__total">{{ item.total }}</span>
          </button>
        </li>
      </ul>
      <p v-if="top.length" class="plan-heat__top">
        卡点 Top：<span v-for="(node, index) in top" :key="node.nodeRef">
          {{ node.nodeRef }}（{{ node.density }}）<template v-if="index < top.length - 1">、</template>
        </span>
      </p>
      <p v-if="snapshot && snapshot.skipped > 0" class="plan-heat__note">
        另有 {{ snapshot.skipped }} 条事件缺少节点引用，已跳过
      </p>
      <div v-if="drill" class="plan-heat__drill">
        <p v-if="drillLoading" class="plan-heat__note">加载中…</p>
        <template v-else>
          <p class="plan-heat__drill-head">
            {{ drill.nodeRef }} 明细（{{ drill.total }} 条<template v-if="drill.truncated">，已截断</template>）
          </p>
          <ul class="plan-heat__drill-list">
            <li v-for="item in drill.items" :key="item.eventId" class="plan-heat__drill-item">
              <span class="plan-heat__drill-seq">#{{ item.seq }}</span>
              <span class="plan-heat__drill-type">{{ TYPE_LABELS[item.type] ?? item.type }}</span>
              <span class="plan-heat__drill-detail">{{ detailText(item) }}</span>
              <span class="plan-heat__drill-time">{{ item.createdAt }}</span>
            </li>
          </ul>
        </template>
      </div>
    </template>
  </section>
</template>

<style scoped>
.plan-heat {
  margin: 12px 0 20px;
  padding: 12px;
  border-radius: 12px;
  background: #fff;
}

.plan-heat__note {
  margin: 0;
  color: #969799;
  font-size: 13px;
}

.plan-heat__list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.plan-heat__item + .plan-heat__item {
  margin-top: 8px;
}

.plan-heat__row {
  display: flex;
  align-items: center;
  width: 100%;
  gap: 8px;
  padding: 8px;
  border: 1px solid #ebedf0;
  border-radius: 8px;
  background: #fafbfc;
  text-align: left;
  cursor: pointer;
}

.plan-heat__node {
  font-weight: 600;
  color: #323233;
}

.plan-heat__stage {
  flex: none;
  padding: 0 6px;
  border-radius: 999px;
  background: #eef3ff;
  color: var(--st-primary);
  font-size: 12px;
}

.plan-heat__count {
  flex: 1;
  color: #646566;
  font-size: 12px;
}

.plan-heat__total {
  font-weight: 600;
  color: var(--st-danger);
}

.plan-heat__top {
  margin: 10px 0 0;
  color: #646566;
  font-size: 12px;
}

.plan-heat__drill {
  margin-top: 10px;
  padding: 8px;
  border-radius: 8px;
  background: #f7f8fa;
}

.plan-heat__drill-head {
  margin: 0 0 6px;
  font-size: 13px;
  color: #323233;
}

.plan-heat__drill-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.plan-heat__drill-item {
  display: flex;
  gap: 8px;
  padding: 4px 0;
  font-size: 12px;
  color: #646566;
}

.plan-heat__drill-seq {
  flex: none;
  width: 40px;
  color: #969799;
}

.plan-heat__drill-type {
  flex: none;
  width: 80px;
  color: #323233;
}

.plan-heat__drill-detail {
  flex: 1;
}

.plan-heat__drill-time {
  flex: none;
  color: #969799;
}
</style>
