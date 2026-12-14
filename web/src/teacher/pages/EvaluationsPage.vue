<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { showConfirmDialog } from 'vant'
import 'vant/es/dialog/style'
import { toastError, toastInfo, toastSuccess } from '@/utils/toast'
import { sleep } from '@/utils/timing'
import { formatDateTime, humanEvidenceLabel, humanText, nodeRefLabel, turnStatusLabel } from '@/utils/labels'
import { fetchClasses, type ClassSummary } from '@/api/classes'
import {
  confirmEvaluation,
  fetchEvaluations,
  fetchEvaluationsSummary,
  generateEvaluationDraft,
  rejectEvaluation,
  type BreakerSnapshot,
  type ClassEvaluationSummary,
  type EvaluationSummary
} from '@/api/evaluations'
import { fetchTeacherTurns, type TeacherTurn } from '@/api/planVersions'
import { toCsv, withBom } from '@/utils/csv'
import AppIcon from '@/shared/components/AppIcon.vue'
import EmptyArt from '@/shared/components/EmptyArt.vue'
import RippleLoader from '@/shared/components/RippleLoader.vue'
import CountUp from '@/shared/components/CountUp.vue'

type Status = 'loading' | 'ready' | 'error'
type Tab = 'draft' | 'confirmed' | 'invalidated' | 'all'

const status = ref<Status>('loading')
const errorMessage = ref('')
/** 刚确认/驳回的行：绿底强调或先淡出，让"这一行处理完了"可见。 */
const flashRowId = ref('')
const leavingRowId = ref('')

function flashRow(id: string): void {
  flashRowId.value = id
  window.setTimeout(() => {
    if (flashRowId.value === id) {
      flashRowId.value = ''
    }
  }, 900)
}

/**
 * 行级回执：当前页签（待确认）稍后会把这行过滤掉，所以先淡出 180ms 再刷新；
 * 其它页签行会留下，用绿底 600ms 强调一次。
 */
async function acknowledgeRow(id: string): Promise<void> {
  if (activeTab.value === 'draft') {
    leavingRowId.value = id
    await sleep(180)
    await loadEvaluations()
    leavingRowId.value = ''
    return
  }
  flashRow(id)
  await loadEvaluations()
}
const classes = ref<ClassSummary[]>([])
const classId = ref('')
const turns = ref<TeacherTurn[]>([])
const evaluations = ref<EvaluationSummary[]>([])
const breaker = ref<BreakerSnapshot | null>(null)
/** 班级维度汇总：三态计数 + 批改差异率（P1-4 跨回合）。 */
const summary = ref<ClassEvaluationSummary | null>(null)
const busy = ref('')
const activeTab = ref<Tab>('draft')
const keyword = ref('')

const reviewing = ref<EvaluationSummary | null>(null)
const rejectReason = ref('')
const draftScores = ref<Record<string, string>>({})
const draftComments = ref<Record<string, string>>({})
const draftFeedback = ref<Record<string, string>>({})

const drafts = computed(() =>
  evaluations.value.filter((item) => item.state === 'draft')
)
const confirmed = computed(() =>
  evaluations.value.filter((item) => item.state === 'confirmed')
)
const invalidated = computed(() =>
  evaluations.value.filter((item) => item.state === 'invalidated')
)
const invalidatedCount = computed(() => invalidated.value.length)
const breakerOpen = computed(() => breaker.value?.state === 'OPEN')

const turnMeta = computed(() => {
  const map: Record<string, TeacherTurn> = {}
  for (const turn of turns.value) {
    map[turn.turnId] = turn
  }
  return map
})

/** 批改时得一眼看出批的是谁的哪份作品，否则"一屏批改"名不副实。 */
function metaLine(turnId: string): string {
  const meta = turnMeta.value[turnId]
  return meta ? `${meta.studentName} · ${meta.topic}` : turnId
}

const stateLabel: Record<string, string> = {
  draft: 'AI 草稿',
  confirmed: '已确认',
  invalidated: '已作废'
}

