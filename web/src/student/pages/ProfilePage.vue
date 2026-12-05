<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { showToast } from 'vant'
import {
  fetchMyPreferences,
  resetMyPreferences,
  saveMyPreferences,
  type ExplanationStyle,
  type StudentPreferences
} from '@/api/preferences'
import ProgressPanel from '@/student/components/ProgressPanel.vue'
import KnowledgeMap from '@/student/components/KnowledgeMap.vue'
import { listRecentTurns, type RecentTurn } from '@/stores/recentTurns'
import { fetchProgress, LEVEL_LABELS, type ProgressSummary } from '@/api/progress'
import { fetchSubmissions, type Submission } from '@/api/submissions'
import { toCsv, withBom } from '@/utils/csv'

const router = useRouter()
const recentTurn = ref<RecentTurn | null>(null)
const loading = ref(true)
const saving = ref(false)
const resetting = ref(false)
const savedAt = ref<string | null>(null)
const progress = ref<ProgressSummary | null>(null)
const submissions = ref<Submission[]>([])
const reportLoading = ref(false)
const reportError = ref('')
const form = reactive({
  explanationStyle: 'step_by_step' as ExplanationStyle,
  sessionMinutes: 15 as 15 | 30 | 45,
  learningGoal: ''
})

function applyPreferences(value: StudentPreferences): void {
  form.explanationStyle = value.explanationStyle
  form.sessionMinutes = value.sessionMinutes
  form.learningGoal = value.learningGoal
  savedAt.value = value.updatedAt
}

async function loadPreferences(): Promise<void> {
  loading.value = true
  const result = await fetchMyPreferences()
  if (result.ok && result.data) {
    applyPreferences(result.data)
  } else {
    showToast(result.error?.message ?? '偏好读取失败，请重试')
  }
  loading.value = false
}

async function savePreferences(): Promise<void> {
  saving.value = true
  const result = await saveMyPreferences({ ...form })
  if (result.ok && result.data) {
    applyPreferences(result.data)
    showToast('学习偏好已保存')
  } else {
    showToast(result.error?.message ?? '保存失败，请重试')
  }
  saving.value = false
}

async function resetPreferences(): Promise<void> {
  resetting.value = true
  const result = await resetMyPreferences()
  if (result.ok && result.data) {
    applyPreferences(result.data)
    showToast('已恢复默认偏好')
  } else {
    showToast(result.error?.message ?? '重置失败，请重试')
  }
  resetting.value = false
}

// 教师端没有独立入口页：这里给一个显式跳转，避免只能手输 URL。
function toTeacher(): void {
  void router.push({ path: '/login', query: { redirect: '/teacher/classes' } })
}

async function loadLearningRecord(turnId: string): Promise<void> {
  reportLoading.value = true
  reportError.value = ''
  const [progressResult, submissionResult] = await Promise.all([
    fetchProgress(turnId),
    fetchSubmissions(turnId)
  ])
  if (progressResult.ok && progressResult.data) {
    progress.value = progressResult.data
  } else {
    reportError.value = progressResult.error?.message ?? '学情证据读取失败'
  }
  if (submissionResult.ok && submissionResult.data) {
    submissions.value = submissionResult.data.items
  } else {
    reportError.value = submissionResult.error?.message ?? '提交记录读取失败'
  }
  reportLoading.value = false
}

