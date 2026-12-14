<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import AppIcon from '@/shared/components/AppIcon.vue'

const props = defineProps<{
  open: boolean
  pendingCount: number
  draftCount: number
  invalidCount: number
}>()

const emit = defineEmits<{
  close: []
  go: [path: string]
}>()

const panelRef = ref<HTMLElement | null>(null)
const closeRef = ref<HTMLButtonElement | null>(null)
let previousOverflow = ''

function close(): void {
  emit('close')
}

function go(path: string): void {
  emit('go', path)
  emit('close')
}

function focusables(): HTMLElement[] {
  const nodes = panelRef.value?.querySelectorAll<HTMLElement>(
    'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
  )
  return nodes ? Array.from(nodes) : []
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.open) {
    return
  }
  if (event.key === 'Escape') {
    event.preventDefault()
    close()
    return
  }
  if (event.key !== 'Tab') {
    return
  }
  const list = focusables()
  if (list.length === 0) {
    return
  }
  const first = list[0]
  const last = list[list.length - 1]
  if (!panelRef.value?.contains(document.activeElement)) {
    event.preventDefault()
    first.focus()
    return
  }
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
    return
  }
  if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
      await nextTick()
      closeRef.value?.focus()
      return
    }
    document.body.style.overflow = previousOverflow
  }
)

onMounted(() => {
  document.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
  if (props.open) {
    document.body.style.overflow = previousOverflow
  }
})
</script>

<template>
  <Teleport to="body">
    <Transition name="drawer-veil">
      <div v-if="open" class="tch-mask" @click="close" />
    </Transition>
    <Transition name="drawer-panel">
      <aside
        v-if="open"
        ref="panelRef"
        class="tch-drawer workbench-reminder"
        role="dialog"
        aria-modal="true"
        aria-labelledby="workbench-reminder-title"
      >
        <header class="tch-drawer__head">
          <div>
            <p class="workbench-reminder__eyebrow">规则与待办</p>
            <h2 id="workbench-reminder-title" class="tch-drawer__title">教学提醒</h2>
          </div>
          <button
            ref="closeRef"
            class="tch-drawer__close"
            type="button"
            aria-label="关闭教学提醒"
            @click="close"
          >
            ×
          </button>
        </header>

        <div class="tch-drawer__body">
          <article class="workbench-reminder__item">
            <span class="workbench-reminder__icon workbench-reminder__icon--blue">
              <AppIcon name="shield" :size="16" />
            </span>
            <div class="workbench-reminder__content">
              <div class="workbench-reminder__meta">
                <span class="tch-tag tch-tag--blue">门禁</span>
                <span class="workbench-reminder__hint">可选开启</span>
              </div>
              <p class="workbench-reminder__title">计划门禁是可选开启的</p>
              <p class="workbench-reminder__desc">
                只有开启门禁的回合会停在待放行；默认回合生成计划后即可开始执行。
              </p>
              <button class="tch-btn tch-btn--text" type="button" @click="go('/teacher/plans')">
                去计划审批
              </button>
            </div>
          </article>

          <article class="workbench-reminder__item">
            <span class="workbench-reminder__icon workbench-reminder__icon--orange">
              <AppIcon name="check" :size="16" />
            </span>
            <div class="workbench-reminder__content">
              <div class="workbench-reminder__meta">
                <span class="tch-tag tch-tag--orange">评价</span>
                <span class="workbench-reminder__hint">{{ draftCount }} 份待确认</span>
              </div>
              <p class="workbench-reminder__title">AI 只起草，教师终审后学生才可见</p>
              <p class="workbench-reminder__desc">
                熔断或证据失效时草稿评分留空，需要教师重新打分并发布。
              </p>
              <button class="tch-btn tch-btn--text" type="button" @click="go('/teacher/evaluations')">
                去成果评价
              </button>
            </div>
          </article>

          <article class="workbench-reminder__item">
            <span class="workbench-reminder__icon workbench-reminder__icon--red">
              <AppIcon name="warning" :size="16" />
            </span>
            <div class="workbench-reminder__content">
              <div class="workbench-reminder__meta">
                <span class="tch-tag" :class="invalidCount > 0 ? 'tch-tag--red' : 'tch-tag--gray'">
                  异常
                </span>
                <span class="workbench-reminder__hint">{{ invalidCount }} 条待处理</span>
              </div>
              <p class="workbench-reminder__title">
                {{ invalidCount > 0 ? `还有 ${invalidCount} 条异常需处理` : '没有异常样本' }}
              </p>
              <p class="workbench-reminder__desc">
                作废或降级样本需要人工复核，不会自动改学生路径；处理前学生看不到未确认评价。
              </p>
              <button class="tch-btn tch-btn--text" type="button" @click="go('/teacher/evaluations')">
                去处理异常
              </button>
            </div>
          </article>
        </div>

        <footer class="tch-drawer__foot">
          <span class="workbench-reminder__foot">这些规则不会自动改你的计划</span>
        </footer>
      </aside>
    </Transition>
  </Teleport>
</template>

<style scoped>
.workbench-reminder {
  width: 380px;
}
.workbench-reminder__eyebrow {
  margin: 0 0 3px;
  font-size: 11px;
  letter-spacing: 0.04em;
  color: var(--st-text-placeholder);
}
.workbench-reminder__item {
  display: flex;
  gap: 12px;
  padding: 16px 0;
  border-bottom: 1px solid var(--st-border-lighter);
}
.workbench-reminder__item:first-child {
  padding-top: 0;
}
.workbench-reminder__item:last-child {
  border-bottom: none;
}
.workbench-reminder__icon {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
}
.workbench-reminder__icon--blue {
  color: var(--st-primary);
  background: var(--st-primary-light);
}
.workbench-reminder__icon--orange {
  color: var(--st-warning);
  background: var(--st-warning-light);
}
.workbench-reminder__icon--red {
  color: var(--st-danger);
  background: var(--st-danger-light);
}
.workbench-reminder__content {
  min-width: 0;
}
.workbench-reminder__meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.workbench-reminder__hint {
  font-size: 11px;
  color: var(--st-text-placeholder);
}
.workbench-reminder__title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--st-text-primary);
}
.workbench-reminder__desc {
  margin: 5px 0 2px;
  font-size: 12px;
  line-height: 1.65;
  color: var(--st-text-secondary);
}
.workbench-reminder__foot {
  font-size: 11px;
  color: var(--st-text-placeholder);
}
@media (max-width: 640px) {
  .workbench-reminder {
    top: auto;
    width: 100%;
    max-width: 100%;
    height: 72vh;
    border-radius: 14px 14px 0 0;
  }
}
</style>
