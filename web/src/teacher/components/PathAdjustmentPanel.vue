<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  actionLabel,
  decidePathAdjustment,
  fetchPathAdjustments,
  fetchPathDiff,
  proposePathAdjustment,
  type PathAdjustment,
  type PathDiff
} from '@/api/pathAdjustments'

/**
 * 路径调整面板：教师端可生成建议并批准/驳回；学生端只读。
 * 建议本身不生效——只有教师点"批准"才写事件并改变路径口径。
 */
const props = defineProps<{ turnId: string; readonly?: boolean }>()
const emit = defineEmits<{ applied: [] }>()

const items = ref<PathAdjustment[]>([])
const loading = ref(false)
const busy = ref(false)
const message = ref('')

const latest = computed<PathAdjustment | null>(() => items.value[0] ?? null)
const proposed = computed<PathAdjustment | null>(() =>
  items.value.find((item) => item.state === 'proposed') ?? null
)
const diff = ref<PathDiff | null>(null)
const diffLevelCount = computed(() => diff.value?.levelChanges.length ?? 0)

const LEVEL_LABELS: Record<string, string> = {
  mastered: '已掌握',
  needs_review: '需复习',
  in_progress: '进行中',
  not_started: '未开始',
  insufficient: '证据不足'
}

function levelLabel(level: string | null): string {
  if (level === null) {
    return '（无记录）'
  }
  return LEVEL_LABELS[level] ?? level
}

const changeLabels: Record<string, string> = {
  added: '新增',
  removed: '移除',
  changed: '改判'
}

const stateLabels: Record<string, string> = {
  proposed: '待教师确认',
  approved: '已生效',
  rejected: '已驳回'
}
const preferenceLabels: Record<string, string> = {
  examples_first: '先看例题',
  step_by_step: '分步骤讲解',
  concise: '简洁提示'
}

async function load(): Promise<void> {
  if (props.turnId === '') {
    return
  }
  loading.value = true
  const result = await fetchPathAdjustments(props.turnId)
  loading.value = false
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '路径调整读取失败'
    return
  }
  message.value = ''
  items.value = result.data.items
  diff.value = null
  if (result.data.items.length >= 2) {
    const compared = await fetchPathDiff(props.turnId)
    if (compared.ok && compared.data) {
      diff.value = compared.data
    }
  }
}

async function onPropose(): Promise<void> {
  busy.value = true
  const result = await proposePathAdjustment(props.turnId)
  busy.value = false
  if (!result.ok) {
    message.value = result.error?.message ?? '生成建议失败'
    return
  }
  message.value = ''
  await load()
}

async function onDecide(decision: 'approve' | 'reject'): Promise<void> {
  const target = proposed.value
  if (target === null) {
    return
  }
  const note = window.prompt(
    decision === 'approve' ? '批准说明（可留空）' : '驳回理由（可留空）'
  )
  if (note === null) {
    return
  }
  busy.value = true
  const result = await decidePathAdjustment(target.adjustmentId, decision, note)
  busy.value = false
  if (!result.ok) {
    message.value = result.error?.message ?? '操作失败'
    return
  }
  message.value = ''
  await load()
  if (decision === 'approve') {
    emit('applied')
  }
}

onMounted(() => {
  void load()
})

watch(
  () => props.turnId,
  () => {
    void load()
  }
)
</script>