const stateTone: Record<string, string> = {
  draft: 'tch-tag--orange',
  confirmed: 'tch-tag--green',
  invalidated: 'tch-tag--red'
}

const degradeReasonLabel: Record<string, string> = {
  breaker_open: '熔断开启：改走规则预批改',
  evidence_invalid: '证据引用被伪造：本份结论已作废，改走规则预批改',
  material_insufficient: '材料不足：该回合还没有执行图',
  breaker_unreadable: '熔断状态不可读：按降级处理'
}

function degradeReasonText(reason: string | null): string {
  return (reason && degradeReasonLabel[reason]) || '降级草稿'
}

/** B4：教师终审与 AI 起草分的差距，让"AI 准不准"变成看得见的数字。 */
function diffLine(item: EvaluationSummary): string {
  if (item.aiScore === null || item.score === null) return ''
  const delta = item.score - item.aiScore
  const size = Math.abs(delta)
  if (size === 0) return `AI 草稿 ${item.aiScore} 分，终审未改分`
  return `AI 草稿 ${item.aiScore} 分 → 终审 ${item.score} 分（${delta > 0 ? '上调' : '下调'} ${size}）`
}

function diffShort(item: EvaluationSummary): string {
  if (item.state !== 'confirmed' || item.aiScore === null || item.score === null) {
    return '—'
  }
  const delta = item.score - item.aiScore
  if (delta === 0) {
    return '未改分'
  }
  return `${delta > 0 ? '+' : ''}${delta}`
}

const tabItems = computed(() => [
  { key: 'draft' as const, label: '待确认', count: drafts.value.length },
  { key: 'confirmed' as const, label: '已确认', count: confirmed.value.length },
  { key: 'invalidated' as const, label: '已作废', count: invalidated.value.length },
  { key: 'all' as const, label: '全部', count: evaluations.value.length }
])

const filteredEvaluations = computed(() => {
  const source =
    activeTab.value === 'draft'
      ? drafts.value
      : activeTab.value === 'confirmed'
        ? confirmed.value
        : activeTab.value === 'invalidated'
          ? invalidated.value
          : evaluations.value
  const text = keyword.value.trim().toLowerCase()
  if (text === '') {
    return source
  }
  return source.filter((item) => metaLine(item.turnId).toLowerCase().includes(text))
})

/** 还没有评价记录的回合，才需要生成草稿。 */
const draftableTurns = computed(() =>
  turns.value.filter(
    (turn) => !evaluations.value.some((item) => item.turnId === turn.turnId)
  )
)

async function loadTurns(): Promise<void> {
  const result = await fetchTeacherTurns()
  turns.value = result.ok ? result.data ?? [] : []
}

async function loadEvaluations(): Promise<void> {
  const result = await fetchEvaluations({
    classId: classId.value || undefined,
    includeInvalidated: true
  })
  if (!result.ok) {
    errorMessage.value = result.error?.message ?? '评价列表加载失败'
    return
  }
  evaluations.value = result.data ?? []
  for (const item of evaluations.value) {
    if (draftScores.value[item.evaluationId] === undefined) {
      draftScores.value[item.evaluationId] =
        item.score === null ? '' : String(item.score)
    }
  }
  await loadSummary()
}

async function loadSummary(): Promise<void> {
  if (!classId.value) {
    summary.value = null
    return
  }
  const result = await fetchEvaluationsSummary(classId.value)
  summary.value = result.ok ? result.data ?? null : null
}

/** 差异率文案：没有已确认样本时明说"待积累"，不硬凑百分比。 */
function diffRateText(): string {
  const data = summary.value
  if (!data) return ''
  if (data.meanAbsDiff === null || data.hitRate === null) {
    return `已确认 ${data.confirmed} 份，暂无差异率样本`
  }
  return `平均差异 ${data.meanAbsDiff.toFixed(1)} 分 · 命中率 ${(data.hitRate * 100).toFixed(0)}%`
}

