<script setup lang="ts">
import { nodeRefLabel } from '@/utils/labels'
import { computed, onMounted, ref, watch } from 'vue'
import {
  LEVEL_LABELS,
  fetchKnowledgeMap,
  type KnowledgeMap,
  type MapLevel,
  type MapNode
} from '@/api/knowledgeMap'

/**
 * 知识地图：按先修关系分层摆放节点，颜色只表达状态。
 * 布局是纯计算（层号来自后端的最长先修链），不做随机排布——
 * 同一份证据两次打开必须是同一张图，否则"看图说话"就不成立。
 */
const props = defineProps<{ turnId: string }>()

const NODE_WIDTH = 150
const NODE_HEIGHT = 56
const COLUMN_GAP = 190
const ROW_GAP = 86

const map = ref<KnowledgeMap | null>(null)
const loading = ref(false)
const message = ref('')
const selectedRef = ref<string>('')

const LEVEL_COLORS: Record<MapLevel, string> = {
  mastered: '#67C23A',
  needs_review: '#E6A23C',
  in_progress: '#2878E5',
  not_started: '#C0C4CC',
  insufficient: '#EBEEF5'
}

interface PlacedNode extends MapNode {
  x: number
  y: number
}

const layout = computed(() => {
  const current = map.value
  if (current === null) {
    return { nodes: [] as PlacedNode[], width: 0, height: 0 }
  }
  const byDepth = new Map<number, MapNode[]>()
  for (const node of current.nodes) {
    const bucket = byDepth.get(node.depth) ?? []
    bucket.push(node)
    byDepth.set(node.depth, bucket)
  }
  const depths = [...byDepth.keys()].sort((a, b) => a - b)
  const rows = Math.max(...depths.map((depth) => byDepth.get(depth)?.length ?? 0), 1)
  const placed: PlacedNode[] = []
  for (const depth of depths) {
    const bucket = byDepth.get(depth) ?? []
    bucket.forEach((node, index) => {
      placed.push({
        ...node,
        x: 24 + depth * COLUMN_GAP,
        y: 24 + index * ROW_GAP + Math.max(0, (rows - bucket.length) * ROW_GAP) / 2
      })
    })
  }
  const width = 48 + (depths.length > 0 ? (depths[depths.length - 1] + 1) * COLUMN_GAP : 0)
  const height = 48 + rows * ROW_GAP
  return { nodes: placed, width, height }
})

const positions = computed(() => {
  const index = new Map<string, PlacedNode>()
  for (const node of layout.value.nodes) {
    index.set(node.nodeRef, node)
  }
  return index
})

const selected = computed<PlacedNode | null>(() => {
  const node = positions.value.get(selectedRef.value)
  return node ?? null
})

const edges = computed(() => {
  const current = map.value
  if (current === null) {
    return []
  }
  const paths: { key: string; d: string }[] = []
  for (const edge of current.edges) {
    const from = positions.value.get(edge.from)
    const to = positions.value.get(edge.to)
    if (from === undefined || to === undefined) {
      continue
    }
    const x1 = from.x + NODE_WIDTH
    const y1 = from.y + NODE_HEIGHT / 2
    const x2 = to.x
    const y2 = to.y + NODE_HEIGHT / 2
    const mid = (x1 + x2) / 2
    paths.push({
      key: `${edge.from}->${edge.to}`,
      d: `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`
    })
  }
  return paths
})

async function load(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  loading.value = true
  const result = await fetchKnowledgeMap(props.turnId)
  loading.value = false
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '知识地图读取失败'
    return
  }
  message.value = ''
  map.value = result.data
  if (selectedRef.value === '' && result.data.nodes.length > 0) {
    selectedRef.value = result.data.nodes[0].nodeRef
  }
}

const emit = defineEmits<{ (event: 'select', nodeRef: string): void }>()

function selectNode(ref: string): void {
  selectedRef.value = ref
  emit('select', ref)
}

function prerequisiteText(node: PlacedNode): string {
  if (node.prerequisites.length === 0) {
    return '无先修要求'
  }
  return `先修：${node.prerequisites.join('、')}`
}

