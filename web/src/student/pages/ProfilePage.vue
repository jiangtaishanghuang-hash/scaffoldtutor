<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { showConfirmDialog } from 'vant'
import 'vant/es/dialog/style'
import { toastError, toastInfo, toastSuccess } from '@/utils/toast'
import {
  analyzeMyLearningHabits,
  fetchMyPreferences,
  resetMyPreferences,
  saveMyPreferences,
  type ExplanationStyle,
  type HabitFactor,
  type StudentPreferences
} from '@/api/preferences'
import ProgressPanel from '@/student/components/ProgressPanel.vue'
import KnowledgeMap from '@/student/components/KnowledgeMap.vue'
import AchievementWall from '@/student/components/AchievementWall.vue'
import { listRecentTurns, type RecentTurn } from '@/stores/recentTurns'
import { useAuthStore } from '@/stores/auth'
import { fetchProgress, LEVEL_LABELS, type ProgressSummary } from '@/api/progress'
import { fetchSubmissions, type Submission } from '@/api/submissions'
import { toCsv, withBom } from '@/utils/csv'
import { isMotionOff, setMotionOff } from '@/utils/motionPref'
import CountUp from '@/shared/components/CountUp.vue'

const EXPLANATION_OPTIONS: { value: ExplanationStyle; label: string }[] = [
  { value: 'examples_first', label: '先看例题' },
  { value: 'step_by_step', label: '分步骤讲解' },
  { value: 'concise', label: '简洁提示' }
]

const SESSION_OPTIONS = [15, 30, 45] as const

const router = useRouter()
const auth = useAuthStore()
const recentTurn = ref<RecentTurn | null>(null)
const recentCount = ref(0)
const loading = ref(true)
const saving = ref(false)
const resetting = ref(false)
const analyzing = ref(false)
const habitSummary = ref('')
const savingBusy = computed(() => saving.value || resetting.value)
const savedAt = ref<string | null>(null)
const editorOpen = ref(false)
const snapshot = ref<{
  explanationStyle: ExplanationStyle
  sessionMinutes: 15 | 30 | 45
  learningGoal: string
  habitText: string
  habitFactors: HabitFactor[]
  motionOff: boolean
} | null>(null)
const progress = ref<ProgressSummary | null>(null)
const submissions = ref<Submission[]>([])
const reportLoading = ref(false)
const reportError = ref('')
const motionOff = ref(isMotionOff())

function chooseMotion(off: boolean): void {
  if (motionOff.value === off) {
    return
  }
  motionOff.value = off
  setMotionOff(off)
  toastInfo(off ? '界面动效已关闭' : '界面动效已开启')
}
const form = reactive({
  explanationStyle: 'step_by_step' as ExplanationStyle,
  sessionMinutes: 15 as 15 | 30 | 45,
  learningGoal: '',
  habitText: '',
  habitFactors: [] as HabitFactor[]
})

const displayName = computed(() => auth.principal?.displayName || '同学')
const className = computed(() => auth.principal?.className || '未加入班级')
const avatarText = computed(() => displayName.value.slice(0, 1))
const explanationLabel = computed(
  () =>
    EXPLANATION_OPTIONS.find((item) => item.value === form.explanationStyle)?.label ??
    form.explanationStyle
)

function applyPreferences(value: StudentPreferences): void {
  form.explanationStyle = value.explanationStyle
  form.sessionMinutes = value.sessionMinutes
  form.learningGoal = value.learningGoal
  form.habitText = value.habitText
  form.habitFactors = value.habitFactors
  habitSummary.value = value.habitFactors.map((item) => `${item.label}：${item.value}`).join('；')
  savedAt.value = value.updatedAt
}

async function loadPreferences(): Promise<void> {
  loading.value = true
  const result = await fetchMyPreferences()
  if (result.ok && result.data) {
    applyPreferences(result.data)
  } else {
    toastError(result.error?.message ?? '偏好读取失败，请重试')
  }
  loading.value = false
}

async function analyzeHabits(): Promise<void> {
  const text = form.habitText.trim()
  if (text.length < 10) {
    toastInfo('再多写几句，至少 10 个字，识别会更准')
    return
  }
  analyzing.value = true
  const result = await analyzeMyLearningHabits(text)
  if (result.ok && result.data) {
    form.habitFactors = result.data.factors
    habitSummary.value = result.data.summary
    toastSuccess('已识别学习习惯，可继续修改后保存')
  } else {
    toastError(result.error?.message ?? '识别失败，请稍后重试')
  }
  analyzing.value = false
}

