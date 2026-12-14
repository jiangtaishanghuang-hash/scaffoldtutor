<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useStreakStore } from '@/stores/streak'
import CountUp from '@/shared/components/CountUp.vue'

/**
 * 打卡火花（Duolingo 式连续天数，但不做每日提醒）。
 *
 * - 只做"状态展示"：连续天数、最近 7 天、最长记录；不发通知、不弹窗、不打断。
 * - 连续天数按本地日期算：今天有记录 → 从今天往前数；今天还没有 → 从昨天往前数
 *   （火苗不会因为"今天还没开始"就归零）；昨天也没有 → 0。
 * - 数据来自最近 5 个回合的 trend，窗口 30 天；没有数据就老实显示 0。
 */
const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六']
const MILESTONES = [3, 7, 14, 30]

const streak = useStreakStore()

function toDayKey(date: Date): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function shiftDay(dayKey: string, delta: number): string {
  const [year, month, day] = dayKey.split('-').map(Number)
  const date = new Date(year, month - 1, day)
  date.setDate(date.getDate() + delta)
  return toDayKey(date)
}

const activeSet = computed(() => new Set(streak.activeDays))

const todayKey = toDayKey(new Date())
const todayActive = computed(() => activeSet.value.has(todayKey))

const currentStreak = computed(() => {
  const days = activeSet.value
  let anchor = todayKey
  if (!days.has(anchor)) {
    const yesterday = shiftDay(todayKey, -1)
    if (!days.has(yesterday)) {
      return 0
    }
    anchor = yesterday
  }
  let count = 0
  let cursor = anchor
  while (days.has(cursor)) {
    count += 1
    cursor = shiftDay(cursor, -1)
  }
  return count
})

const bestStreak = computed(() => {
  const ordered = [...streak.activeDays]
  let best = 0
  let run = 0
  let previous = ''
  for (const day of ordered) {
    run = previous !== '' && shiftDay(previous, 1) === day ? run + 1 : 1
    best = Math.max(best, run)
    previous = day
  }
  return best
})

const week = computed(() => {
  const today = new Date()
  return Array.from({ length: 7 }, (_, index) => {
    const offset = 6 - index
    const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - offset)
    const key = toDayKey(date)
    return {
      key,
      label: WEEKDAYS[date.getDay()],
      on: activeSet.value.has(key),
      isToday: offset === 0
    }
  })
})

const tier = computed(() => {
  const value = currentStreak.value
  if (value <= 0) return 0
  if (value < 3) return 1
  if (value < 7) return 2
  if (value < 14) return 3
  return 4
})

const nextMilestone = computed(() => MILESTONES.find((item) => item > currentStreak.value) ?? null)

const milestonePercent = computed(() => {
  const next = nextMilestone.value
  if (next === null) {
    return 100
  }
  return Math.min(100, Math.round((currentStreak.value / next) * 100))
})

const subText = computed(() => {
  if (currentStreak.value === 0) {
    return '完成一步就开始计数'
  }
  if (todayActive.value) {
    return '今天已打卡，火苗正旺'
  }
  return '今天还没开始，完成一步就能续上'
})

onMounted(() => {
  void streak.refresh()
})
</script>

<template>
  <section class="streak" :class="`streak--t${tier}`" aria-label="连续学习打卡">
    <span class="streak__flame" aria-hidden="true">
      <span class="streak__glow"></span>
      <van-icon name="fire" />
    </span>

    <div class="streak__body">
      <p class="streak__title">
        <template v-if="currentStreak > 0">
          连续 <strong><CountUp :value="currentStreak" /> 天</strong>
        </template>
        <template v-else-if="streak.loading">正在统计…</template>
        <template v-else>还没有连续记录</template>
        <span v-if="bestStreak > 0" class="streak__best">最长 {{ bestStreak }} 天</span>
      </p>
      <p class="streak__sub">{{ subText }}</p>

      <div class="streak__week" aria-hidden="true">
        <span
          v-for="day in week"
          :key="day.key"
          class="streak__day"
          :class="{ 'is-on': day.on, 'is-today': day.isToday }"
          :title="day.key"
        >
          <i class="streak__dot"></i>
          <em class="streak__label">{{ day.label }}</em>
        </span>
      </div>
    </div>

    <div v-if="nextMilestone !== null" class="streak__next">
      <span>再 {{ nextMilestone - currentStreak }} 天</span>
      <span class="streak__bar"><i :style="{ width: `${milestonePercent}%` }"></i></span>
    </div>
  </section>
