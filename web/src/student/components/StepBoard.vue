<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import {
  completeTurnStep,
  fetchTurnSteps,
  startTurnStep,
  type TurnStep
} from '@/api/steps'
import { generatePlan, rejectPlan } from '@/api/planVersions'
import { listRecentTurns } from '@/stores/recentTurns'

const props = defineProps<{ turnId: string }>()

const steps = ref<TurnStep[]>([])
const turnStatus = ref('')
const planVersion = ref<number | null>(null)
const loading = ref(false)
const busy = ref(false)
const rejecting = ref(false)
const generating = ref(false)
const goal = ref('')
const generateNotice = ref('')
const message = ref('')

const STATUS_LABELS: Record<string, string> = {
  PENDING: '待开始',
  RUNNING: '进行中',
  DONE: '已完成'
}

const ACTIVE_TURN_STATUSES = new Set(['READY', 'RUNNING'])

const current = computed<TurnStep | null>(() => {
  return (
    steps.value.find((step) => step.status === 'RUNNING') ??
    steps.value.find((step) => step.status === 'PENDING') ??
    null
  )
})

const canAct = computed(() => {
  return (
    current.value !== null &&
    ACTIVE_TURN_STATUSES.has(turnStatus.value) &&
    !busy.value
  )
})

const actionLabel = computed(() =>
  current.value?.status === 'RUNNING' ? '完成本步' : '开始本步'
)

const canReject = computed(
  () => turnStatus.value === 'PENDING_GATE' && !rejecting.value
)

/** 还没落过任何版本、回合又停在草稿：这时才需要"生成计划"。 */
const needsPlan = computed(
  () => planVersion.value === null && turnStatus.value === 'DRAFT' && !loading.value
)

async function onGenerate(): Promise<void> {
  if (generating.value) {
    return
  }
  const trimmed = goal.value.trim()
  if (trimmed === '') {
    showToast('先写下这次想学什么')
    return
  }
  generating.value = true
  generateNotice.value = ''
  const result = await generatePlan(props.turnId, trimmed)
  generating.value = false
  if (!result.ok) {
    if (result.error?.code === 'MODEL_UNAVAILABLE') {
      // 这一码不是"系统坏了"，是"还没配模型"：给配置指引，别弹红字报错。
      generateNotice.value =
        '未配置模型：生成计划需要 PLAN_MODEL_BASE_URL 与 PLAN_MODEL_API_KEY。配置后点"生成计划"重试；也可以等教师导入计划。'
      return
    }
    if (result.error?.code === 'PLAN_WHITELIST_MISSING') {
      generateNotice.value =
        '课程白名单未配置：这门课允许引用哪些知识点还没定义。请教师设置 PLAN_NODE_WHITELIST（逗号分隔）后再生成。'
      return
    }
    showToast(result.error?.message ?? '生成失败，请稍后重试')
    return
  }
  showToast(
    `计划已生成（v${result.data?.planVersion ?? ''}，${result.data?.nodeCount ?? 0} 个节点）`
  )
  await load()
}

/** 待确认状态下学生可以否掉这一版计划：后端落新版本（PENDING）并记修订指令。 */
async function onReject(): Promise<void> {
  if (!canReject.value) {
    return
  }
  const raw = window.prompt('这版计划哪里不合适？写清修订要求（会作为新版本的说明）')
  if (raw === null) {
    return
  }
  const reason = raw.trim()
  if (reason === '') {
    showToast('请写明修订要求')
    return
  }
  rejecting.value = true
  const result = await rejectPlan(props.turnId, reason)
  rejecting.value = false
  if (!result.ok) {
    showToast(result.error?.message ?? '提交失败，请稍后重试')
    await load()
    return
  }
  showToast(`已提交修订请求 v${result.data?.version ?? ''}，等待生效`)
  await load()
}

async function load(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  loading.value = true
  const result = await fetchTurnSteps(props.turnId)
  loading.value = false
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '执行图加载失败'
    return
  }
  message.value = ''
  steps.value = result.data.steps
  turnStatus.value = result.data.turnStatus
  planVersion.value = result.data.planVersion
  if (props.turnId !== '' && goal.value.trim() === '') {
    // 回合详情接口不带主题，只能从本机最近记录里取（取不到就留空让学生自己写）。
    const recent = listRecentTurns().find((item) => item.turnId === props.turnId)
    goal.value = recent?.topic ?? ''
  }
}

async function onAct(): Promise<void> {
  const step = current.value
  if (step === null || !canAct.value) {
    return
  }
  busy.value = true
  const result =
    step.status === 'RUNNING'
      ? await completeTurnStep(props.turnId, step.orderNo)
      : await startTurnStep(props.turnId, step.orderNo)
  busy.value = false
  if (!result.ok) {
    showToast(result.error?.message ?? '操作失败')
    // 409 常因游标过期：统一重新拉一次，让界面回到服务端事实。
    await load()
    return
  }
  await load()
}

onMounted(() => {
  void load()
})
watch(
  () => props.turnId,
  () => {
    steps.value = []
    turnStatus.value = ''
    focusedRef.value = ''
    void load()
  }
)

const focusedRef = ref<string>('')
const rowRefs = new Map<string, HTMLElement>()

function setRowRef(nodeRef: string, element: unknown): void {
  if (element instanceof HTMLElement) {
    rowRefs.set(nodeRef, element)
  }
}

