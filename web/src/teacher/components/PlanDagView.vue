<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { PlanDependencyView, PlanNodeView } from '@/api/planVersions'
import {
  buildPlanDag,
  selectVisibleCards,
  type PlanNodeCard
} from './planDag'

const props = defineProps<{
  nodes: ReadonlyArray<PlanNodeView>
  dependencies: ReadonlyArray<PlanDependencyView>
  available: boolean
  contentState: string
  executionOrder?: ReadonlyArray<string>
  /** 由时间轴联动传入：命中该知识点时高亮并滚到可见。 */
  activeRef?: string
  /** 命中的步骤序号（事件带 order_no 但没有 node_ref 时也能定位）。 */
  activeOrderNo?: number | null
  /** 节点 → 该节点的步骤序号列表（来自执行图步骤），用于在卡片上标"第 N 步"。 */
  ordersByRef?: ReadonlyMap<string, number[]>
}>()

const cardRefs = new Map<string, HTMLElement>()

function setCardRef(nodeRef: string, element: unknown): void {
  if (element instanceof HTMLElement) {
    cardRefs.set(nodeRef, element)
  }
}

watch(
  () => props.activeRef,
  (nodeRef) => {
    if (nodeRef === undefined || nodeRef === '') {
      return
    }
    cardRefs.get(nodeRef)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
)

const TITLE_MAX_CHARS = 200

/** 卡片上的步骤标签：单个步骤"第 2 步"，连续多个"第 1–3 步"。 */
function stepLabel(nodeRef: string): string {
  const orders = props.ordersByRef?.get(nodeRef)
  if (orders === undefined || orders.length === 0) {
    return ''
  }
  return orders.length === 1
    ? `第 ${orders[0]} 步`
    : `第 ${orders[0]}–${orders[orders.length - 1]} 步`
}

function isActiveCard(nodeRef: string): boolean {
  return props.activeRef === nodeRef
}

/** 事件带的是具体某一步时，把该节点卡片上的步骤标记也点亮。 */
function isActiveStep(nodeRef: string): boolean {
  const orderNo = props.activeOrderNo
  if (orderNo === null || orderNo === undefined) {
    return false
  }
  return (props.ordersByRef?.get(nodeRef) ?? []).includes(orderNo)
}

const expanded = ref(false)

const result = computed(() =>
  buildPlanDag(props.nodes, props.dependencies, props.executionOrder)
)

const selection = computed(() =>
  selectVisibleCards(result.value, expanded.value)
)

const groups = computed(() => {
  const grouped = new Map<number, PlanNodeCard[]>()
  for (const card of selection.value.visibleCards) {
    const cards = grouped.get(card.layerIndex) ?? []
    cards.push(card)
    grouped.set(card.layerIndex, cards)
  }
  return [...grouped.entries()]
    .sort((left, right) => left[0] - right[0])
    .map(([layerIndex, cards]) => ({ layerIndex, cards }))
})

function displayText(value: string | null): string {
  return value === null || value.trim() === '' ? '—' : value
}

function truncateTitle(value: string): string {
  return value.length > TITLE_MAX_CHARS
    ? value.slice(0, TITLE_MAX_CHARS)
    : value
}
</script>

<template>
  <div class="dag">
    <p v-if="!available" class="dag__state">
      该版本暂无计划内容{{ contentState === 'metadata_only' ? '（仅元数据）' : '' }}
    </p>
    <p v-else-if="result.cards.length === 0" class="dag__state">该版本暂无计划内容</p>
    <template v-else>
      <p class="dag__count">共 {{ result.cards.length }} 个节点</p>

      <div class="dag__alerts">
        <p v-if="result.cycle" class="dag__alert dag__alert--error">
          依赖存在循环，已按节点标识展示
        </p>
        <p v-if="result.danglingCount > 0" class="dag__alert">
          {{ result.danglingCount }} 条依赖引用缺失，已忽略
        </p>
        <p v-if="result.duplicateCount > 0" class="dag__alert">
          {{ result.duplicateCount }} 个重复节点标识已忽略
        </p>
        <p v-if="result.invalidCount > 0" class="dag__alert">
          {{ result.invalidCount }} 个节点字段异常已跳过
        </p>
      </div>

      <section
        v-for="group in groups"
        :key="group.layerIndex"
        class="dag__layer"
      >
        <h4 class="dag__layer-title">第 {{ group.layerIndex }} 层</h4>
        <ul class="dag__cards">
          <li
            v-for="card in group.cards"
            :key="card.nodeId"
            :ref="(element) => setCardRef(card.nodeRef, element)"
            class="dag__card"
            :class="{ 'dag__card--active': isActiveCard(card.nodeRef) }"
          >
            <span class="dag__badge">#{{ card.topoIndex }}</span>
            <span
              v-if="stepLabel(card.nodeRef) !== ''"
              class="dag__step"
              :class="{ 'dag__step--active': isActiveStep(card.nodeRef) }"
            >
              {{ stepLabel(card.nodeRef) }}
            </span>
            <div class="dag__card-body">
              <span class="dag__ref" :title="displayText(card.nodeRef)">
                {{ displayText(card.nodeRef) }}
              </span>
              <span
                class="dag__title"
                :title="card.title === null ? '' : card.title"
              >
                {{ card.title === null ? '—' : truncateTitle(card.title) }}
              </span>
              <span class="dag__degrees">
                入度 {{ card.inDegree }} · 出度 {{ card.outDegree }}
              </span>
            </div>
          </li>
        </ul>
      </section>

      <div v-if="selection.collapsible" class="dag__toggle">
        <van-button v-if="selection.showExpand" size="small" @click="expanded = true">
          展开全部
        </van-button>
        <van-button v-else size="small" @click="expanded = false">收起</van-button>
      </div>

      <div v-if="result.edges.length > 0" class="dag__deps">
        <h4 class="dag__layer-title">依赖关系</h4>
        <ul class="dag__edges">
          <li
            v-for="(edge, index) in result.edges"
            :key="`${edge.fromNode}-${edge.toNode}-${index}`"
            class="dag__edge"
            :class="{ 'dag__edge--cycle': edge.cycle }"
          >
            {{ edge.fromLabel }} → {{ edge.toLabel }}
          </li>
        </ul>
      </div>
      <p v-else class="dag__state">暂无依赖关系</p>
    </template>
  </div>
</template>

<style scoped>
.dag {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 12px;
}
.dag__state {
  margin: 0;
  font-size: 13px;
  color: #969799;
}
.dag__count {
  margin: 0;
  font-size: 13px;
  color: #646566;
}
.dag__alerts {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.dag__alert {
  margin: 0;
  font-size: 12px;
  color: #ed6a0c;
}
.dag__alert--error {
  color: var(--st-danger);
  font-weight: 600;
}
.dag__layer {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.dag__layer-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #323233;
}
.dag__cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.dag__card {
  display: flex;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid #ebedf0;
  border-radius: 6px;
  background: #fafbfc;
  transition:
    border-color var(--st-duration-fast) var(--st-ease-standard),
    background var(--st-duration-fast) var(--st-ease-standard),
    box-shadow var(--st-duration-fast) var(--st-ease-standard),
    transform var(--st-duration-fast) var(--st-ease-standard);
}

.dag__card:hover {
  border-color: #c6d4f0;
  transform: translateY(-1px);
}

.dag__card--active {
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
  animation: dag-active-pulse 600ms var(--st-ease-standard);
}

/* 时间轴点中节点时只"亮一次"，不循环呼吸 */
@keyframes dag-active-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(37, 99, 235, 0.35);
  }
  100% {
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
  }
}
.dag__badge {
  flex: none;
  height: 20px;
  padding: 0 6px;
  font-size: 12px;
  line-height: 20px;
  color: #fff;
  border-radius: 10px;
  background: var(--st-primary);
}
.dag__step {
  flex: none;
  height: 18px;
  padding: 0 6px;
  font-size: 11px;
  line-height: 18px;
  color: #2563eb;
  border: 1px solid #bfdbfe;
  border-radius: 9px;
  background: #eff6ff;
}
.dag__step--active {
  color: #fff;
  border-color: #2563eb;
  background: #2563eb;
}
.dag__card-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.dag__ref {
  font-size: 13px;
  font-weight: 600;
  color: #323233;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dag__title {
  font-size: 12px;
  color: #646566;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dag__degrees {
  font-size: 12px;
  color: #969799;
}
.dag__toggle {
  display: flex;
}
.dag__deps {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.dag__edges {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.dag__edge {
  font-size: 13px;
  color: #646566;
}
.dag__edge--cycle {
  color: var(--st-danger);
  font-weight: 600;
}
</style>