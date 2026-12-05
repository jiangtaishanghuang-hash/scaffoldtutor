<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { listRecentTurns, type RecentTurn } from '@/stores/recentTurns'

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
  void router.push(`/stream/${encodeURIComponent(turnId)}`)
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
  <section class="page">
    <div class="page__intro">
      <h2 class="page__heading">学习</h2>
      <p class="page__desc">{{ greeting }}</p>
    </div>

    <van-button type="primary" block round class="page__start" @click="startTopic">
      开始一个新主题
    </van-button>

    <section class="page__recent">
      <h3 class="page__subtitle">最近的学习</h3>
      <p v-if="recent.length === 0" class="page__empty">
        还没有学习记录。先在任务台写下一个主题，课堂、执行图与评价都会挂在这条记录上。
      </p>
      <ul v-else class="page__list">
        <li
          v-for="item in recent"
          :key="item.turnId"
          class="page__item"
          @click="openTurn(item.turnId)"
        >
          <span class="page__item-topic">{{ item.topic }}</span>
          <span class="page__item-meta">
            <span class="page__item-mode">
              {{ item.learningMode === 'after_class' ? '课后复习' : '课上学习' }}
            </span>
            <span class="page__item-time">{{ formatTime(item.createdAt) }}</span>
          </span>
        </li>
      </ul>
    </section>

    <section class="page__guide">
      <h3 class="page__subtitle">这里的节奏</h3>
      <p class="page__guide-line">
        卡住时先点提示：方向 → 定位 → 线索，两级之后要先写下自己的思路，才能拿到第三级。
      </p>
      <p class="page__guide-line">
        计划要经教师放行才会展开成步骤；教师的评分在你被动确认之前不会显示。
      </p>
    </section>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 100%;
  box-sizing: border-box;
  padding: 16px;
}
.page__intro {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.page__heading {
  margin: 0;
  font-size: 20px;
  color: #323233;
}
.page__desc {
  margin: 0;
  font-size: 14px;
  color: #969799;
}
.page__start {
  margin-top: 4px;
}
.page__recent,
.page__guide {
  padding: 14px;
  border: 1px solid #ebedf0;
  border-radius: 12px;
  background: #fff;
}
.page__subtitle {
  margin: 0 0 10px;
  font-size: 15px;
  color: #323233;
}
.page__empty {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: #969799;
}
.page__list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.page__item {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px dashed #f2f3f5;
  cursor: pointer;
}
.page__item:last-child {
  border-bottom: none;
}
.page__item-topic {
  flex: 1;
  overflow: hidden;
  font-size: 14px;
  color: #323233;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.page__item-time {
  flex: none;
  font-size: 12px;
  color: #969799;
}
.page__item-meta {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
}
.page__item-mode {
  padding: 2px 6px;
  border-radius: 999px;
  background: #f0f5ff;
  color: #2f54eb;
  font-size: 11px;
}
.page__guide-line {
  margin: 0 0 8px;
  font-size: 13px;
  line-height: 1.7;
  color: #646566;
}
.page__guide-line:last-child {
  margin-bottom: 0;
}
</style>
