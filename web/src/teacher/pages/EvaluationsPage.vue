<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { showConfirmDialog, showToast } from 'vant'
import 'vant/es/toast/style'
import 'vant/es/dialog/style'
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

type Status = 'loading' | 'ready' | 'error'

const status = ref<Status>('loading')
const errorMessage = ref('')
const classes = ref<ClassSummary[]>([])
const classId = ref('')
const turns = ref<TeacherTurn[]>([])
const evaluations = ref<EvaluationSummary[]>([])
const breaker = ref<BreakerSnapshot | null>(null)
/** 班级维度汇总：三态计数 + 批改差异率（P1-4 跨回合）。 */
const summary = ref<ClassEvaluationSummary | null>(null)
const busy = ref('')
const draftScores = ref<Record<string, string>>({})
const draftComments = ref<Record<string, string>>({})
const draftFeedback = ref<Record<string, string>>({})

const drafts = computed(() =>
  evaluations.value.filter((item) => item.state === 'draft')
)
const confirmed = computed(() =>
  evaluations.value.filter((item) => item.state === 'confirmed')
)
const invalidatedCount = computed(
  () => evaluations.value.filter((item) => item.state === 'invalidated').length
)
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
  invalidated: '已熔断作废'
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
    showToast('请先选择班级')
    return
  }
  busy.value = turnId
  const result = await generateEvaluationDraft(turnId, {
    classId: classId.value
  })
  busy.value = ''
  if (!result.ok) {
    showToast(result.error?.message ?? '草稿生成失败')
    return
  }
  const outcome = result.data
  if (!outcome) {
    showToast('草稿生成失败')
    return
  }
  breaker.value = outcome.breaker
  if (outcome.invalidRefs.length > 0) {
    showToast(`草稿已作废：伪造证据 ${outcome.invalidRefs.join('、')}`)
  } else {
    showToast('草稿已生成，请确认后发布')
  }
  await loadEvaluations()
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
    showToast('评分需为 0–100 的整数')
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
    showToast(result.error?.message ?? '确认失败')
    return
  }
  showToast('已确认，学生现在可见')
  await loadEvaluations()
}

/** 驳回草稿：教师的"不接受"本身就是熔断样本，所以必须给出理由。 */
async function onReject(item: EvaluationSummary): Promise<void> {
  const reason = window.prompt('请写明驳回理由（会留在记录里，并计入熔断样本）')
  if (reason === null) {
    return
  }
  const trimmed = reason.trim()
  if (trimmed === '') {
    showToast('驳回理由不能为空')
    return
  }
  busy.value = item.evaluationId
  const result = await rejectEvaluation(item.evaluationId, trimmed)
  busy.value = ''
  if (!result.ok) {
    showToast(result.error?.message ?? '驳回失败')
    return
  }
  if (result.data) {
    breaker.value = result.data.breaker
  }
  showToast('已驳回，本份草稿作废并计入熔断样本')
  await loadEvaluations()
}