/**
 * 供知识地图调用：点节点后把执行图滚到对应步骤并短暂高亮。
 * 没找到对应步骤（比如该节点还没进计划）时静默返回，不打断阅读。
 */
function focusNode(nodeRef: string): void {
  focusedRef.value = nodeRef
  const target = rowRefs.get(nodeRef)
  if (target !== undefined) {
    target.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
}

defineExpose({ focusNode })
</script>

<template>
  <section class="step-board">
    <div class="step-board__head">
      <h3 class="step-board__title">执行图</h3>
      <span class="step-board__status">{{ loading ? '加载中' : turnStatus }}</span>
      <van-button size="mini" plain :disabled="loading" @click="load">刷新路径</van-button>
    </div>

    <p v-if="message" class="step-board__empty">{{ message }}</p>
    <p v-else-if="steps.length === 0 && !needsPlan" class="step-board__empty">
      还没有执行图：计划被教师放行后会按拓扑序展开成步骤。
    </p>

    <section v-if="needsPlan" class="step-board__generate">
      <p class="step-board__generate-title">还没有学习计划</p>
      <p class="step-board__generate-hint">
        写下这次的目标，AI 生成一版可校验的计划；它先停在待确认，教师放行后才展开成步骤。
      </p>
      <van-field
        v-model="goal"
        type="textarea"
        rows="2"
        autosize
        :maxlength="2000"
        placeholder="例如：两周内学会二次函数的图像与性质，基础一般"
        class="step-board__generate-field"
      />
      <van-button
        type="primary"
        size="small"
        round
        block
        :loading="generating"
        @click="onGenerate"
      >
        生成计划
      </van-button>
      <p v-if="generateNotice" class="step-board__generate-notice">
        {{ generateNotice }}
      </p>
    </section>

    <ol v-if="steps.length > 0" class="step-board__list">
      <li
        v-for="step in steps"
        :key="step.stepId"
        :ref="(element) => setRowRef(step.nodeRef, element)"
        class="step-board__item"
        :class="[
          `step-board__item--${step.status.toLowerCase()}`,
          { 'step-board__item--focused': step.nodeRef === focusedRef }
        ]"
      >
        <span class="step-board__order">{{ step.orderNo }}</span>
        <span class="step-board__ref">{{ step.nodeRef }}</span>
        <span class="step-board__step-status">
          {{ STATUS_LABELS[step.status] ?? step.status }}
        </span>
      </li>
    </ol>

    <van-button
      v-if="current"
      type="primary"
      size="small"
      round
      block
      :loading="busy"
      :disabled="!canAct"
      @click="onAct"
    >
      {{ actionLabel }}
    </van-button>
    <p v-else-if="steps.length > 0" class="step-board__hint">
      执行图已全部完成。
    </p>

    <section v-if="turnStatus === 'PENDING_GATE'" class="step-board__reject">
      <p class="step-board__reject-hint">
        计划停在待确认：不同意就提修订要求，系统会生成新版本，不会直接覆盖这一版。
      </p>
      <van-button
        size="small"
        round
        block
        :loading="rejecting"
        :disabled="!canReject"
        @click="onReject"
      >
        计划不合适，提修订
      </van-button>
    </section>
  </section>
</template>

<style scoped>
.step-board {
  margin-top: 16px;
  padding: 12px;
  border: 1px solid #ebedf0;
  border-radius: 8px;
  background: #fff;
}
.step-board__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.step-board__title {
  margin: 0;
  font-size: 15px;
  color: #323233;
}
.step-board__status {
  font-size: 12px;
  color: #969799;
}
.step-board__list {
  margin: 10px 0;
  padding: 0;
  list-style: none;
}
.step-board__item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px dashed #f2f3f5;
  font-size: 13px;
  color: #646566;
}
.step-board__item--running {
  color: #1989fa;
  font-weight: 600;
}
.step-board__item--focused {
  border-radius: 6px;
  background: #fffbe6;
}
.step-board__item--done {
  color: #969799;
  text-decoration: line-through;
}
.step-board__order {
  flex: none;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #f2f3f5;
  font-size: 11px;
  line-height: 18px;
  text-align: center;
}
.step-board__ref {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.step-board__step-status {
  flex: none;
  font-size: 12px;
}
.step-board__empty,
.step-board__hint {
  margin: 10px 0;
  font-size: 12px;
  line-height: 1.6;
  color: #969799;
}
.step-board__reject {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed #ebedf0;
}.step-board__reject-hint {
  margin: 0 0 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--st-warn);
}
.step-board__generate {
  margin-top: 8px;
  padding: 10px;
  border: 1px solid #d6e4ff;
  border-radius: 8px;
  background: #f7fbff;
}
.step-board__generate-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #323233;
}
.step-board__generate-hint {
  margin: 6px 0 8px;
  font-size: 12px;
  line-height: 1.6;
  color: #646566;
}
.step-board__generate-field {
  margin-bottom: 8px;
  border-radius: 6px;
  background: #fff;
}
.step-board__generate-notice {
  margin: 8px 0 0;
  padding: 8px 10px;
  font-size: 12px;
  line-height: 1.6;
  color: #ad6800;
  background: #fffbe6;
  border: 1px solid #ffe58f;
  border-radius: 6px;
}
</style>