/** 最近一条证据的时间；没有记录就明说"还没有证据"，不显示"—"含糊过去。 */
function lastEventText(node: PlacedNode): string {
  if (node.lastEventAt === null) {
    return '还没有该节点的证据事件'
  }
  const parsed = new Date(node.lastEventAt)
  if (Number.isNaN(parsed.getTime())) {
    return node.lastEventAt
  }
  const pad = (value: number): string => String(value).padStart(2, '0')
  const month = pad(parsed.getMonth() + 1)
  const day = pad(parsed.getDate())
  const hour = pad(parsed.getHours())
  const minute = pad(parsed.getMinutes())
  return `${month}-${day} ${hour}:${minute}`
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
  <section class="knowledge-map">
    <header class="knowledge-map__head">
      <h3 class="knowledge-map__title">知识地图</h3>
      <p class="knowledge-map__desc">
        横向是先修顺序：左边先学。颜色只表示当前证据下的状态，点开可看它凭什么被判成这个状态。
      </p>
    </header>

    <p v-if="loading" class="knowledge-map__hint">正在读取…</p>
    <p v-else-if="message !== ''" class="knowledge-map__error">{{ message }}</p>

    <template v-else-if="map !== null">
      <div class="knowledge-map__canvas">
        <svg
          class="knowledge-map__svg"
          :viewBox="`0 0 ${layout.width} ${layout.height}`"
          :width="layout.width"
          :height="layout.height"
          role="img"
          aria-label="知识地图"
        >
          <path
            v-for="edge in edges"
            :key="edge.key"
            class="knowledge-map__edge"
            :d="edge.d"
            fill="none"
          />
          <g
            v-for="(node, index) in layout.nodes"
            :key="node.nodeRef"
            class="knowledge-map__node"
            :class="{ 'knowledge-map__node--active': node.nodeRef === selectedRef }"
            :style="{ animationDelay: `${Math.min(index, 10) * 30}ms` }"
            role="button"
            tabindex="0"
            @click="selectNode(node.nodeRef)"
            @keydown.enter="selectNode(node.nodeRef)"
          >
            <rect
              :x="node.x"
              :y="node.y"
              :width="NODE_WIDTH"
              :height="NODE_HEIGHT"
              rx="10"
              :stroke="LEVEL_COLORS[node.level]"
              :fill="node.level === 'insufficient' ? '#fafafa' : '#fff'"
              stroke-width="2"
            />
            <text :x="node.x + 12" :y="node.y + 24" class="knowledge-map__label">
              {{ node.title.length > 12 ? node.title.slice(0, 12) + '…' : node.title }}
            </text>
            <text
              :x="node.x + 12"
              :y="node.y + 44"
              class="knowledge-map__level"
              :fill="LEVEL_COLORS[node.level]"
            >
              {{ LEVEL_LABELS[node.level] }}
            </text>
          </g>
        </svg>
      </div>

      <div v-if="selected !== null" :key="selected.nodeRef" class="knowledge-map__detail">
        <p class="knowledge-map__detail-title">
          {{ selected.title || nodeRefLabel(selected.nodeRef) }}
        </p>
        <p class="knowledge-map__detail-line">
          状态：{{ LEVEL_LABELS[selected.level] }} · {{ prerequisiteText(selected) }}
        </p>
        <p class="knowledge-map__detail-line">
          依据：{{ map.courseTitle }} 的第 {{ selected.depth + 1 }} 层；状态来自状态摘要，
          不是地图单独判定。
        </p>
        <p class="knowledge-map__detail-line">
          最近证据：{{ lastEventText(selected) }}
        </p>
      </div>
    </template>
  </section>
</template>

<style scoped>
.knowledge-map {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 12px;
  background: #fff;
}

.knowledge-map__title {
  margin: 0 0 6px;
  font-size: 16px;
  font-weight: 600;
}

.knowledge-map__desc {
  margin: 0 0 10px;
  color: var(--st-text-regular);
  font-size: 13px;
  line-height: 1.6;
}

.knowledge-map__hint {
  margin: 0;
  color: var(--st-text-secondary);
  font-size: 13px;
}

.knowledge-map__error {
  margin: 0;
  color: var(--st-danger, var(--st-danger));
  font-size: 13px;
}

.knowledge-map__canvas {
  overflow-x: auto;
  padding-bottom: 4px;
}

.knowledge-map__svg {
  display: block;
}

.knowledge-map__edge {
  stroke: var(--st-border-light);
  stroke-width: 1.5;
}

.knowledge-map__node {
  cursor: pointer;
  animation: map-node-in var(--st-duration-slow) var(--st-ease-decelerate) both;
}

/* 节点入场：整体淡入 + 4px 上移，一次性；不漂浮、不呼吸。 */
@keyframes map-node-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.knowledge-map__node rect {
  transition:
    stroke var(--st-duration-base) var(--st-ease-standard),
    stroke-width var(--st-duration-base) var(--st-ease-standard);
}

.knowledge-map__node--active rect {
  stroke-width: 3;
}

.knowledge-map__label {
  fill: var(--st-text-primary);
  font-size: 13px;
}

.knowledge-map__level {
  font-size: 11px;
}

.knowledge-map__detail {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--st-bg-page);
  animation: st-fade-in var(--st-duration-base) var(--st-ease-standard) both;
}

.knowledge-map__detail-title {
  margin: 0 0 6px;
  font-size: 14px;
  font-weight: 600;
}

.knowledge-map__ref {
  margin-left: 6px;
  color: var(--st-text-secondary);
  font-size: 12px;
  font-weight: 400;
}

.knowledge-map__detail-line {
  margin: 2px 0;
  color: var(--st-text-regular);
  font-size: 13px;
  line-height: 1.6;
}
</style>
