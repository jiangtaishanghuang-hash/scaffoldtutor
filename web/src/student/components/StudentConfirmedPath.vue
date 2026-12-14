<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { actionLabel, fetchPathAdjustments, type PathAdjustment } from '@/api/pathAdjustments'

const props = defineProps<{ turnId: string }>()
const item = ref<PathAdjustment | null>(null)
const loading = ref(false)
const message = ref('')
const styleLabels: Record<string, string> = {
  examples_first: '先看例题',
  step_by_step: '分步骤讲解',
  concise: '简洁提示'
}

async function load(): Promise<void> {
  if (props.turnId === '') return
  loading.value = true
  const result = await fetchPathAdjustments(props.turnId)
  loading.value = false
  if (!result.ok || !result.data) {
    message.value = result.error?.message ?? '已确认路径读取失败'
    return
  }
  message.value = ''
  item.value = result.data.items.find((entry) => entry.state === 'approved') ?? null
}

onMounted(() => void load())
watch(() => props.turnId, () => void load())
</script>

<template>
  <section class="confirmed-path">
    <h3 class="confirmed-path__title">教师确认的个性化路径</h3>
    <p v-if="loading" class="confirmed-path__hint">正在读取…</p>
    <p v-else-if="message" class="confirmed-path__error">{{ message }}</p>
    <template v-else-if="item">
      <p class="confirmed-path__hint">
        v{{ item.version }} · 教师已确认；执行中回合按安全边界更新步骤。
      </p>
      <p class="confirmed-path__hint">
        生成时偏好：{{ styleLabels[String(item.preferenceSnapshot.explanation_style)] ?? '默认讲解' }}
        · 单次 {{ item.preferenceSnapshot.session_minutes ?? 15 }} 分钟
      </p>
      <p v-if="item.note" class="confirmed-path__hint">教师说明：{{ item.note }}</p>
      <ul class="confirmed-path__list">
        <li v-for="action in item.actions" :key="action.nodeRef">
          <strong>{{ action.title ?? action.nodeRef }}</strong>
          <span>{{ actionLabel(action.action) }} · {{ action.reason }}</span>
        </li>
      </ul>
    </template>
    <p v-else class="confirmed-path__hint">还没有教师确认的路径调整。</p>
  </section>
</template>

<style scoped>
.confirmed-path {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid var(--st-border-lighter);
  border-radius: 12px;
  background: #fff;
}
.confirmed-path__title {
  margin: 0 0 8px;
  font-size: 16px;
}
.confirmed-path__hint,
.confirmed-path__error {
  margin: 6px 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--st-text-regular);
}
.confirmed-path__error {
  color: var(--st-danger);
}
.confirmed-path__list {
  margin: 10px 0 0;
  padding-left: 18px;
  font-size: 13px;
  line-height: 1.7;
}
.confirmed-path__list li span {
  display: block;
  color: var(--st-text-regular);
}
</style>