function exportLearningRecord(): void {
  const turn = recentTurn.value
  if (turn === null || progress.value === null) {
    showToast('学习记录还没有加载完成')
    return
  }
  const rows: string[][] = [
    ['ScaffoldTutor 个人学习记录', ''],
    ['学习目标', turn.topic],
    ['回合 ID', turn.turnId],
    ['导出时间', new Date().toISOString()],
    ['讲解偏好', form.explanationStyle],
    ['单次学习时长（分钟）', String(form.sessionMinutes)],
    ['当前学习目标', form.learningGoal],
    [],
    ['知识点', '状态', '证据条数', '证据来源', '最近更新时间', '提示次数', '未通过次数', '提交数'],
    ...progress.value.nodes.map((node) => [
      node.title ?? node.nodeRef,
      LEVEL_LABELS[node.level],
      String(node.evidenceCount),
      node.sources.join('；'),
      node.updatedAt ?? '无记录',
      String(node.hintCount),
      String(node.failedCount),
      String(node.submissionCount)
    ]),
    [],
    ['提交时间', '知识点', '提交内容'],
    ...submissions.value.map((item) => [
      item.createdAt,
      item.nodeRef ?? '未关联知识点',
      item.content
    ])
  ]
  const blob = new Blob([withBom(toCsv(rows))], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `scaffoldtutor-learning-${turn.turnId}.csv`
  link.click()
  URL.revokeObjectURL(url)
}

onMounted(() => {
  recentTurn.value = listRecentTurns()[0] ?? null
  void loadPreferences()
  if (recentTurn.value !== null) {
    void loadLearningRecord(recentTurn.value.turnId)
  }
})
</script>

<template>
  <section class="page">
    <div class="page__intro">
      <h2 class="page__heading">我的</h2>
      <p class="page__desc">设置适合自己的学习节奏与讲解方式。偏好可随时修改或重置。</p>
    </div>
    <div class="card" v-if="!loading">
      <h3 class="card__title">讲解方式</h3>
      <van-radio-group v-model="form.explanationStyle" class="choice-list">
        <van-radio name="examples_first">先看例题</van-radio>
        <van-radio name="step_by_step">分步骤讲解</van-radio>
        <van-radio name="concise">简洁提示</van-radio>
      </van-radio-group>

      <h3 class="card__title">单次学习时长</h3>
      <van-radio-group v-model="form.sessionMinutes" direction="horizontal" class="choice-list">
        <van-radio :name="15">15 分钟</van-radio>
        <van-radio :name="30">30 分钟</van-radio>
        <van-radio :name="45">45 分钟</van-radio>
      </van-radio-group>

      <h3 class="card__title">当前学习目标</h3>
      <van-field
        v-model="form.learningGoal"
        type="textarea"
        rows="3"
        maxlength="500"
        show-word-limit
        placeholder="例如：掌握二次函数图像与性质"
      />
      <p class="card__hint">这些设置用于调整讲解形式和学习节奏，不用于推断能力或改变课程评价标准。</p>
      <p v-if="savedAt" class="card__hint">最近保存：{{ new Date(savedAt).toLocaleString() }}</p>
      <div class="button-row">
        <van-button type="primary" block round :loading="saving" @click="savePreferences">
          保存偏好
        </van-button>
        <van-button type="default" block round :loading="resetting" @click="resetPreferences">
          恢复默认
        </van-button>
      </div>
    </div>
    <van-loading v-else class="loading" vertical>读取学习偏好…</van-loading>
    <section class="card" v-if="recentTurn">
      <h3 class="card__title">最近一次学习画像</h3>
      <p class="card__hint">{{ recentTurn.topic }}</p>
      <p class="card__hint">展示范围：最近一次学习回合。画像仅由该回合的前测、步骤、提示和提交证据汇总。</p>
      <p v-if="reportLoading" class="card__hint">正在读取证据与提交记录…</p>
      <p v-else-if="reportError" class="card__hint">{{ reportError }}</p>
      <div v-else class="memory-summary">
        <h4 class="memory-summary__title">可查看的学习记忆</h4>
        <p class="card__hint">显式偏好：{{ form.explanationStyle }} · {{ form.sessionMinutes }} 分钟 · {{ form.learningGoal || '未填写目标' }}</p>
        <p class="card__hint">知识点证据：{{ progress?.total ?? 0 }} 项 · 学习提交：{{ submissions.length }} 条</p>
        <ul v-if="submissions.length > 0" class="memory-summary__list">
          <li v-for="item in submissions" :key="item.submissionId">
            {{ item.createdAt }} · {{ item.nodeRef ?? '未关联知识点' }} · {{ item.charCount }} 字
          </li>
        </ul>
        <p v-else class="card__hint">当前回合没有提交物记录。</p>
      </div>
      <ProgressPanel :turn-id="recentTurn.turnId" />
      <KnowledgeMap :turn-id="recentTurn.turnId" />
      <van-button
        type="primary"
        block
        round
        :disabled="reportLoading || progress === null"
        @click="exportLearningRecord"
      >
        导出个人学习 CSV
      </van-button>
      <van-button
        type="default"
        block
        round
        plain
        @click="router.push(`/stream/${encodeURIComponent(recentTurn?.turnId ?? '')}`)"
      >
        返回这次学习
      </van-button>
    </section>
    <section v-else class="card card--empty">
      <h3 class="card__title">学习画像</h3>
      <p class="card__hint">完成一次学习后，这里会显示最近回合的知识点状态和学习地图。</p>
    </section>
    <van-button type="default" block round plain class="teacher-link" @click="toTeacher">
      教师端入口
    </van-button>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  min-height: 100%;
  box-sizing: border-box;
  padding: 16px;
}
.page__heading {
  margin: 0 0 8px;
  font-size: 20px;
  color: #323233;
}
.page__desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: #969799;
}
.card {
  margin-top: 20px;
  padding: 16px;
  background: #fff;
  border-radius: 12px;
}
.card--empty {
  margin-top: 12px;
}
.card__title {
  margin: 16px 0 12px;
  font-size: 15px;
  color: #323233;
}
.card__title:first-child {
  margin-top: 0;
}
.choice-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 4px 0 12px;
}
.card__hint {
  margin: 10px 0;
  font-size: 12px;
  line-height: 1.6;
  color: #969799;
}
.button-row {
  display: grid;
  gap: 10px;
  margin-top: 16px;
}
.loading {
  margin: 48px auto;
}
.teacher-link {
  margin: 16px 0 24px;
}
.memory-summary {
  margin: 14px 0;
  padding: 12px;
  border-radius: 10px;
  background: #f7f8fa;
}
.memory-summary__title {
  margin: 0 0 8px;
  font-size: 14px;
  color: #323233;
}
.memory-summary__list {
  margin: 8px 0 0;
  padding-left: 18px;
  color: #646566;
  font-size: 12px;
  line-height: 1.7;
}
</style>