async function load(): Promise<void> {
  status.value = 'loading'
  errorMessage.value = ''
  const result = await fetchClasses()
  if (!result.ok) {
    status.value = 'error'
    errorMessage.value = result.error?.message ?? '班级加载失败'
    return
  }
  classes.value = result.data ?? []
  classId.value = classes.value[0]?.classId ?? ''
  status.value = 'ready'
  await Promise.all([loadTurns(), loadEvaluations()])
}

async function onGenerateDraft(turnId: string): Promise<void> {
  if (!classId.value) {
    toastInfo('请先选择班级')
    return
  }
  busy.value = turnId
  const result = await generateEvaluationDraft(turnId, {
    classId: classId.value
  })
  busy.value = ''
  if (!result.ok) {
    toastError(result.error?.message ?? '草稿生成失败')
    return
  }
  const outcome = result.data
  if (!outcome) {
    toastError('草稿生成失败')
    return
  }
  breaker.value = outcome.breaker
  if (outcome.invalidRefs.length > 0) {
    toastError(`草稿已作废：伪造证据 ${outcome.invalidRefs.join('、')}`)
  } else {
    toastSuccess('草稿已生成，请确认后发布')
  }
  await loadEvaluations()
}

function openReview(item: EvaluationSummary): void {
  reviewing.value = item
  rejectReason.value = ''
  if (draftScores.value[item.evaluationId] === undefined) {
    draftScores.value[item.evaluationId] =
      item.score === null ? '' : String(item.score)
  }
}

function closeReview(): void {
  reviewing.value = null
}

async function onConfirm(item: EvaluationSummary): Promise<void> {
  if (item.degraded) {
    // 降级稿是规则算出来的，不能和 AI 草稿共用同一个"确认"动作。
    try {
      await showConfirmDialog({
        title: '这是规则预批改稿',
        message:
          '降级稿未调用模型，分数需要你对照证据亲自判定；确认后学生立即可见。',
        confirmButtonText: '我已核对，发布'
      })
    } catch {
      return
    }
  }
  const rawScore = draftScores.value[item.evaluationId] ?? ''
  const score = Number(rawScore)
  if (!Number.isFinite(score) || score < 0 || score > 100) {
    toastInfo('评分需为 0–100 的整数')
    return
  }
  busy.value = item.evaluationId
  const comment = draftComments.value[item.evaluationId]
  const feedback = draftFeedback.value[item.evaluationId]
  const result = await confirmEvaluation(item.evaluationId, {
    score: Math.round(score),
    comment: comment ? comment : undefined,
    feedback: feedback ? feedback : undefined
  })
  busy.value = ''
  if (!result.ok) {
    toastError(result.error?.message ?? '确认失败')
    return
  }
  toastSuccess('已确认，学生现在可见')
  reviewing.value = null
  await acknowledgeRow(item.evaluationId)
}

/** 驳回草稿：教师的"不接受"本身就是熔断样本，所以必须给出理由。 */
async function onReject(item: EvaluationSummary): Promise<void> {
  const trimmed = rejectReason.value.trim()
  if (trimmed === '') {
    toastInfo('驳回理由不能为空')
    return
  }
  busy.value = item.evaluationId
  const result = await rejectEvaluation(item.evaluationId, trimmed)
  busy.value = ''
  if (!result.ok) {
    toastError(result.error?.message ?? '驳回失败')
    return
  }
  if (result.data) {
    breaker.value = result.data.breaker
  }
  toastSuccess('已驳回，本份草稿作废并计入熔断样本')
  reviewing.value = null
  await acknowledgeRow(item.evaluationId)
}