</template>

<style scoped>
.streak {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  overflow: hidden;
  border-radius: var(--st-radius-student);
  background: var(--st-bg-card);
  box-shadow: var(--st-shadow-card);
}

.streak__flame {
  position: relative;
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  border-radius: 14px;
  color: #c0c4cc;
  font-size: 26px;
  background: #f4f4f5;
  transition:
    color var(--st-duration-base) var(--st-ease-standard),
    background var(--st-duration-base) var(--st-ease-standard);
}

.streak__glow {
  position: absolute;
  inset: -10px;
  border-radius: 50%;
  background: radial-gradient(circle, currentColor 0%, transparent 68%);
  opacity: 0;
  transition: opacity var(--st-duration-base) var(--st-ease-standard);
  pointer-events: none;
}

.streak__body {
  flex: 1;
  min-width: 0;
}

.streak__title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin: 0;
  color: var(--st-text-primary);
  font-size: 15px;
  font-weight: 600;
}

.streak__title strong {
  font-size: 20px;
  font-weight: 800;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.streak__best {
  color: var(--st-text-secondary);
  font-size: 11px;
  font-weight: 400;
}

.streak__sub {
  margin: 4px 0 8px;
  color: var(--st-text-secondary);
  font-size: 11px;
  line-height: 1.4;
}

.streak__week {
  display: flex;
  gap: 8px;
}

.streak__day {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
}

.streak__dot {
  display: block;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: #eef1f6;
  transition: background var(--st-duration-base) var(--st-ease-standard);
}

.streak__label {
  color: var(--st-text-placeholder);
  font-size: 9px;
  font-style: normal;
  line-height: 1;
}

.streak__day.is-today .streak__label {
  color: var(--st-text-regular);
  font-weight: 600;
}

.streak__next {
  display: flex;
  flex: none;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  color: var(--st-text-secondary);
  font-size: 10px;
}

.streak__bar {
  display: block;
  width: 56px;
  height: 4px;
  overflow: hidden;
  border-radius: 2px;
  background: #eef1f6;
}

.streak__bar i {
  display: block;
  height: 100%;
  border-radius: 2px;
  background: currentColor;
  transition: width var(--st-duration-slow) var(--st-ease-decelerate);
}

/* ---- 火苗层级：天数越多，颜色越"烫" ---- */
.streak--t1 .streak__flame {
  color: #ffc53d;
  background: #fff7e6;
}
.streak--t2 .streak__flame {
  color: #ff9c3f;
  background: #fff2e8;
}
.streak--t3 .streak__flame {
  color: #ff7a45;
  background: #fff1e9;
}
.streak--t4 .streak__flame {
  color: #ff4d4f;
  background: #fff0f0;
}

.streak--t1 .streak__glow,
.streak--t2 .streak__glow,
.streak--t3 .streak__glow,
.streak--t4 .streak__glow {
  opacity: 0.16;
}

.streak--t1 .streak__day.is-on .streak__dot {
  background: #ffc53d;
}
.streak--t2 .streak__day.is-on .streak__dot {
  background: #ff9c3f;
}
.streak--t3 .streak__day.is-on .streak__dot {
  background: #ff7a45;
}
.streak--t4 .streak__day.is-on .streak__dot {
  background: #ff4d4f;
}

.streak__day.is-today .streak__dot {
  box-shadow: 0 0 0 2px rgba(255, 122, 69, 0.25);
}

/* 火苗轻微摇曳：只在有连续记录时播放，2.6s，不抢注意力 */
.streak--t1 .streak__flame :deep(.van-icon),
.streak--t2 .streak__flame :deep(.van-icon),
.streak--t3 .streak__flame :deep(.van-icon),
.streak--t4 .streak__flame :deep(.van-icon) {
  animation: flame-flicker 2.6s ease-in-out infinite;
  transform-origin: 50% 90%;
}

@keyframes flame-flicker {
  0%,
  100% {
    transform: scale(1) rotate(0deg);
  }
  35% {
    transform: scale(1.06) rotate(-3deg);
  }
  70% {
    transform: scale(0.98) rotate(2deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .streak__flame :deep(.van-icon) {
    animation: none;
  }
}
</style>
