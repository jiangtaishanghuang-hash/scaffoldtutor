<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { fetchTrend, rhythmText, type TrendSummary } from '@/api/trend'

/**
 * 最近 N 天的学习节奏：三组柱子（完成 / 提示 / 未通过）。
 * 说明：这里只画事件计数，不画"进步曲线"——曲线要有统一的评分口径，
 * 而这个项目的口径是"证据"，不是分数。
 */
const props = defineProps<{ turnId: string; days?: number }>()

const CHART_WIDTH = 560
const CHART_HEIGHT = 120
const PADDING_LEFT = 8
const PADDING_BOTTOM = 22

const summary = ref<TrendSummary | null>(null)
const loading = ref(false)
const message = ref('')

const windowDays = computed(() => props.days ?? 14)

const maxValue = computed(() => {
  const current = summary.value
  if (current === null) {
    return 1
  }
  return Math.max(
    1,
    ...current.points.map((point) =>
      Math.max(point.completed, point.hints, point.failed)
    )
  )
})

const barWidth = computed(() => {
  const current = summary.value
  if (current === null || current.points.length === 0) {
    return 8
  }
  return Math.max(3, (CHART_WIDTH - PADDING_LEFT * 2) / current.points.length / 4)
})

interface Bar {
  key: string
  x: number
  y: number
  width: number
  height: number
  tone: 'completed' | 'hints' | 'failed'
}

const bars = computed<Bar[]>(() => {
  const current = summary.value
  if (current === null) {
    return []
  }
  const slot = (CHART_WIDTH - PADDING_LEFT * 2) / Math.max(1, current.points.length)
  const usable = CHART_HEIGHT - PADDING_BOTTOM
  const result: Bar[] = []
  current.points.forEach((point, index) => {
    const baseX = PADDING_LEFT + index * slot + slot / 2
    const series: Array<[Bar['tone'], number]> = [
      ['completed', point.completed],
      ['hints', point.hints],
      ['failed', point.failed]
    ]
    series.forEach(([tone, value], offset) => {
      const height = (value / maxValue.value) * usable
      result.push({
        key: `${point.day}-${tone}`,
        x: baseX + (offset - 1) * (barWidth.value + 1),
        y: CHART_HEIGHT - PADDING_BOTTOM - height,
        width: barWidth.value,
        height,
        tone
      })
    })
  })
  return result
})

const ticks = computed(() => {
  const current = summary.value
  if (current === null || current.points.length === 0) {
    return []
  }
  const slot = (CHART_WIDTH - PADDING_LEFT * 2) / current.points.length
  return current.points
    .map((point, index) => ({
      key: point.day,
      x: PADDING_LEFT + index * slot + slot / 2,
      label: point.day.slice(5)
    }))
    .filter((_, index) => index % Math.ceil(current.points.length / 7) === 0)
})

const rhythm = computed(() => (summary.value === null ? '' : rhythmText(summary.value)))

async function load(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  loading.value = true
  const result = await fetchTrend(props.turnId, windowDays.value)
  loading.value = false
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '学习节奏读取失败'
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
  <section class="trend">
    <header class="trend__head">
      <h3 class="trend__title">学习节奏</h3>
      <p class="trend__desc">
        最近 {{ windowDays }} 天的事件计数，窗口右端是最后一条记录所在日（不取"今天"），
        所以同一段学习记录任何时候看都是同一张图。
      </p>
    </header>

    <p v-if="loading" class="trend__hint">正在读取…</p>
    <p v-else-if="message !== ''" class="trend__error">{{ message }}</p>

    <template v-else-if="summary !== null">
      <div class="trend__chart">
        <svg
          class="trend__svg"
          :viewBox="`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`"
          :width="CHART_WIDTH"
          :height="CHART_HEIGHT"
          role="img"
          aria-label="学习节奏柱状图"
        >
          <line
            :x1="0"
            :y1="CHART_HEIGHT - PADDING_BOTTOM"
            :x2="CHART_WIDTH"
            :y2="CHART_HEIGHT - PADDING_BOTTOM"
            class="trend__axis"
          />
          <rect
            v-for="(bar, index) in bars"
            :key="bar.key"
            :x="bar.x"
            :y="bar.y"
            :width="bar.width"
            :height="bar.height"
            :class="`trend__bar trend__bar--${bar.tone}`"
            :style="{ animationDelay: `${Math.min(index, 20) * 14}ms` }"
            rx="1"
          />
          <text
            v-for="tick in ticks"
            :key="tick.key"
            :x="tick.x"
            :y="CHART_HEIGHT - 6"
            class="trend__tick"
            text-anchor="middle"
          >
            {{ tick.label }}
          </text>
        </svg>
      </div>

      <ul class="trend__legend">
        <li class="trend__legend-item trend__legend-item--completed">
          完成 {{ summary.totals.completed }} 步
        </li>
        <li class="trend__legend-item trend__legend-item--hints">
          提示 {{ summary.totals.hints }} 次
        </li>
        <li class="trend__legend-item trend__legend-item--failed">
          未通过 {{ summary.totals.failed }} 次
        </li>
        <li class="trend__legend-item">提交 {{ summary.totals.submissions }} 份</li>
      </ul>

      <p class="trend__rhythm">{{ rhythm }}</p>
    </template>
  </section>
</template>

<style scoped>
.trend {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 12px;
  background: #fff;
}

.trend__title {
  margin: 0 0 6px;
  font-size: 16px;
  font-weight: 600;
}

.trend__desc {
  margin: 0 0 10px;
  color: var(--st-text-regular);
  font-size: 13px;
  line-height: 1.6;
}

.trend__hint {
  margin: 0;
  color: var(--st-text-secondary);
  font-size: 13px;
}

.trend__error {
  margin: 0;
  color: var(--st-danger, var(--st-danger));
  font-size: 13px;
}

.trend__chart {
  overflow-x: auto;
}

.trend__svg {
  display: block;
}

.trend__axis {
  stroke: var(--st-border-lighter);
  stroke-width: 1;
}

/* 柱子从基线长出来：只动 scaleY，不重排；一次性，不循环。 */
.trend__bar {
  transform-box: fill-box;
  transform-origin: bottom;
  animation: trend-bar-grow var(--st-duration-slow) var(--st-ease-decelerate) both;
}

@keyframes trend-bar-grow {
  from {
    transform: scaleY(0);
  }
  to {
    transform: scaleY(1);
  }
}

.trend__bar--completed {
  fill: var(--st-success);
}

.trend__bar--hints {
  fill: var(--st-primary);
}

.trend__bar--failed {
  fill: var(--st-warning);
}

.trend__tick {
  fill: var(--st-text-secondary);
  font-size: 10px;
}

.trend__legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
  color: var(--st-text-regular);
  font-size: 12px;
}

.trend__legend-item::before {
  content: '';
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 4px;
  border-radius: 2px;
  background: #c8c9cc;
}

.trend__legend-item--completed::before {
  background: var(--st-success);
}

.trend__legend-item--hints::before {
  background: var(--st-primary);
}

.trend__legend-item--failed::before {
  background: var(--st-warning);
}

.trend__rhythm {
  margin: 8px 0 0;
  color: var(--st-text-primary);
  font-size: 13px;
  line-height: 1.6;
}
</style>
