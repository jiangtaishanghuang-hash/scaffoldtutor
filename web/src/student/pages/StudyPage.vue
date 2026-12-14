<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { listRecentTurns, type RecentTurn } from '@/stores/recentTurns'
import EmptyArt from '@/shared/components/EmptyArt.vue'

const router = useRouter()
const auth = useAuthStore()
const recent = ref<RecentTurn[]>([])

const greeting = computed(() => {
  const name = auth.principal?.displayName
  return name ? `${name}，继续今天的学习` : '继续今天的学习'
})

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    return ''
  }
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  const hour = `${date.getHours()}`.padStart(2, '0')
  const minute = `${date.getMinutes()}`.padStart(2, '0')
  return `${month}-${day} ${hour}:${minute}`
}

function openTurn(turnId: string): void {
  void router.push(`/replay?turn=${encodeURIComponent(turnId)}`)
}

function startTopic(): void {
  void router.push('/task-board')
}

onMounted(async () => {
  recent.value = listRecentTurns()
  if (auth.principal === null) {
    await auth.loadPrincipal()
  }
})
</script>

<template>
  <section class="st-page">
    <header class="st-hero-head">
      <p class="st-hero-head__eyebrow">学习空间</p>
      <h1 class="st-hero-head__title">{{ greeting }}</h1>
      <p class="st-hero-head__meta">
        {{ recent.length > 0 ? `${recent.length} 条近期学习记录` : '还没有学习记录' }} ·
        记录仅保存在本机
      </p>
    </header>

    <div class="st-sheet">
      <div class="st-content">
        <button class="st-btn" type="button" @click="startTopic">开始一个新主题</button>

        <section class="st-card">
          <div class="st-card__head">
            <h2 class="st-card__title">最近学习</h2>
            <span class="st-card__extra">{{ recent.length }} / 5</span>
          </div>

          <div v-if="recent.length === 0" class="st-empty">
            <EmptyArt variant="records" />
            <p class="st-empty__title">还没有学习记录</p>
            <p class="st-empty__desc">
              先在任务台写下一个主题，课堂、执行图与评价都会挂在这条记录上。
            </p>
          </div>

          <ul v-else class="st-list">
            <li v-for="item in recent" :key="item.turnId">
              <button class="st-row study-row" type="button" @click="openTurn(item.turnId)">
                <span class="study-row__badge">
                  <van-icon name="bookmark-o" />
                </span>
                <span class="st-row__main">
                  <span class="st-row__title">{{ item.topic }}</span>
                  <span class="st-row__meta">
                    <span
                      class="st-tag"
                      :class="item.learningMode === 'after_class' ? 'st-tag--success' : 'st-tag--primary'"
                    >
                      {{ item.learningMode === 'after_class' ? '课后' : '课上' }}
                    </span>
                    <span>{{ formatTime(item.createdAt) }}</span>
                  </span>
                </span>
                <van-icon name="arrow" class="st-row__arrow" />
              </button>
            </li>
          </ul>
        </section>

        <section class="st-card">
          <h2 class="st-card__title study-guide__title">这里的节奏</h2>
          <ol class="study-guide">
            <li class="study-guide__item">
              <span class="study-guide__num">01</span>
              <span class="st-card__text">
                卡住时先点提示：方向 → 定位 → 线索。两级之后要先写下自己的思路，才能拿到第三级。
              </span>
            </li>
            <li class="study-guide__item">
              <span class="study-guide__num">02</span>
              <span class="st-card__text">
                勾选人工门禁的计划，要经教师放行才会展开成步骤；未勾选则生成后直接开始。
              </span>
            </li>
            <li class="study-guide__item">
              <span class="study-guide__num">03</span>
              <span class="st-card__text">
                教师的评分在你主动确认之前不会显示，评价与反馈都留在同一个回合里。
              </span>
            </li>
          </ol>
        </section>
      </div>
    </div>
  </section>
</template>

<style scoped>
.st-hero-head__eyebrow {
  margin: 8px 0 6px;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.8);
}
.study-row {
  width: 100%;
  border: none;
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.study-row__badge {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: var(--st-primary-light);
  color: var(--st-primary);
  font-size: 20px;
}
.study-guide__title {
  margin-bottom: 12px;
}
.study-guide {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.study-guide__item {
  display: flex;
  gap: 12px;
}
.study-guide__num {
  flex: none;
  padding-top: 1px;
  color: var(--st-primary);
  font-size: 13px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
</style>