function openEditor(): void {
  snapshot.value = {
    explanationStyle: form.explanationStyle,
    sessionMinutes: form.sessionMinutes,
    learningGoal: form.learningGoal,
    habitText: form.habitText,
    habitFactors: form.habitFactors.map((item) => ({ ...item, evidence: [...item.evidence] })),
    motionOff: motionOff.value
  }
  editorOpen.value = true
}

function cancelEditor(): void {
  if (snapshot.value) {
    form.explanationStyle = snapshot.value.explanationStyle
    form.sessionMinutes = snapshot.value.sessionMinutes
    form.learningGoal = snapshot.value.learningGoal
    form.habitText = snapshot.value.habitText
    form.habitFactors = snapshot.value.habitFactors
    if (motionOff.value !== snapshot.value.motionOff) {
      motionOff.value = snapshot.value.motionOff
      setMotionOff(snapshot.value.motionOff)
    }
  }
  editorOpen.value = false
  snapshot.value = null
}

async function savePreferences(): Promise<void> {
  saving.value = true
  const result = await saveMyPreferences({
    explanationStyle: form.explanationStyle,
    sessionMinutes: form.sessionMinutes,
    learningGoal: form.learningGoal,
    habitText: form.habitText,
    habitFactors: form.habitFactors
  })
  if (result.ok && result.data) {
    applyPreferences(result.data)
    editorOpen.value = false
    snapshot.value = null
    toastSuccess('学习偏好已保存')
  } else {
    toastError(result.error?.message ?? '保存失败，请重试')
  }
  saving.value = false
}

async function resetPreferences(): Promise<void> {
  resetting.value = true
  const result = await resetMyPreferences()
  if (result.ok && result.data) {
    applyPreferences(result.data)
    editorOpen.value = false
    snapshot.value = null
    toastSuccess('已恢复默认偏好')
  } else {
    toastError(result.error?.message ?? '重置失败，请重试')
  }
  resetting.value = false
}

// 教师端没有独立入口页：这里给一个显式跳转，避免只能手输 URL。
function toTeacher(): void {
  void router.push({ path: '/login', query: { redirect: '/teacher/workbench' } })
}

