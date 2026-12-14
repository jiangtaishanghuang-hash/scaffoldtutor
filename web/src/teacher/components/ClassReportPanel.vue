<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { toastInfo } from '@/utils/toast'
import { fetchClassReport, toMarkdown, type ClassReport } from '@/api/classReport'
import {
  fetchClassReportAi,
  fetchLessonDraft,
  type ClassReportAi,
  type LessonDraft
} from '@/api/teacherCopilot'

const props = defineProps<{ classId: string }>()

const days = ref<7 | 14 | 30>(7)
const report = ref<ClassReport | null>(null)
const loading = ref(false)
const failed = ref(false)
const ai = ref<ClassReportAi | null>(null)
const aiLoading = ref(false)
const aiError = ref('')
const lesson = ref<LessonDraft | null>(null)
const lessonLoading = ref(false)
const lessonError = ref('')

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

const aiSourceLabel = computed(() => (ai.value?.source === 'model' ? '模型生成' : '规则建议'))

async function onAi(): Promise<void> {
  aiLoading.value = true
  aiError.value = ''
  const result = await fetchClassReportAi(props.classId, days.value)
  aiLoading.value = false
  if (!result.ok || !result.data) {
    aiError.value = 'AI 分析生成失败，稍后重试'
    ai.value = null
    return
  }
  ai.value = result.data
}

async function onLesson(): Promise<void> {
  lessonLoading.value = true
  lessonError.value = ''
  const result = await fetchLessonDraft(props.classId, '下一节课')
  lessonLoading.value = false
  if (!result.ok || !result.data) {
    lessonError.value = 'AI 备课单生成失败，稍后重试'
    lesson.value = null
    return
  }
  lesson.value = result.data
}

function onExport(): void {
  const item = report.value
  if (item === null) {
    toastInfo('周报还没加载出来')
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
  ai.value = null
  void load()
}

watch(
  () => props.classId,
  () => {
    report.value = null
    ai.value = null
    lesson.value = null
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
      <div class="report__ai">
        <div class="report__ai-head">
          <span class="report__ai-title">AI 周报分析</span>
          <span v-if="ai" class="report__ai-source">{{ aiSourceLabel }}</span>
        </div>
        <p v-if="aiError" class="report__note report__note--error">{{ aiError }}</p>
        <template v-if="ai">
          <p class="report__ai-summary">{{ ai.summary }}</p>
          <ul v-if="ai.findings.length" class="report__ai-list">
            <li v-for="item in ai.findings" :key="item">{{ item }}</li>
          </ul>
          <div v-if="ai.actions.length" class="report__ai-actions">
            <span class="report__ai-label">下周动作</span>
            <ul class="report__ai-list">
              <li v-for="item in ai.actions" :key="item">{{ item }}</li>
            </ul>
          </div>
          <div v-if="ai.focusNodes.length" class="report__ai-actions">
            <span class="report__ai-label">优先知识点</span>
            <p v-for="item in ai.focusNodes" :key="item.nodeRef" class="report__ai-focus">
              {{ item.title }}（{{ item.nodeRef }}）：{{ item.reason }}
            </p>
          </div>
          <div v-if="ai.focusStudents.length" class="report__ai-actions">
            <span class="report__ai-label">重点关注</span>
            <p v-for="item in ai.focusStudents" :key="item.displayName" class="report__ai-focus">
              {{ item.displayName }}：{{ item.reason }}
            </p>
          </div>
        </template>
        <div class="report__ai-buttons">
          <button class="report__button" type="button" :disabled="aiLoading" @click="onAi">
            {{ aiLoading ? '生成中…' : ai ? '重新生成分析' : '生成 AI 分析' }}
          </button>
          <button class="report__button report__button--ghost" type="button" :disabled="lessonLoading" @click="onLesson">
            {{ lessonLoading ? '生成中…' : '生成 AI 备课单' }}
          </button>
        </div>
      </div>

      <div v-if="lessonError" class="report__note report__note--error">{{ lessonError }}</div>
      <div v-if="lesson" class="report__lesson">
        <div class="report__ai-head">
          <span class="report__ai-title">AI 备课单</span>
          <span class="report__ai-source">{{ lesson.source === 'model' ? '模型生成' : '规则建议' }}</span>
        </div>
        <p class="report__ai-summary">{{ lesson.classSummary }}</p>
        <div class="report__lesson-grid">
          <div><span class="report__ai-label">目标</span><ul class="report__ai-list"><li v-for="x in lesson.objectives" :key="x">{{ x }}</li></ul></div>
          <div><span class="report__ai-label">重点</span><ul class="report__ai-list"><li v-for="x in lesson.keyPoints" :key="x">{{ x }}</li></ul></div>
          <div><span class="report__ai-label">课堂提问</span><ul class="report__ai-list"><li v-for="x in lesson.questions" :key="x">{{ x }}</li></ul></div>
          <div><span class="report__ai-label">分层</span><ul class="report__ai-list"><li v-for="x in lesson.differentiation" :key="x">{{ x }}</li></ul></div>
        </div>
        <p class="report__ai-focus"><strong>出口题：</strong>{{ lesson.exitTicket }}</p>
        <p class="report__ai-focus"><strong>看什么证据：</strong>{{ lesson.evidence }}</p>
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
  border-color: var(--st-primary);
  background: #eaf2fe;
  color: var(--st-primary);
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
  color: var(--st-danger);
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
  border: 1px solid var(--st-primary);
  border-radius: 6px;
  background: #fff;
  color: var(--st-primary);
  font-size: 13px;
  cursor: pointer;
}

.report__caption {
  color: #969799;
  font-size: 12px;
}

.report__ai,
.report__lesson {
  margin-top: 12px;
  padding: 12px;
  border: 1px solid #e4e8ef;
  border-radius: 8px;
  background: #fff;
}

.report__ai-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.report__ai-title {
  font-size: 13px;
  font-weight: 600;
  color: #323233;
}

.report__ai-source {
  padding: 2px 8px;
  border-radius: 999px;
  background: #edf3ff;
  color: #356fd4;
  font-size: 11px;
}

.report__ai-summary,
.report__ai-focus {
  margin: 6px 0;
  color: #323233;
  font-size: 13px;
  line-height: 1.7;
}

.report__ai-label {
  display: block;
  margin: 10px 0 4px;
  color: #969799;
  font-size: 11px;
}

.report__ai-list {
  margin: 0;
  padding-left: 18px;
  color: #646566;
  font-size: 12px;
  line-height: 1.8;
}

.report__ai-actions {
  margin-top: 4px;
}

.report__ai-buttons {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}

.report__button--ghost {
  background: #fff;
  color: #356fd4;
  border: 1px solid #b9d0f5;
}

.report__lesson-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 14px;
  margin-top: 6px;
}

@media (max-width: 640px) {
  .report__lesson-grid {
    grid-template-columns: 1fr;
  }
}

</style>