/** 工时/批改导出：只落库字段，不在前端编造工时。 */
function onExport(): void {
  if (evaluations.value.length === 0) {
    toastInfo('当前没有可导出的记录')
    return
  }
  const header = ['回合ID', '状态', '分数', '评语', '反馈', '证据编号', '确认时间']
  const rows = evaluations.value.map((item) => [
    item.turnId,
    stateLabel[item.state] ?? item.state,
    item.score === null ? '' : String(item.score),
    item.comment ?? '',
    item.feedback ?? '',
    item.evidenceRefs.join(' '),
    item.confirmedAt ?? ''
  ])
  // 引号转义、CRLF 与 BOM 由 utils/csv 统一负责（有 node 侧运行时验证）。
  const content = withBom(toCsv([header, ...rows]))
  const blob = new Blob([content], {
    type: 'text/csv;charset=utf-8'
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  const stamp = new Date().toISOString().slice(0, 10)
  link.download = `评价记录-${classId.value || '全部'}-${stamp}.csv`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
  toastSuccess('已导出本班批改记录')
}

function onClassChange(): void {
  void loadEvaluations()
}

function scoreOf(item: EvaluationSummary): string {
  if (item.aiScore !== null && item.state === 'draft') {
    return String(item.aiScore)
  }
  return item.score === null ? '—' : String(item.score)
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="tch-stack evaluations">
    <div class="tch-page-head">
      <div>
        <h2 class="tch-page-head__title">成果评价</h2>
        <p class="tch-page-head__desc">
          AI 只出草稿，教师确认后学生才可见；引用伪造证据会整份作废并触发班级熔断。
        </p>
      </div>
      <div class="tch-page-head__actions">
        <select v-model="classId" class="tch-select" @change="onClassChange">
          <option v-for="item in classes" :key="item.classId" :value="item.classId">
            {{ item.name }}
          </option>
        </select>
        <button class="tch-btn" type="button" :disabled="status === 'loading'" @click="load">
          刷新
        </button>
        <button class="tch-btn" type="button" @click="onExport">导出记录</button>
      </div>
    </div>

    <div v-if="breakerOpen" class="tch-alert tch-alert--danger">
      <AppIcon name="warning" class="tch-alert__icon" />
      <strong>证据熔断已开启</strong>
      失败 {{ breaker?.failureCount }} 次：AI 草稿暂停，降级为规则批改 + 人工终审，稍后自动半开试探。
      <span v-if="invalidatedCount > 0">本班已作废 {{ invalidatedCount }} 份草稿。</span>
    </div>

    <div v-if="status === 'loading'" class="evaluations__skeleton" aria-hidden="true">
      <p class="st-sr-only" role="status">正在加载评价…</p>
      <div class="evaluations__skeleton-summary">
        <span v-for="index in 4" :key="index" class="st-skeleton st-skeleton--block"></span>
      </div>
      <span v-for="index in 5" :key="`row-${index}`" class="st-skeleton st-skeleton--line"></span>
    </div>
    <section v-else-if="status === 'error'" class="tch-card tch-empty">
      <p class="tch-empty__title">加载失败</p>
      <p class="tch-empty__desc">{{ errorMessage }}</p>
      <button class="tch-btn tch-btn--primary" type="button" @click="load">重试</button>
    </section>

    <template v-else>
      <section v-if="summary" class="tch-card evaluations__summary">
        <div class="evaluations__summary-item">
          <span class="evaluations__summary-label">本班评价</span>
          <span class="evaluations__summary-value"><CountUp :value="summary.total" /></span>
        </div>
        <div class="evaluations__summary-item">
          <span class="evaluations__summary-label">待确认</span>
          <span class="evaluations__summary-value evaluations__summary-value--warning">
            <CountUp :value="summary.draft" />
          </span>
        </div>
        <div class="evaluations__summary-item">
          <span class="evaluations__summary-label">已确认</span>
          <span class="evaluations__summary-value"><CountUp :value="summary.confirmed" /></span>
        </div>
        <div class="evaluations__summary-item">
          <span class="evaluations__summary-label">作废 / 降级</span>
          <span class="evaluations__summary-value">
            <CountUp :value="summary.invalidated" /> / <CountUp :value="summary.degraded" />
          </span>
        </div>
        <div class="evaluations__summary-item evaluations__summary-item--grow">
          <span class="evaluations__summary-label">批改差异</span>
          <span class="evaluations__summary-value evaluations__summary-value--small">
            {{ diffRateText() || '暂无样本' }}
          </span>
        </div>
      </section>

      <section class="tch-card tch-card--flush">
        <div class="evaluations__toolbar">
          <div class="tch-tabs">
            <button
              v-for="tab in tabItems"
              :key="tab.key"
              class="tch-tab"
              :class="{ 'tch-tab--active': activeTab === tab.key }"
              type="button"
              @click="activeTab = tab.key"
            >
              {{ tab.label }}
              <span class="tch-tab__count">{{ tab.count }}</span>
            </button>
          </div>
          <input
            v-model="keyword"
            class="tch-input"
            type="text"
            placeholder="搜索学生或主题"
          />
        </div>

        <div v-if="filteredEvaluations.length === 0" class="tch-empty">
          <EmptyArt variant="evaluations" />
          <p class="tch-empty__title">这个页签下没有记录</p>
          <p class="tch-empty__desc">
            {{ activeTab === 'draft' ? '先在下方为回合生成 AI 草稿。' : '换个页签看看。' }}
          </p>
        </div>
        <div v-else class="tch-table-wrap">
          <table class="tch-table tch-table--stagger">
            <thead>
              <tr>
                <th>学生 · 主题</th>
                <th>AI 分</th>
                <th>终审分</th>
                <th>差异</th>
                <th>状态</th>
                <th>证据</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody :key="`${activeTab}-${keyword}`">
              <tr
                v-for="item in filteredEvaluations"
                :key="item.evaluationId"
                class="evaluations__row"
                :class="{
                  'tch-row--flash': flashRowId === item.evaluationId,
                  'tch-row--leaving': leavingRowId === item.evaluationId
                }"
                @click="openReview(item)"
              >
                <td>
                  <span class="tch-table__title">{{ metaLine(item.turnId) }}</span>
                  <span v-if="item.degraded" class="tch-tag tch-tag--red evaluations__inline-tag">
                    降级
                  </span>
                </td>
                <td>{{ scoreOf(item) }}</td>
                <td>{{ item.state === 'confirmed' && item.score !== null ? item.score : '—' }}</td>
                <td>{{ diffShort(item) }}</td>
                <td>
                  <span class="tch-tag" :class="stateTone[item.state]">
                    {{ stateLabel[item.state] ?? item.state }}
                  </span>
                </td>
                <td>{{ item.evidenceItems.length }}</td>
                <td>
                  <div class="tch-table__actions" @click.stop>
                    <button class="tch-btn tch-btn--text" type="button" @click="openReview(item)">
                      {{ item.state === 'draft' ? '审核' : '查看' }}
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="tch-card">
        <div class="tch-card__head">
          <h3 class="tch-card__title">待生成草稿的回合</h3>
          <span class="tch-card__extra">
            {{ draftableTurns.length }} 个回合还没有评价记录
          </span>
        </div>
        <div v-if="draftableTurns.length === 0" class="tch-empty">
          <p class="tch-empty__desc">当前班级的回合都已生成评价。</p>
        </div>
        <ul v-else class="evaluations__turns">
          <li v-for="turn in draftableTurns" :key="turn.turnId" class="evaluations__turn">
            <div class="tch-todo__main">
              <p class="tch-todo__title">{{ turn.studentName }} · {{ turn.topic }}</p>
              <p class="tch-todo__meta">
                {{ turnStatusLabel(turn.status) }} · v{{ turn.planVersion ?? '—' }}
              </p>
            </div>
            <button
              class="tch-btn tch-btn--primary tch-btn--sm"
              type="button"
              :disabled="busy === turn.turnId"
              @click="onGenerateDraft(turn.turnId)"
            >
              {{ busy === turn.turnId ? '生成中…' : '生成 AI 草稿' }}
            </button>
          </li>
        </ul>
      </section>
    </template>

    <Transition name="drawer-veil" :duration="{ enter: 180, leave: 160 }">
      <div v-if="reviewing" class="tch-mask" @click="closeReview"></div>
    </Transition>
    <Transition name="drawer-panel" :duration="{ enter: 280, leave: 200 }">
      <aside
        v-if="reviewing"
        class="tch-drawer evaluations__drawer"
        role="dialog"
        aria-modal="true"
      >
        <header class="tch-drawer__head">
          <div>
            <h3 class="tch-drawer__title">
              {{ reviewing.state === 'draft' ? '评价审核' : '评价详情' }}
            </h3>
            <p class="tch-card__extra">{{ metaLine(reviewing.turnId) }}</p>
          </div>
          <button class="tch-drawer__close" type="button" aria-label="关闭" @click="closeReview">
            <van-icon name="cross" />
          </button>
        </header>

        <div class="tch-drawer__body">
          <div class="evaluations__drawer-tags">
            <span class="tch-tag" :class="stateTone[reviewing.state]">
              {{ stateLabel[reviewing.state] ?? reviewing.state }}
            </span>
            <span v-if="reviewing.degraded" class="tch-tag tch-tag--red">降级</span>
            <span class="tch-tag tch-tag--gray">
              证据 {{ reviewing.evidenceItems.length }} 条
            </span>
          </div>

          <p v-if="reviewing.degraded" class="tch-alert tch-alert--danger">
            {{ degradeReasonText(reviewing.degradeReason) }}；评分留空，请对照证据人工终审。
          </p>

          <p v-if="diffLine(reviewing)" class="evaluations__diff">{{ diffLine(reviewing) }}</p>

          <div v-if="reviewing.comment" class="evaluations__block">
            <p class="evaluations__block-title">AI 评语</p>
            <p class="evaluations__block-text">{{ humanText(reviewing.comment) }}</p>
          </div>
          <div v-if="reviewing.feedback" class="evaluations__block">
            <p class="evaluations__block-title">AI 反馈</p>
            <p class="evaluations__block-text">{{ humanText(reviewing.feedback) }}</p>
          </div>

          <div v-if="reviewing.evidenceItems.length > 0" class="evaluations__block">
            <p class="evaluations__block-title">证据</p>
            <details
              v-for="(evidence, evidenceIndex) in reviewing.evidenceItems"
              :key="`${evidence.code}-${evidence.refId}`"
              class="evaluations__evidence"
            >
              <summary>证据 {{ evidenceIndex + 1 }} · {{ humanEvidenceLabel(evidence.label) }}</summary>
              <p class="evaluations__evidence-meta">
                {{ formatDateTime(evidence.occurredAt) }}
                <span v-if="evidence.nodeRef"> · {{ nodeRefLabel(evidence.nodeRef) }}</span>
              </p>
              <p v-if="evidence.content" class="evaluations__evidence-content">
                {{ evidence.content }}
              </p>
            </details>
            <p v-if="reviewing.pinMissing" class="evaluations__evidence-warning">
              这条历史评价没有保存稳定证据引用，无法安全还原当时的 E 编号。
            </p>
          </div>

          <template v-if="reviewing.state === 'draft'">
            <div class="evaluations__form">
              <label class="evaluations__field">
                <span>终审评分</span>
                <input
                  v-model="draftScores[reviewing.evaluationId]"
                  class="tch-input"
                  inputmode="numeric"
                  placeholder="0-100"
                />
              </label>
              <label class="evaluations__field">
                <span>评语</span>
                <input
                  v-model="draftComments[reviewing.evaluationId]"
                  class="tch-input"
                  placeholder="可选"
                />
              </label>
              <label class="evaluations__field">
                <span>反馈</span>
                <input
                  v-model="draftFeedback[reviewing.evaluationId]"
                  class="tch-input"
                  placeholder="可选：下一步建议"
                />
              </label>
              <label class="evaluations__field">
                <span>驳回理由（驳回时必填）</span>
                <textarea
                  v-model="rejectReason"
                  class="tch-textarea"
                  rows="2"
                  placeholder="写明驳回理由，会留在记录里并计入熔断样本"
                ></textarea>
              </label>
            </div>
          </template>
          <template v-else>
            <div class="evaluations__block">
              <p class="evaluations__block-title">终审评分</p>
              <p class="evaluations__block-text">
                {{ reviewing.score === null ? '—' : `${reviewing.score} 分` }}
              </p>
            </div>
            <p v-if="reviewing.invalidatedReason" class="evaluations__block-text">
              作废原因：{{ reviewing.invalidatedReason }}
            </p>
          </template>
        </div>

        <footer class="tch-drawer__foot">
          <template v-if="reviewing.state === 'draft'">
            <button
              class="tch-btn"
              type="button"
              :disabled="busy === reviewing.evaluationId"
              @click="onReject(reviewing)"
            >
              驳回
            </button>
            <button
              v-magnetic="6"
              class="tch-btn tch-btn--primary"
              type="button"
              :disabled="busy === reviewing.evaluationId"
              @click="onConfirm(reviewing)"
            >
              <RippleLoader v-if="busy === reviewing.evaluationId" />
              <AppIcon v-else name="shield" class="tch-btn__icon" />
              {{ busy === reviewing.evaluationId ? '提交中…' : '确认发布' }}
            </button>
          </template>
          <button v-else class="tch-btn" type="button" @click="closeReview">关闭</button>
        </footer>
      </aside>
    </Transition>
  </div>
</template>

<style scoped>
.evaluations__skeleton {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
  background: var(--st-bg-card);
  border: 1px solid var(--st-border-lighter);
  border-radius: var(--st-radius-teacher);
}
.evaluations__skeleton-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 6px;
}
.evaluations__skeleton-summary .st-skeleton {
  height: 56px;
  border-radius: 8px;
}
.tch-alert__icon {
  margin-right: 6px;
}
.evaluations__summary {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  align-items: center;
}
.evaluations__summary-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 96px;
}
.evaluations__summary-item--grow {
  flex: 1 1 auto;
}
.evaluations__summary-label {
  font-size: 12px;
  color: var(--st-text-secondary);
}
.evaluations__summary-value {
  font-size: 20px;
  font-weight: 600;
  color: var(--st-text-primary);
}
.evaluations__summary-value--warning {
  color: var(--st-warning);
}
.evaluations__summary-value--small {
  font-size: 13px;
  font-weight: 500;
  color: var(--st-text-regular);
}
.evaluations__toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 20px 0;
  border-bottom: 1px solid var(--st-border-light);
}
.evaluations__toolbar .tch-tabs {
  border-bottom: none;
}
.evaluations__toolbar .tch-input {
  width: 220px;
  margin-bottom: 8px;
}
.evaluations__row {
  cursor: pointer;
}
.evaluations__row:hover {
  background: var(--st-bg-page);
}
.evaluations__inline-tag {
  margin-left: 8px;
}
.evaluations__turns {
  display: flex;
  flex-direction: column;
  margin: 4px 0 0;
  padding: 0;
  list-style: none;
}
.evaluations__turn {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 0;
  border-bottom: 1px solid var(--st-border-lighter);
}
.evaluations__turn:last-child {
  border-bottom: none;
}
.evaluations__drawer {
  width: 480px;
  max-width: 100%;
}
.evaluations__drawer-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 4px;
}
.evaluations__diff {
  margin: 0;
  padding: 8px 12px;
  font-size: 12px;
  color: var(--st-text-regular);
  background: var(--st-bg-page);
  border-radius: 4px;
}
.evaluations__block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.evaluations__block-title {
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--st-text-secondary);
}
.evaluations__block-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--st-text-regular);
}
.evaluations__evidence {
  padding: 8px 10px;
  font-size: 12px;
  background: var(--st-bg-page);
  border-radius: 4px;
}
.evaluations__evidence summary {
  font-weight: 600;
  color: var(--st-text-primary);
  cursor: pointer;
}
.evaluations__evidence-meta {
  margin: 6px 0 0;
  color: var(--st-text-secondary);
}
.evaluations__evidence-content {
  max-height: 160px;
  margin: 6px 0 0;
  overflow-y: auto;
  line-height: 1.6;
  color: var(--st-text-regular);
  white-space: pre-wrap;
}
.evaluations__evidence-warning {
  margin: 0;
  font-size: 12px;
  color: var(--st-danger);
}
.evaluations__form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 4px;
  border-top: 1px solid var(--st-border-lighter);
}
.evaluations__field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--st-text-secondary);
}
</style>