<template>
  <section class="path-adjust">
    <header class="path-adjust__head">
      <h3 class="path-adjust__title">路径调整</h3>
      <p class="path-adjust__desc">
        根据当前学习证据生成建议。教师批准后会创建计划新版本；尚未开始的回合立即更新执行图，
        已开始的回合保留当前执行图，等安全边界再应用。
      </p>
    </header>

    <div v-if="!readonly" class="path-adjust__actions">
      <button class="path-adjust__button" type="button" :disabled="busy" @click="onPropose">
        生成调整建议
      </button>
    </div>

    <p v-if="loading" class="path-adjust__hint">正在读取…</p>
    <p v-else-if="message !== ''" class="path-adjust__error">{{ message }}</p>

    <template v-else-if="latest !== null">
      <p class="path-adjust__meta">
        v{{ latest.version }} · {{ stateLabels[latest.state] ?? latest.state }}
        <span v-if="latest.note !== null"> · 说明：{{ latest.note }}</span>
      </p>
      <p class="path-adjust__meta">
        生成时的学生偏好：
        {{ preferenceLabels[String(latest.preferenceSnapshot.explanation_style)] ?? '默认讲解' }}
        · 单次 {{ latest.preferenceSnapshot.session_minutes ?? 15 }} 分钟
      </p>
      <ul class="path-adjust__list">
        <li v-for="item in latest.actions" :key="item.nodeRef" class="path-adjust__item">
          <span class="path-adjust__node">
            {{ item.title ?? item.nodeRef }}
            <span class="path-adjust__ref">{{ item.nodeRef }}</span>
          </span>
          <span class="path-adjust__badge">{{ actionLabel(item.action) }}</span>
          <span class="path-adjust__reason">{{ item.reason }}</span>
        </li>
      </ul>

      <div v-if="!readonly && proposed !== null && proposed.adjustmentId === latest.adjustmentId" class="path-adjust__actions">
        <button class="path-adjust__button" type="button" :disabled="busy" @click="onDecide('approve')">
          批准这份调整
        </button>
        <button
          class="path-adjust__button path-adjust__button--ghost"
          type="button"
          :disabled="busy"
          @click="onDecide('reject')"
        >
          驳回
        </button>
      </div>

      <div v-if="diff !== null && diff.changedCount > 0" class="path-adjust__diff">
        <p class="path-adjust__diff-head">
          对比上一版（v{{ diff.fromVersion }} → v{{ diff.toVersion }}）：{{ diff.changedCount }} 处判断变化
        </p>
        <ul class="path-adjust__diff-list">
          <li v-for="change in diff.changes" :key="change.nodeRef" class="path-adjust__diff-item">
            <span class="path-adjust__diff-kind">{{ changeLabels[change.change] ?? change.change }}</span>
            <span class="path-adjust__node">
              {{ change.title ?? change.nodeRef }}
              <span class="path-adjust__ref">{{ change.nodeRef }}</span>
            </span>
            <span class="path-adjust__diff-actions">
              <template v-if="change.fromAction !== null">
                {{ actionLabel(change.fromAction) }} →
              </template>
              <template v-if="change.toAction !== null">
                {{ actionLabel(change.toAction) }}
              </template>
            </span>
            <span v-if="change.toReason !== null" class="path-adjust__reason">{{ change.toReason }}</span>
          </li>
        </ul>
      </div>
      <div v-if="diff !== null && diffLevelCount > 0" class="path-adjust__drift">
        <p class="path-adjust__diff-head">判定依据变化：{{ diffLevelCount }} 个节点的证据变了（不是教师改判）</p>
        <ul class="path-adjust__diff-list">
          <li v-for="item in diff.levelChanges" :key="item.nodeRef" class="path-adjust__diff-item">
            <span class="path-adjust__diff-kind path-adjust__diff-kind--drift">漂移</span>
            <span class="path-adjust__ref">{{ item.nodeRef }}</span>
            <span class="path-adjust__diff-actions">
              {{ levelLabel(item.fromLevel) }} → {{ levelLabel(item.toLevel) }}
            </span>
          </li>
        </ul>
      </div>

      <p v-else-if="diff !== null" class="path-adjust__hint">
        与上一版判断一致（v{{ diff.fromVersion }} → v{{ diff.toVersion }}）。
      </p>
    </template>

    <p v-else class="path-adjust__hint">还没有调整建议。</p>
  </section>
</template>

<style scoped>
.path-adjust {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid #ebedf0;
  border-radius: 12px;
  background: #fff;
}

.path-adjust__title {
  margin: 0 0 6px;
  font-size: 16px;
  font-weight: 600;
}

.path-adjust__desc {
  margin: 0 0 10px;
  color: #646566;
  font-size: 13px;
  line-height: 1.6;
}

.path-adjust__hint,
.path-adjust__meta {
  margin: 0;
  font-size: 13px;
  color: #969799;
}

.path-adjust__error {
  margin: 0;
  font-size: 13px;
  color: var(--st-danger, var(--st-danger));
}

.path-adjust__actions {
  display: flex;
  gap: 8px;
  margin: 8px 0;
}

.path-adjust__button {
  padding: 6px 12px;
  border: 0;
  border-radius: 8px;
  background: var(--st-brand, var(--st-primary));
  color: #fff;
  font-size: 13px;
  cursor: pointer;
}

.path-adjust__button--ghost {
  background: #f2f3f5;
  color: #323233;
}

.path-adjust__button:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.path-adjust__list {
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.path-adjust__item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 6px 0;
  border-top: 1px solid #f2f3f5;
  font-size: 13px;
}

.path-adjust__item:first-child {
  border-top: 0;
}

.path-adjust__ref {
  margin-left: 6px;
  color: #969799;
  font-size: 12px;
}

.path-adjust__badge {
  flex: none;
  padding: 1px 8px;
  border-radius: 999px;
  background: #eaf2fe;
  color: var(--st-primary);
  font-size: 12px;
}

.path-adjust__reason {
  color: #646566;
  line-height: 1.5;
}

.path-adjust__diff {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fafbfc;
}

.path-adjust__diff-head {
  margin: 0 0 6px;
  color: #323233;
  font-size: 13px;
  font-weight: 600;
}

.path-adjust__diff-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.path-adjust__diff-item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-top: 1px dashed #ebedf0;
  font-size: 13px;
}

.path-adjust__diff-item:first-child {
  border-top: 0;
}

.path-adjust__diff-kind {
  flex: none;
  padding: 1px 8px;
  border-radius: 999px;
  background: #fff7e8;
  color: #d48806;
  font-size: 12px;
}

.path-adjust__diff-actions {
  color: #323233;
}

.path-adjust__drift {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fffdf5;
}

.path-adjust__diff-kind--drift {
  background: #f0f5ff;
  color: #2f54eb;
}
</style>
