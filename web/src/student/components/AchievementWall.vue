<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { fetchProgress } from '@/api/progress'
import { fetchTrend } from '@/api/trend'
import { fetchStudentEvaluation, type EvaluationSummary } from '@/api/evaluations'
import { listRecentTurns } from '@/stores/recentTurns'

/**
 * 成就墙：徽章全部由真实数据推导（步骤完成数、提示次数、提交数、掌握节点、教师评分），
 * 不编造进度；数据没到就显示"未解锁"，并把还差多少写清楚。
 *
 * 统计口径是"本机最近 5 个回合的累计"：学生没有"我的全部回合"接口，
 * 所以以 localStorage 里的最近回合为准（最多 5 条），跨回合计完成/提交/掌握，
 * 不同回合里同一个 node_ref 只算一次。
 */
const props = defineProps<{ turnId: string }>()

const MAX_SCOPE = 5

const loading = ref(false)
const errorText = ref('')
const scopeSize = ref(0)
const evaluation = ref<EvaluationSummary | null>(null)
const stats = ref({
  completed: 0,
  hints: 0,
  submissions: 0,
  activeDays: 0,
  mastered: 0
})

const score = computed(() => evaluation.value?.score ?? null)

interface Badge {
  key: string
  icon: string
  name: string
  desc: string
  done: boolean
  current: number
  target: number
}

const badges = computed<Badge[]>(() => {
  const completed = stats.value.completed
  const done = (
    condition: boolean,
    current: number,
    target: number
  ): Pick<Badge, 'done' | 'current' | 'target'> => ({
    done: condition,
    current: Math.min(current, target),
    target
  })

  return [
    {
      key: 'first-step',
      icon: 'passed',
      name: '第一步',
      desc: '完成 1 个执行步骤',
      ...done(completed >= 1, completed, 1)
    },
    {
      key: 'five-steps',
      icon: 'todo-list',
      name: '稳步前进',
      desc: '累计完成 5 个执行步骤',
      ...done(completed >= 5, completed, 5)
    },
    {
      key: 'submit-once',
      icon: 'edit',
      name: '初次复盘',
      desc: '提交 1 份学习记录',
      ...done(stats.value.submissions >= 1, stats.value.submissions, 1)
    },
    {
      key: 'submit-three',
      icon: 'clock-o',
      name: '复盘习惯',
      desc: '累计提交 3 份学习记录',
      ...done(stats.value.submissions >= 3, stats.value.submissions, 3)
    },
    {
      key: 'no-hint',
      icon: 'bulb-o',
      name: '独立思考',
      desc: '完成 3 步且没有使用提示',
      ...done(completed >= 3 && stats.value.hints === 0, completed, 3)
    },
    {
      key: 'mastered-three',
      icon: 'medal',
      name: '掌握三个',
      desc: '3 个知识点达到"已掌握"',
      ...done(stats.value.mastered >= 3, stats.value.mastered, 3)
    },
    {
      key: 'high-score',
      icon: 'star',
      name: '高分评价',
      desc: '最近一次教师评价 ≥ 90 分',
      ...done((score.value ?? 0) >= 90, score.value ?? 0, 90)
    },
    {
      key: 'streak',
      icon: 'flag-o',
      name: '持续学习',
      desc: '3 天有学习记录',
      ...done(stats.value.activeDays >= 3, stats.value.activeDays, 3)
    }
  ]
})

const unlockedCount = computed(() => badges.value.filter((badge) => badge.done).length)

const flipped = ref('')

function toggleFlip(key: string): void {
  flipped.value = flipped.value === key ? '' : key
}

/** 跑马灯内容：只放已经成立的事实，不写"加油"这类空话。 */
const marqueeItems = computed<string[]>(() => {
  const items: string[] = []
  if (stats.value.completed > 0) {
    items.push(`累计完成 ${stats.value.completed} 个步骤`)
  }
  if (stats.value.submissions > 0) {
    items.push(`提交 ${stats.value.submissions} 份学习记录`)
  }
  if (stats.value.hints > 0) {
    items.push(`使用 ${stats.value.hints} 次提示`)
  }
  if (stats.value.activeDays > 0) {
    items.push(`${stats.value.activeDays} 天有学习记录`)
  }
  if (score.value !== null) {
    items.push(`教师评价 ${score.value} 分`)
  }
  for (const badge of badges.value) {
    if (badge.done) {
      items.push(`解锁「${badge.name}」`)
    }
  }
  return items.slice(0, 10)
})

const loopItems = computed(() => [...marqueeItems.value, ...marqueeItems.value])

