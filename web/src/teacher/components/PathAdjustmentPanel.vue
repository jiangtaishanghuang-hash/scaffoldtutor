<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  actionLabel,
  decidePathAdjustment,
  fetchPathAdjustments,
  proposePathAdjustment,
  type PathAdjustment
} from '@/api/pathAdjustments'

/**
 * 路径调整面板：教师端可生成建议并批准/驳回；学生端只读。
 * 建议本身不生效——只有教师点"批准"才写事件并改变路径口径。
 */
const props = defineProps<{ turnId: string; readonly?: boolean }>()

const items = ref<PathAdjustment[]>([])
const loading = ref(false)
const busy = ref(false)
const message = ref('')

const latest = computed<PathAdjustment | null>(() => items.value[0] ?? null)
const proposed = computed<PathAdjustment | null>(() =>
  items.value.find((item) => item.state === 'proposed') ?? null
)

const stateLabels: Record<string, string> = {
  proposed: '待教师确认',
  approved: '已生效',
  rejected: '已驳回'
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
        根据当前证据给每个知识点一个建议动作：已掌握且先修到位可跳过，有失败或提示过多先复习，
        证据不足先取证。建议需要教师确认后才生效，且不会改动计划版本。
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
  color: var(--st-danger, #ee0a24);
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
  background: var(--st-brand, #1989fa);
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
  background: #ecf5ff;
  color: #1989fa;
  font-size: 12px;
}

.path-adjust__reason {
  color: #646566;
  line-height: 1.5;
}
</style>
