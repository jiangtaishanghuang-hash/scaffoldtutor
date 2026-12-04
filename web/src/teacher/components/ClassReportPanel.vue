<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import { fetchClassReport, toMarkdown, type ClassReport } from '@/api/classReport'

const props = defineProps<{ classId: string }>()

const days = ref<7 | 14 | 30>(7)
const report = ref<ClassReport | null>(null)
const loading = ref(false)
const failed = ref(false)

const rangeText = computed(() =>
  report.value === null ? '' : `${report.value.startDate} → ${report.value.endDate}`
)

const diffText = computed(() => {
  const item = report.value
  if (item === null) {
    return ''
  }
  if (item.meanAbsDiff === null) {
    return '差异率样本不足'
  }
  return `平均绝对差异 ${item.meanAbsDiff.toFixed(2)} 分，命中率 ${((item.hitRate ?? 0) * 100).toFixed(1)}%`
})

const previousText = computed(() => {
  const item = report.value
  if (item === null) {
    return ''
  }
  const total =
    item.previousCompleted + item.previousHints + item.previousFailed + item.previousSubmissions
  if (total === 0) {
    return '上一周期没有记录（首次周报或窗口前无活动）'
  }
  const trend = (before: number, after: number): string => {
    const delta = after - before
    if (delta === 0) {
      return '持平'
    }
    return delta > 0 ? `+${delta}` : String(delta)
  }
  return `上一周期（${item.previousStartDate} → ${item.previousEndDate}）：完成 ${item.previousCompleted} → ${item.completed}（${trend(item.previousCompleted, item.completed)}）｜提示 ${item.previousHints} → ${item.hints}（${trend(item.previousHints, item.hints)}）`
})

async function load(): Promise<void> {
  if (props.classId === '') {
    return
  }
  loading.value = true
  const result = await fetchClassReport(props.classId, days.value)
  loading.value = false
  if (!result.ok || !result.data) {
    failed.value = true
    report.value = null
    return
  }
  failed.value = false
  report.value = result.data
}

function onExport(): void {
  const item = report.value
  if (item === null) {
    showToast('周报还没加载出来')
    return
  }
  const text = `\ufeff${toMarkdown(item)}`
  const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `class-report-${item.classId}-${item.endDate}.md`
  anchor.click()
  URL.revokeObjectURL(url)
}

function onDaysChange(value: 7 | 14 | 30): void {
  days.value = value
  void load()
}

watch(
  () => props.classId,
  () => {
    report.value = null
    void load()
  }
)

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="report">
    <div class="report__head">
      <h3 class="report__title">班级周报</h3>
      <div class="report__switcher">
        <button
          v-for="option in [7, 14, 30] as const"
          :key="option"
          type="button"
          class="report__tab"
          :class="{ 'report__tab--active': days === option }"
          @click="onDaysChange(option)"
        >
          {{ option }} 天
        </button>
      </div>
    </div>

    <p v-if="loading" class="report__note">正在读取…</p>
    <p v-else-if="failed" class="report__note report__note--error">周报读取失败，稍后重试</p>
    <p v-else-if="report === null" class="report__note">暂无数据</p>
    <template v-else>
      <p class="report__range">
        {{ rangeText }}
        <span class="report__hint">（右端取最后一条事件所在日，不随打开时间变化）</span>
      </p>
      <p class="report__previous">{{ previousText }}</p>
      <ul class="report__stats">
        <li class="report__stat">
          <span class="report__stat-value">{{ report.activeStudents }}/{{ report.studentCount }}</span>
          <span class="report__stat-label">活跃学生</span>
        </li>
        <li class="report__stat">
          <span class="report__stat-value">{{ report.completed }}</span>
          <span class="report__stat-label">完成步数</span>
        </li>
        <li class="report__stat">
          <span class="report__stat-value">{{ report.hints }}</span>
          <span class="report__stat-label">提示</span>
        </li>
        <li class="report__stat">
          <span class="report__stat-value">{{ report.failed }}</span>
          <span class="report__stat-label">未通过</span>
        </li>
        <li class="report__stat">
          <span class="report__stat-value">{{ report.submissions }}</span>
          <span class="report__stat-label">提交物</span>
        </li>
      </ul>
      <p class="report__judge">
        批改：终审 {{ report.confirmedEvaluations }} 份、降级 {{ report.degradedEvaluations }} 份；{{
          diffText
        }}
      </p>
      <div v-if="report.nodes.length > 0" class="report__nodes">
        <p class="report__nodes-head">知识点卡点（按未通过 + 提示排序）</p>
        <ul class="report__node-list">
          <li v-for="node in report.nodes.slice(0, 5)" :key="node.nodeRef" class="report__node">
            <span class="report__node-title">{{ node.title }}</span>
            <span class="report__node-ref">{{ node.nodeRef }}</span>
            <span class="report__node-stats">
              提示 {{ node.hints }}｜未通过 {{ node.failed }}｜完成 {{ node.completed }}
            </span>
          </li>
        </ul>
      </div>
      <div class="report__actions">
        <button class="report__button" type="button" @click="onExport">导出 Markdown</button>
        <span class="report__caption">只数事件，不判断进步或退步</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.report {
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  background: #f7f8fa;
}

.report__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.report__title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #323233;
}

.report__switcher {
  display: flex;
  gap: 6px;
}

.report__tab {
  padding: 2px 10px;
  border: 1px solid #dcdee0;
  border-radius: 999px;
  background: #fff;
  color: #646566;
  font-size: 12px;
  cursor: pointer;
}

.report__tab--active {
  border-color: #1989fa;
  background: #ecf5ff;
  color: #1989fa;
}

.report__range {
  margin: 8px 0 0;
  color: #646566;
  font-size: 12px;
}

.report__hint {
  color: #969799;
}

.report__previous {
  margin: 4px 0 0;
  color: #d48806;
  font-size: 12px;
}

.report__nodes {
  margin-top: 10px;
}

.report__nodes-head {
  margin: 0;
  color: #323233;
  font-size: 12px;
  font-weight: 600;
}

.report__node-list {
  margin: 6px 0 0;
  padding: 0;
  list-style: none;
}

.report__node {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 4px 0;
  border-bottom: 1px dashed #ebedf0;
  font-size: 12px;
}

.report__node-title {
  color: #323233;
}

.report__node-ref {
  color: #969799;
}

.report__node-stats {
  margin-left: auto;
  color: #646566;
}

.report__note {
  margin: 8px 0 0;
  color: #969799;
  font-size: 13px;
}

.report__note--error {
  color: #ee0a24;
}

.report__stats {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.report__stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.report__stat-value {
  color: #323233;
  font-size: 18px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.report__stat-label {
  color: #969799;
  font-size: 12px;
}

.report__judge {
  margin: 10px 0 0;
  color: #646566;
  font-size: 13px;
}

.report__actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
}

.report__button {
  padding: 4px 14px;
  border: 1px solid #1989fa;
  border-radius: 6px;
  background: #fff;
  color: #1989fa;
  font-size: 13px;
  cursor: pointer;
}

.report__caption {
  color: #969799;
  font-size: 12px;
}
</style>