function scopeTurnIds(): string[] {
  const ids = listRecentTurns()
    .map((turn) => turn.turnId)
    .filter((id) => id !== '')
  if (ids.length > 0) {
    return ids.slice(0, MAX_SCOPE)
  }
  return props.turnId === '' ? [] : [props.turnId]
}

async function load(): Promise<void> {
  const ids = scopeTurnIds()
  scopeSize.value = ids.length
  if (ids.length === 0) {
    return
  }
  loading.value = true
  errorText.value = ''

  const results = await Promise.all(
    ids.map(async (id) => {
      const [trendResult, progressResult] = await Promise.all([
        fetchTrend(id, 30),
        fetchProgress(id)
      ])
      return {
        trend: trendResult.ok ? trendResult.data ?? null : null,
        progress: progressResult.ok ? progressResult.data ?? null : null
      }
    })
  )
  // 评价只取最近一个回合：它本身就是"最近一次评价"。
  const evaluationResult = await fetchStudentEvaluation(ids[0])
  loading.value = false

  let completed = 0
  let hints = 0
  let submissions = 0
  let anyOk = false
  const days = new Set<string>()
  const masteredRefs = new Set<string>()

  for (const item of results) {
    if (item.trend) {
      anyOk = true
      completed += item.trend.totals.completed
      hints += item.trend.totals.hints
      submissions += item.trend.totals.submissions
      for (const point of item.trend.points) {
        if (
          point.completed + point.hints + point.failed + point.submissions + point.rejected >
          0
        ) {
          days.add(point.day)
        }
      }
    }
    if (item.progress) {
      anyOk = true
      for (const node of item.progress.nodes) {
        if (node.level === 'mastered') {
          masteredRefs.add(node.nodeRef)
        }
      }
    }
  }

  stats.value = {
    completed,
    hints,
    submissions,
    activeDays: days.size,
    mastered: masteredRefs.size
  }
  // 评价未确认时后端返回 404，是正常状态，不算错误。
  evaluation.value = evaluationResult.ok ? evaluationResult.data ?? null : null

  if (!anyOk) {
    errorText.value = '成就数据读取失败，稍后重试'
  }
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
  <section class="wall">
    <header class="wall__head">
      <div>
        <h2 class="wall__title">成就墙</h2>
        <p class="wall__sub">
          完成步骤、提交复盘、拿到评价，徽章会自动点亮<template v-if="scopeSize > 1">（累计最近
            {{ scopeSize }} 个回合）</template>。
        </p>
      </div>
      <span class="wall__count">{{ unlockedCount }} / {{ badges.length }}</span>
    </header>

    <div v-if="marqueeItems.length > 0" class="wall__marquee" aria-label="最近成就">
      <div class="wall__track">
        <span v-for="(item, index) in loopItems" :key="`${item}-${index}`" class="wall__chip">
          {{ item }}
        </span>
      </div>
    </div>
    <p v-else class="wall__hint">完成第一个步骤后，这里会滚动你的成就。</p>

    <ul class="wall__grid">
      <li
        v-for="badge in badges"
        :key="badge.key"
        class="wall__badge"
        :class="{ 'wall__badge--on': badge.done, 'wall__badge--flipped': flipped === badge.key }"
        role="button"
        tabindex="0"
        :aria-label="`${badge.name}：${badge.desc}`"
        @click="toggleFlip(badge.key)"
        @keydown.enter.prevent="toggleFlip(badge.key)"
        @keydown.space.prevent="toggleFlip(badge.key)"
      >
        <span class="wall__flip">
          <span class="wall__face wall__face--front">
            <span class="wall__medal">
              <van-icon :name="badge.icon" />
            </span>
            <span class="wall__name">{{ badge.name }}</span>
            <span class="wall__progress">
              {{ badge.done ? '已解锁' : `${badge.current} / ${badge.target}` }}
            </span>
          </span>
          <span class="wall__face wall__face--back">
            <span class="wall__back-name">{{ badge.name }}</span>
            <span class="wall__back-desc">{{ badge.desc }}</span>
            <span class="wall__back-state">
              {{ badge.done ? '已解锁' : `还差 ${badge.target - badge.current}` }}
            </span>
          </span>
        </span>
      </li>
    </ul>

    <p class="wall__hint wall__flip-hint">点徽章看解锁条件</p>

    <p v-if="loading" class="wall__hint">正在点亮成就…</p>
    <p v-else-if="errorText" class="st-error-text">{{ errorText }}</p>
  </section>
</template>

<style scoped>
.wall {
  padding: 16px;
  background: var(--st-bg-card);
  border-radius: var(--st-radius-student);
  box-shadow: var(--st-shadow-card);
}

.wall__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.wall__title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--st-text-primary);
}