async function onLogout(): Promise<void> {
  try {
    await showConfirmDialog({
      title: '退出登录',
      message: '退出后需要重新输入账号口令，确定退出吗？',
      confirmButtonText: '退出',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  const result = await auth.logout()
  if (result.ok) {
    void router.replace('/login')
    return
  }
  toastError(result.error?.message ?? '退出失败，请稍后重试')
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
    toastInfo('学习记录还没有加载完成')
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
    ['学习习惯自述', form.habitText],
    ['识别因素', form.habitFactors.map((item) => `${item.label}=${item.value}`).join('；')],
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
  const turns = listRecentTurns()
  recentCount.value = turns.length
  recentTurn.value = turns[0] ?? null
  void loadPreferences()
  if (recentTurn.value !== null) {
    void loadLearningRecord(recentTurn.value.turnId)
  }
  if (auth.principal === null) {
    void auth.loadPrincipal()
  }
})
</script>

<template>
  <section class="st-page">
    <header class="st-hero-head st-hero-head--profile">
      <div class="st-topbar profile-topbar">
        <span class="st-topbar__title">我的</span>
        <button class="st-topbar__more" type="button" aria-label="教师端入口" @click="toTeacher">
          <van-icon name="manager-o" />
        </button>
      </div>

      <div class="profile-identity">
        <div class="st-avatar">{{ avatarText }}</div>
        <div class="profile-identity__body">
          <h1 class="profile-name">{{ displayName }}</h1>
          <p class="st-hero-head__meta">{{ className }}</p>
        </div>
      </div>

      <div class="st-stats profile-stats">
        <div class="st-stat">
          <span class="st-stat__value"><CountUp :value="recentCount" /></span>
          <span class="st-stat__label">学习回合</span>
        </div>
        <div class="st-stat">
          <span class="st-stat__value">{{ progress?.total ?? '—' }}</span>
          <span class="st-stat__label">知识点证据</span>
        </div>
        <div class="st-stat">
          <span class="st-stat__value"><CountUp :value="submissions.length" /></span>
          <span class="st-stat__label">学习提交</span>
        </div>
      </div>
    </header>

    <div class="st-sheet">
      <div class="st-content">
        <section v-reveal class="st-card profile-pref">
          <div class="st-card__head">
            <h2 class="st-card__title">学习偏好</h2>
            <button
              class="st-btn st-btn--ghost profile-pref__edit"
              type="button"
              :disabled="loading || savingBusy"
              @click="openEditor"
            >
              修改
            </button>
          </div>

          <p v-if="loading" class="st-loading">读取学习偏好…</p>
          <template v-else>
            <div class="profile-pref__summary">
              <div class="profile-pref__row">
                <span class="profile-pref__label">讲解方式</span>
                <strong class="profile-pref__value">{{ explanationLabel }}</strong>
                <span class="profile-pref__dot">·</span>
                <span class="profile-pref__muted">单次 {{ form.sessionMinutes }} 分钟</span>
              </div>
              <p class="profile-pref__goal">
                当前目标：{{ form.learningGoal || '还没有填写' }}
              </p>

              <div v-if="form.habitFactors.length > 0" class="profile-pref__factors">
                <div
                  v-for="factor in form.habitFactors"
                  :key="factor.key"
                  class="profile-pref__factor"
                >
                  <span>{{ factor.label }}</span>
                  <strong>{{ factor.value }}</strong>
                  <em>{{ Math.round(factor.confidence * 100) }}%</em>
                </div>
              </div>
              <p v-else class="st-hint">
                还没有识别结果。点“修改”回答一轮问题，系统会更新你的学习节奏与提示方式。
              </p>

              <p class="profile-pref__saved">
                {{ savedAt ? `最近保存 ${new Date(savedAt).toLocaleDateString()}` : '当前为默认设置' }}
              </p>
            </div>
          </template>
        </section>

        <div v-if="editorOpen" class="pref-editor" @click.self="cancelEditor">
          <div class="pref-editor__panel" role="dialog" aria-modal="true" aria-label="修改学习偏好">
            <div class="pref-editor__head">
              <div>
                <h3>修改学习偏好</h3>
                <p class="st-hint">用一轮新问题重新识别。保存后会覆盖当前偏好。</p>
              </div>
              <button class="pref-editor__close" type="button" aria-label="关闭" @click="cancelEditor">×</button>
            </div>

            <div class="pref-editor__body">
              <div class="profile-field">
                <span class="st-field__label">1. 你更习惯哪种讲解？</span>
                <div class="profile-chips">
                  <button
                    v-for="option in EXPLANATION_OPTIONS"
                    :key="option.value"
                    type="button"
                    class="profile-chip"
                    :class="{ 'profile-chip--active': form.explanationStyle === option.value }"
                    @click="form.explanationStyle = option.value"
                  >
                    {{ option.label }}
                  </button>
                </div>
              </div>

              <div class="profile-field">
                <span class="st-field__label">2. 一次能专注多久？</span>
                <div class="profile-chips">
                  <button
                    v-for="minutes in SESSION_OPTIONS"
                    :key="minutes"
                    type="button"
                    class="profile-chip"
                    :class="{ 'profile-chip--active': form.sessionMinutes === minutes }"
                    @click="form.sessionMinutes = minutes"
                  >
                    {{ minutes }} 分钟
                  </button>
                </div>
              </div>

              <div class="profile-field">
                <span class="st-field__label">界面动效</span>
                <div class="profile-chips">
                  <button
                    type="button"
                    class="profile-chip"
                    :class="{ 'profile-chip--active': !motionOff }"
                    @click="chooseMotion(false)"
                  >
                    开启
                  </button>
                  <button
                    type="button"
                    class="profile-chip"
                    :class="{ 'profile-chip--active': motionOff }"
                    @click="chooseMotion(true)"
                  >
                    关闭
                  </button>
                </div>
              </div>

              <label class="st-field">
                <span class="st-field__label">3. 这周最想解决什么？</span>
                <textarea
                  v-model="form.learningGoal"
                  class="st-textarea"
                  rows="3"
                  maxlength="500"
                  placeholder="例如：掌握二次函数图像与性质"
                ></textarea>
              </label>

              <div class="profile-field profile-habit">
                <span class="st-field__label">4. 最近一次学习，卡在哪里？</span>
                <textarea
                  v-model="form.habitText"
                  class="st-textarea"
                  rows="4"
                  maxlength="1000"
                  placeholder="例如：我看例题能看懂，但自己一动笔就卡；做题容易走神，最好 15 分钟一段；卡住时希望先给一点提示，不要直接给答案。"
                  @input="form.habitFactors = []"
                ></textarea>
                <div class="profile-habit__actions">
                  <span class="st-hint">只用于识别讲解节奏与提示方式，不做能力评价。</span>
                  <button
                    class="st-btn st-btn--ghost profile-habit__button"
                    type="button"
                    :disabled="analyzing"
                    @click="analyzeHabits"
                  >
                    {{ analyzing ? '识别中…' : '识别学习习惯' }}
                  </button>
                </div>
              </div>

              <div v-if="form.habitFactors.length > 0" class="profile-habit-result">
                <div class="profile-habit-result__head">
                  <span>本轮识别结果</span>
                  <span class="st-hint">{{ habitSummary }}</span>
                </div>
                <div class="profile-habit-grid">
                  <article
                    v-for="factor in form.habitFactors"
                    :key="factor.key"
                    class="profile-habit-card"
                  >
                    <span class="profile-habit-card__label">{{ factor.label }}</span>
                    <strong class="profile-habit-card__value">{{ factor.value }}</strong>
                    <span class="profile-habit-card__confidence">
                      置信度 {{ Math.round(factor.confidence * 100) }}%
                    </span>
                    <p v-if="factor.evidence.length > 0" class="profile-habit-card__evidence">
                      依据：{{ factor.evidence.join('、') }}
                    </p>
                    <p class="profile-habit-card__suggestion">{{ factor.suggestion }}</p>
                  </article>
                </div>
              </div>
            </div>

            <div class="pref-editor__foot">
              <button
                class="st-btn st-btn--ghost"
                type="button"
                :disabled="savingBusy"
                @click="resetPreferences"
              >
                恢复默认
              </button>
              <div class="pref-editor__actions">
                <button class="st-btn st-btn--ghost" type="button" :disabled="savingBusy" @click="cancelEditor">
                  取消
                </button>
                <button class="st-btn" type="button" :disabled="savingBusy" @click="savePreferences">
                  保存这一轮
                </button>
              </div>
            </div>
          </div>
        </div>

        <AchievementWall v-reveal="40" :turn-id="recentTurn?.turnId ?? ''" />

        <section v-if="recentTurn" v-reveal="80" class="st-card">
          <div class="st-card__head">
            <h2 class="st-card__title">最近一次学习画像</h2>
            <span class="st-card__extra">{{ recentTurn.learningMode === 'after_class' ? '课后' : '课上' }}</span>
          </div>
          <p class="profile-topic">{{ recentTurn.topic }}</p>
          <p class="st-hint">
            展示范围：最近一次学习回合。画像仅由该回合的前测、步骤、提示和提交证据汇总。
          </p>

          <p v-if="reportLoading" class="st-loading">正在读取证据与提交记录…</p>
          <p v-else-if="reportError" class="st-error-text">{{ reportError }}</p>

          <div class="profile-memory">
            <div class="profile-memory__item">
              <span class="profile-memory__value">{{ progress?.total ?? 0 }}</span>
              <span class="profile-memory__label">知识点证据</span>
            </div>
            <div class="profile-memory__item">
              <span class="profile-memory__value">{{ submissions.length }}</span>
              <span class="profile-memory__label">学习提交</span>
            </div>
            <div class="profile-memory__item">
              <span class="profile-memory__value">{{ form.sessionMinutes }}</span>
              <span class="profile-memory__label">分钟 / 次</span>
            </div>
          </div>
          <p class="st-hint">
            显式偏好：{{ explanationLabel }} · {{ form.learningGoal || '未填写目标' }}
          </p>

          <ul v-if="submissions.length > 0" class="profile-submissions">
            <li v-for="item in submissions" :key="item.submissionId">
              <span>{{ item.nodeRef ?? '未关联知识点' }}</span>
              <span class="profile-submissions__meta">{{ item.createdAt.slice(5, 16).replace('T', ' ') }} · {{ item.charCount }} 字</span>
            </li>
          </ul>
          <p v-else class="st-hint">当前回合没有提交物记录。</p>

          <ProgressPanel :turn-id="recentTurn.turnId" />
          <KnowledgeMap :turn-id="recentTurn.turnId" />

          <div class="profile-record-actions">
            <button
              class="st-btn st-btn--ghost"
              type="button"
              :disabled="reportLoading || progress === null"
              @click="exportLearningRecord"
            >
              导出学习 CSV
            </button>
            <button
              class="st-btn"
              type="button"
              @click="router.push(`/stream/${encodeURIComponent(recentTurn?.turnId ?? '')}`)"
            >
              返回这次学习
            </button>
          </div>
        </section>

        <section v-else class="st-card st-empty">
          <van-icon name="chart-trending-o" class="profile-empty__icon" />
          <p class="st-empty__title">还没有学习画像</p>
          <p class="st-empty__desc">
            完成一次学习后，这里会显示最近回合的知识点状态、提交记录和学习地图。
          </p>
        </section>

        <section class="st-card profile-links">
          <button class="profile-link" type="button" @click="toTeacher">
            <span class="profile-link__label">教师端入口</span>
            <span class="profile-link__value">仅限教师账号</span>
            <van-icon name="arrow" class="st-row__arrow" />
          </button>
          <button class="profile-link profile-link--danger" type="button" @click="onLogout">
            <span class="profile-link__label">退出登录</span>
            <van-icon name="arrow" class="st-row__arrow" />
          </button>
        </section>

        <p class="st-footnote">ScaffoldTutor · 偏好与画像仅用于当前学习回合。</p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.profile-topbar .st-topbar__title {
  text-align: left;
  padding-left: 4px;
  font-size: 14px;
  font-weight: 500;
  color: rgba(255, 255, 255, 0.86);
}
.profile-topbar .st-topbar__more {
  color: #fff;
}
.profile-identity {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 8px 12px 0;
}
.profile-identity__body {
  min-width: 0;
}
.profile-name {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  color: #fff;
}
.profile-stats {
  margin-top: 18px;
  padding: 0 4px;
  color: #fff;
}
.profile-field {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 14px;
}
.profile-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.profile-chip {
  height: 34px;
  padding: 0 14px;
  border: 1px solid var(--st-border-light);
  border-radius: 10px;
  background: #fff;
  color: var(--st-text-regular);
  font-family: inherit;
  font-size: 13px;
  cursor: pointer;
}
.profile-chip--active {
  border-color: var(--st-primary);
  background: var(--st-primary-light);
  color: var(--st-primary);
  font-weight: 500;
}
.profile-topic {
  margin: 0 0 4px;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--st-text-primary);
}
.profile-memory {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin: 12px 0;
  padding: 14px 8px;
  border-radius: 12px;
  background: var(--st-bg-page);
}
.profile-memory__item {
  text-align: center;
}
.profile-memory__value {
  display: block;
  font-size: 20px;
  font-weight: 700;
  color: var(--st-text-primary);
  font-variant-numeric: tabular-nums;
}
.profile-memory__label {
  display: block;
  margin-top: 2px;
  font-size: 11px;
  color: var(--st-text-secondary);
}
.profile-submissions {
  margin: 8px 0;
  padding: 0;
  list-style: none;
}
.profile-submissions li {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--st-border-lighter);
  font-size: 13px;
  color: var(--st-text-regular);
}
.profile-submissions li:last-child {
  border-bottom: none;
}
.profile-submissions__meta {
  flex: none;
  font-size: 11px;
  color: var(--st-text-secondary);
}
.profile-record-actions {
  display: grid;
  gap: 10px;
  margin-top: 8px;
}
.profile-empty__icon {
  font-size: 28px;
  color: var(--st-text-placeholder);
}
.profile-links {
  padding: 0 16px;
}
.profile-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  padding: 15px 0;
  border: none;
  border-bottom: 1px solid var(--st-border-lighter);
  background: transparent;
  color: var(--st-text-primary);
  font-family: inherit;
  font-size: 14px;
  text-align: left;
  cursor: pointer;
}
.profile-link:last-child {
  border-bottom: none;
}
.profile-link__label {
  flex: none;
  font-weight: 500;
}
.profile-link__value {
  flex: 1;
  text-align: right;
  color: var(--st-text-secondary);
  font-size: 12px;
}
.profile-link--danger .profile-link__label {
  color: var(--st-danger);
}