/** 工时/批改导出：只落库字段，不在前端编造工时。 */
function onExport(): void {
  if (evaluations.value.length === 0) {
    showToast('当前没有可导出的记录')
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
  showToast('已导出本班批改记录')
}

function onClassChange(): void {
  void loadEvaluations()
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="evaluations">
    <header class="evaluations__head">
      <div>
        <h2 class="evaluations__title">成果评价</h2>
        <p class="evaluations__desc">
          AI 只出草稿，教师确认后学生才可见；引用伪造证据会整份作废并触发班级熔断。
        </p>
      </div>
      <div class="evaluations__actions">
        <select v-model="classId" class="evaluations__select" @change="onClassChange">
          <option v-for="item in classes" :key="item.classId" :value="item.classId">
            {{ item.name }}
          </option>
        </select>
        <van-button size="small" :loading="status === 'loading'" @click="load">
          刷新
        </van-button>
        <van-button size="small" @click="onExport">导出记录</van-button>
      </div>
    </header>

    <div v-if="summary" class="evaluations__summary">
      本班共 {{ summary.total }} 份 · 待确认 {{ summary.draft }} · 已确认
      {{ summary.confirmed }} · 作废 {{ summary.invalidated }} · 降级
      {{ summary.degraded }}
      <span v-if="diffRateText()" class="evaluations__summary-diff">
        {{ diffRateText() }}
      </span>
    </div>

    <div v-if="breakerOpen" class="evaluations__breaker">
      证据熔断已开启（失败 {{ breaker?.failureCount }} 次）：AI 草稿暂停，
      降级为规则批改 + 人工终审，稍后自动半开试探。
      <span v-if="invalidatedCount > 0">
        本班已作废 {{ invalidatedCount }} 份草稿。
      </span>
    </div>

    <div v-if="status === 'loading'" class="evaluations__state">正在加载…</div>
    <div v-else-if="status === 'error'" class="evaluations__state">
      <p>{{ errorMessage }}</p>
      <van-button type="primary" round @click="load">重试</van-button>
    </div>

    <template v-else>
      <section class="evaluations__panel">
        <h3 class="evaluations__panel-title">待生成草稿的回合</h3>
        <p v-if="turns.length === 0" class="evaluations__empty">暂无回合</p>
        <ul v-else class="evaluations__turns">
          <li v-for="turn in turns" :key="turn.turnId" class="evaluations__turn">
            <div class="evaluations__turn-body">
              <span class="evaluations__turn-topic">{{ turn.topic }}</span>
              <span class="evaluations__turn-meta">
                {{ turn.studentName }} · {{ turn.status }}
              </span>
            </div>
            <van-button
              size="small"
              type="primary"
              :loading="busy === turn.turnId"
              @click="onGenerateDraft(turn.turnId)"
            >
              生成 AI 草稿
            </van-button>
          </li>
        </ul>
      </section>

      <section class="evaluations__panel">
        <h3 class="evaluations__panel-title">
          AI 草稿（{{ drafts.length }}）待教师确认
        </h3>
        <p v-if="drafts.length === 0" class="evaluations__empty">暂无待确认草稿</p>
        <ul v-else class="evaluations__cards">
          <li v-for="item in drafts" :key="item.evaluationId" class="evaluations__card">
            <div class="evaluations__card-head">
              <span class="evaluations__badge">{{ stateLabel[item.state] }}</span>
              <span
                v-if="item.degraded"
                class="evaluations__badge evaluations__badge--degraded"
              >
                降级
              </span>
              <span class="evaluations__who">{{ metaLine(item.turnId) }}</span>
              <span class="evaluations__refs">
                证据：{{ item.evidenceRefs.join('、') || '无（待人工补充）' }}
              </span>
            </div>
            <div v-if="item.evidenceItems.length > 0 || item.pinMissing" class="evaluations__evidence">
              <details
                v-for="evidence in item.evidenceItems"
                :key="`${evidence.code}-${evidence.refId}`"
                class="evaluations__evidence-item"
              >
                <summary>{{ evidence.code }} · {{ evidence.label }}</summary>
                <p class="evaluations__evidence-meta">
                  {{ evidence.occurredAt }}<span v-if="evidence.nodeRef"> · {{ evidence.nodeRef }}</span>
                </p>
                <p v-if="evidence.content" class="evaluations__evidence-content">
                  {{ evidence.content }}
                </p>
              </details>
              <p v-if="item.pinMissing" class="evaluations__evidence-warning">
                这条历史评价没有保存稳定证据引用，无法安全还原当时的 E 编号。
              </p>
            </div>
            <p v-if="item.degraded" class="evaluations__degraded">
              {{ degradeReasonText(item.degradeReason) }}；评分留空，请对照证据人工终审。
            </p>
            <p class="evaluations__text">{{ item.comment || '（规则预批改未调用模型）' }}</p>
            <p class="evaluations__hint">{{ item.feedback }}</p>
            <div class="evaluations__form">
              <label class="evaluations__field">
                评分
                <input
                  v-model="draftScores[item.evaluationId]"
                  class="evaluations__input evaluations__input--score"
                  inputmode="numeric"
                  placeholder="0-100"
                />
              </label>
              <label class="evaluations__field evaluations__field--grow">
                评语
                <input
                  v-model="draftComments[item.evaluationId]"
                  class="evaluations__input"
                  placeholder="可选"
                />
              </label>
              <label class="evaluations__field evaluations__field--grow">
                反馈
                <input
                  v-model="draftFeedback[item.evaluationId]"
                  class="evaluations__input"
                  placeholder="可选：下一步建议"
                />
              </label>
              <van-button
                size="small"
                type="primary"
                :loading="busy === item.evaluationId"
                @click="onConfirm(item)"
              >
                确认发布
              </van-button>
              <van-button
                size="small"
                plain
                :loading="busy === item.evaluationId"
                @click="onReject(item)"
              >
                驳回
              </van-button>
            </div>
          </li>
        </ul>
      </section>

      <section class="evaluations__panel">
        <h3 class="evaluations__panel-title">已确认（{{ confirmed.length }}）</h3>
        <p v-if="confirmed.length === 0" class="evaluations__empty">暂无</p>
        <ul v-else class="evaluations__cards">
          <li v-for="item in confirmed" :key="item.evaluationId" class="evaluations__card">
            <div class="evaluations__card-head">
              <span class="evaluations__badge evaluations__badge--ok">已确认</span>
              <span class="evaluations__who">{{ metaLine(item.turnId) }}</span>
              <span class="evaluations__score">{{ item.score }} 分</span>
            </div>
            <p v-if="diffLine(item)" class="evaluations__diff">{{ diffLine(item) }}</p>
            <div v-if="item.evidenceItems.length > 0 || item.pinMissing" class="evaluations__evidence">
              <details
                v-for="evidence in item.evidenceItems"
                :key="`${evidence.code}-${evidence.refId}`"
                class="evaluations__evidence-item"
              >
                <summary>{{ evidence.code }} · {{ evidence.label }}</summary>
                <p class="evaluations__evidence-meta">
                  {{ evidence.occurredAt }}<span v-if="evidence.nodeRef"> · {{ evidence.nodeRef }}</span>
                </p>
                <p v-if="evidence.content" class="evaluations__evidence-content">
                  {{ evidence.content }}
                </p>
              </details>
              <p v-if="item.pinMissing" class="evaluations__evidence-warning">
                这条历史评价没有保存稳定证据引用，无法安全还原当时的 E 编号。
              </p>
            </div>
            <p class="evaluations__text">{{ item.comment }}</p>
            <p v-if="item.feedback" class="evaluations__hint">{{ item.feedback }}</p>
          </li>
        </ul>
      </section>

      <p v-if="invalidatedCount > 0" class="evaluations__footnote">
        {{ invalidatedCount }} 份草稿因伪造证据被作废（不计入教师列表，可统计）。
      </p>
    </template>
  </section>
</template>

<style scoped>
.evaluations {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.evaluations__head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
}
.evaluations__title {
  margin: 0 0 4px;
  font-size: 18px;
  color: #323233;
}
.evaluations__desc {
  margin: 0;
  max-width: 640px;
  font-size: 13px;
  line-height: 1.6;
  color: #969799;
}
.evaluations__actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
.evaluations__select {
  padding: 4px 8px;
  font: inherit;
  font-size: 13px;
  border: 1px solid #dcdee0;
  border-radius: 6px;
}
.evaluations__summary {
  padding: 10px 14px;
  font-size: 13px;
  line-height: 1.6;
  color: #323233;
  background: #f7f8fa;
  border-radius: 8px;
}
.evaluations__summary-diff {
  margin-left: 8px;
  color: var(--st-brand);
}
.evaluations__evidence {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px;
  border-radius: 8px;
  background: #f7f8fa;
}
.evaluations__evidence-item {
  font-size: 12px;
  line-height: 1.5;
  color: #323233;
}
.evaluations__evidence-item summary {
  cursor: pointer;
  font-weight: 600;
}
.evaluations__evidence-meta,
.evaluations__evidence-content,
.evaluations__evidence-warning {
  margin: 4px 0 0;
  color: #646566;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.evaluations__evidence-warning {
  color: #b26a00;
}
.evaluations__breaker {
  padding: 12px 14px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--st-warn);
  background: var(--st-warn-soft);
  border: 1px solid var(--st-warn-border);
  border-left: 4px solid var(--st-danger);
  border-radius: 8px;
}
.evaluations__state {
  padding: 24px;
  font-size: 14px;
  color: #969799;
}
.evaluations__panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.evaluations__panel-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #323233;
}
.evaluations__empty {
  margin: 0;
  font-size: 13px;
  color: #969799;
}
.evaluations__turns,
.evaluations__cards {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.evaluations__turn {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  background: #fff;
  border: 1px solid #ebedf0;
  border-radius: 8px;
}
.evaluations__turn-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.evaluations__turn-topic {
  font-size: 14px;
  color: #323233;
}
.evaluations__turn-meta {
  font-size: 12px;
  color: #969799;
}
.evaluations__card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px;
  background: #fff;
  border: 1px solid #ebedf0;
  border-radius: 8px;
}
.evaluations__card-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.evaluations__badge {
  padding: 2px 8px;
  font-size: 12px;
  color: var(--st-brand);
  background: var(--st-brand-soft);
  border-radius: 10px;
}
.evaluations__badge--ok {
  color: var(--st-ok);
  background: var(--st-ok-soft);
}
.evaluations__badge--degraded {
  color: var(--st-warn);
  background: var(--st-warn-soft);
  border: 1px solid var(--st-warn-border);
}
.evaluations__degraded {
  margin: 0 0 6px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--st-warn);
}
.evaluations__diff {
  margin: 0 0 6px;
  font-size: 12px;
  color: #646566;
}
.evaluations__score {
  font-size: 13px;
  font-weight: 600;
  color: #323233;
}
.evaluations__refs {
  font-size: 12px;
  color: #646566;
}
.evaluations__who {
  flex: 1;
  overflow: hidden;
  font-size: 12px;
  color: #323233;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.evaluations__text {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: #323233;
}
.evaluations__hint {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: #969799;
}
.evaluations__form {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: flex-end;
}
.evaluations__field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: #646566;
}
.evaluations__field--grow {
  flex: 1 1 200px;
}
.evaluations__input {
  padding: 6px 8px;
  font: inherit;
  font-size: 13px;
  border: 1px solid #dcdee0;
  border-radius: 6px;
}
.evaluations__input--score {
  width: 80px;
}
.evaluations__footnote {
  margin: 0;
  font-size: 12px;
  color: #969799;
}
</style>