.wall__sub {
  margin: 4px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--st-text-secondary);
}

.wall__count {
  flex: none;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--st-primary-light);
  color: var(--st-primary);
  font-size: 12px;
  font-weight: 600;
}

.wall__marquee {
  margin: 10px -16px 14px;
  padding: 8px 0;
  overflow: hidden;
  background: var(--st-primary-light);
}

.wall__track {
  display: flex;
  width: max-content;
  animation: wall-marquee 26s linear infinite;
}

.wall__marquee:hover .wall__track {
  animation-play-state: paused;
}

.wall__chip {
  flex: none;
  margin-right: 8px;
  padding: 4px 10px;
  border-radius: 999px;
  background: #fff;
  color: var(--st-primary);
  font-size: 12px;
  line-height: 1.4;
  white-space: nowrap;
}

@keyframes wall-marquee {
  from {
    transform: translateX(0);
  }
  to {
    transform: translateX(-50%);
  }
}

.wall__grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.wall__badge {
  perspective: 700px;
  border-radius: 12px;
  cursor: pointer;
  text-align: center;
  outline: none;
}

.wall__badge:focus-visible {
  box-shadow: 0 0 0 2px var(--st-primary);
}

.wall__flip {
  position: relative;
  display: block;
  width: 100%;
  height: 104px;
  transform-style: preserve-3d;
  transition: transform 520ms cubic-bezier(0.16, 1, 0.3, 1);
}

.wall__badge--flipped .wall__flip {
  transform: rotateY(180deg);
}

.wall__face {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 8px 2px;
  border-radius: 12px;
  backface-visibility: hidden;
  -webkit-backface-visibility: hidden;
}

.wall__face--front {
  justify-content: flex-start;
}

.wall__face--back {
  justify-content: center;
  gap: 3px;
  padding: 8px 6px;
  background: var(--st-primary-light);
  transform: rotateY(180deg);
}

.wall__back-name {
  font-size: 11px;
  font-weight: 700;
  color: var(--st-primary);
}

.wall__back-desc {
  display: -webkit-box;
  overflow: hidden;
  color: var(--st-text-regular);
  font-size: 9px;
  line-height: 1.35;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.wall__back-state {
  color: var(--st-text-secondary);
  font-size: 9px;
}

.wall__badge--on .wall__back-state {
  color: var(--st-success);
}

.wall__badge:hover .wall__face--front .wall__medal {
  transform: translateY(-2px);
}

.wall__flip-hint {
  margin: 10px 0 0;
  text-align: center;
}

.wall__medal {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: var(--st-info-light);
  color: var(--st-text-placeholder);
  font-size: 22px;
  transition:
    background var(--st-duration-base) var(--st-ease-standard),
    color var(--st-duration-base) var(--st-ease-standard),
    transform var(--st-duration-base) var(--st-ease-decelerate);
}

.wall__badge--on .wall__medal {
  background: linear-gradient(135deg, #2878e5 0%, #6aa5f0 100%);
  color: #fff;
  box-shadow: 0 6px 14px rgba(64, 158, 255, 0.32);
  animation: medal-in 460ms cubic-bezier(0.16, 1, 0.3, 1) both;
}

@keyframes medal-in {
  0% {
    transform: scale(0.6) rotate(-10deg);
  }
  60% {
    transform: scale(1.12) rotate(3deg);
  }
  100% {
    transform: scale(1) rotate(0deg);
  }
}

.wall__name {
  font-size: 12px;
  font-weight: 600;
  color: var(--st-text-regular);
}

.wall__badge--on .wall__name {
  color: var(--st-text-primary);
}

.wall__progress {
  font-size: 10px;
  color: var(--st-text-placeholder);
}

.wall__badge--on .wall__progress {
  color: var(--st-success);
}

.wall__hint {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--st-text-secondary);
}

@media (prefers-reduced-motion: reduce) {
  .wall__marquee {
    overflow-x: auto;
  }
  .wall__track {
    animation: none;
  }
  .wall__badge--on .wall__medal {
    animation: none;
  }
}

/* 用户手动关掉动效时，跑马灯也不滚动 */
:global(html[data-motion='off']) .wall__track {
  animation: none;
}
:global(html[data-motion='off']) .wall__marquee {
  overflow-x: auto;
}
</style>