.profile-habit__actions {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-top: 8px;
}
.profile-habit__actions .st-hint {
  flex: 1;
}
.profile-habit__button {
  flex: none;
  width: auto;
  min-width: 116px;
  padding: 8px 12px;
  font-size: 12px;
}
.profile-habit-result {
  margin: 4px 0 14px;
  padding: 12px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 14px;
  background: var(--st-bg-page);
}
.profile-habit-result__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.profile-habit-result__head .st-hint {
  font-weight: 400;
  text-align: right;
}
.profile-habit-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.profile-habit-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px;
  border-radius: 10px;
  background: var(--st-bg-card);
}
.profile-habit-card__label {
  font-size: 11px;
  color: var(--st-text-secondary);
}
.profile-habit-card__value {
  font-size: 15px;
  color: var(--st-text-primary);
}
.profile-habit-card__confidence {
  font-size: 10px;
  color: var(--st-primary);
}
.profile-habit-card__evidence,
.profile-habit-card__suggestion {
  margin: 2px 0 0;
  font-size: 10px;
  line-height: 1.5;
  color: var(--st-text-secondary);
}
.profile-habit-card__suggestion {
  color: var(--st-text-regular);
}
@media (max-width: 380px) {
  .profile-habit-grid {
    grid-template-columns: 1fr;
  }
  .profile-habit__actions {
    flex-direction: column;
  }
  .profile-habit__button {
    width: 100%;
  }
}

