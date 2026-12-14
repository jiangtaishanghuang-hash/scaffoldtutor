import { defineStore } from 'pinia'
import { ref } from 'vue'
import { fetchTrend } from '@/api/trend'
import { listRecentTurns } from '@/stores/recentTurns'

/**
 * 学习打卡（火花）数据。
 *
 * 学生没有"我的全部回合"接口，所以只能汇总本机最近 5 个回合的 trend（近 30 天）：
 * 只要某天有任意事件（完成/提示/未通过/提交/驳回），就算这一天"有学习"。
 * 这里只负责取数，连续天数/最长连续由组件按本地日期算。
 */
export const useStreakStore = defineStore('streak', () => {
  const activeDays = ref<string[]>([])
  const loading = ref(false)
  const loaded = ref(false)

  async function refresh(turnIds?: string[]): Promise<void> {
    const ids = (turnIds ?? listRecentTurns().map((turn) => turn.turnId))
      .filter((id) => id !== '')
      .slice(0, 5)
    if (ids.length === 0) {
      activeDays.value = []
      loaded.value = true
      return
    }
    loading.value = true
    const results = await Promise.all(ids.map((id) => fetchTrend(id, 30)))
    const days = new Set<string>()
    for (const result of results) {
      if (!result.ok || !result.data) {
        continue
      }
      for (const point of result.data.points) {
        if (
          point.completed + point.hints + point.failed + point.submissions + point.rejected >
          0
        ) {
          days.add(point.day)
        }
      }
    }
    activeDays.value = [...days].sort()
    loading.value = false
    loaded.value = true
  }

  return { activeDays, loading, loaded, refresh }
})