.profile-pref__edit {
  flex: none;
  width: auto;
  min-width: 64px;
  padding: 6px 12px;
  font-size: 12px;
}
.profile-pref__summary {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.profile-pref__row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px;
}
.profile-pref__label {
  font-size: 12px;
  color: var(--st-text-secondary);
}
.profile-pref__value {
  font-size: 15px;
  color: var(--st-text-primary);
}
.profile-pref__dot {
  color: var(--st-text-placeholder);
}
.profile-pref__muted {
  font-size: 12px;
  color: var(--st-text-secondary);
}
.profile-pref__goal {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--st-text-regular);
}
.profile-pref__factors {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  margin-top: 2px;
}
.profile-pref__factor {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--st-bg-page);
}
.profile-pref__factor span {
  flex: none;
  font-size: 11px;
  color: var(--st-text-secondary);
}
.profile-pref__factor strong {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--st-text-primary);
}
.profile-pref__factor em {
  flex: none;
  font-size: 10px;
  font-style: normal;
  color: var(--st-primary);
}
.profile-pref__saved {
  margin: 2px 0 0;
  font-size: 11px;
  color: var(--st-text-placeholder);
}

.pref-editor {
  position: fixed;
  inset: 0;
  z-index: 3000;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: rgba(15, 23, 42, 0.42);
  padding: 0;
}
.pref-editor__panel {
  display: flex;
  flex-direction: column;
  width: min(560px, 100%);
  max-height: 90vh;
  border-radius: 20px 20px 0 0;
  background: var(--st-bg-card);
  box-shadow: 0 -8px 40px rgba(15, 23, 42, 0.18);
  overflow: hidden;
}
.pref-editor__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 12px;
  border-bottom: 1px solid var(--st-border-lighter);
}
.pref-editor__head h3 {
  margin: 0 0 4px;
  font-size: 17px;
}
.pref-editor__head .st-hint {
  margin: 0;
  font-size: 11px;
}
.pref-editor__close {
  flex: none;
  width: 32px;
  height: 32px;
  border: none;
  border-radius: 50%;
  background: var(--st-bg-page);
  color: var(--st-text-secondary);
  font-size: 22px;
  line-height: 1;
  cursor: pointer;
}
.pref-editor__body {
  flex: 1;
  overflow-y: auto;
  padding: 16px 20px 8px;
}
.pref-editor__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 20px calc(12px + env(safe-area-inset-bottom));
  border-top: 1px solid var(--st-border-lighter);
  background: var(--st-bg-card);
}
.pref-editor__actions {
  display: flex;
  gap: 8px;
}
.pref-editor__actions .st-btn {
  width: auto;
  min-width: 84px;
  padding: 9px 14px;
  font-size: 13px;
}
.pref-editor__foot > .st-btn {
  width: auto;
  padding: 9px 10px;
  font-size: 12px;
}
@media (min-width: 640px) {
  .pref-editor {
    align-items: center;
    padding: 24px;
  }
  .pref-editor__panel {
    border-radius: 20px;
    max-height: 84vh;
  }
}
@media (max-width: 380px) {
  .profile-pref__factors {
    grid-template-columns: 1fr;
  }
  .pref-editor__foot {
    align-items: stretch;
    flex-direction: column;
  }
  .pref-editor__actions {
    justify-content: flex-end;
  }
}
</style>
