<script setup lang="ts">
import { computed } from 'vue'
import type { PlanVersion } from '@/api/planVersions'

/**
 * 版本轨迹（可回溯的核心展示）：
 * 每次初始生成 / 建议 / 代改 / 回滚 / 学生提修订都会留一个新版本，
 * 这里把"当前生效、待生效、被退回修订、已被替代"一次摊开，
 * 而不是让老师去英文表格里找 applied / superseded。
 */
const props = defineProps<{
  versions: PlanVersion[]
  currentVersion: number | null
}>()

const emit = defineEmits<{
  (event: 'select', version: PlanVersion): void
  (event: 'rollback', version: PlanVersion): void
}>()

const ordered = computed(() => [...props.versions].sort((a, b) => a.version - b.version))

type VersionState = 'current' | 'history' | 'revision' | 'pending' | 'superseded'

function stateOf(item: PlanVersion): VersionState {
  if (item.status === 'applied') {
    return item.version === props.currentVersion ? 'current' : 'history'
  }
  if (item.status === 'pending') {
    // 学生"提修订"落在 pending + metadata_only（只记理由、不存内容）
    return item.contentState === 'metadata_only' ? 'revision' : 'pending'
  }
  return 'superseded'
}

function stateLabel(item: PlanVersion): string {
  const state = stateOf(item)
  if (state === 'current') return '当前生效'
  if (state === 'history') return '历史版本'
  if (state === 'revision') return '退回修订'
  if (state === 'pending') return '待生效'
  return '已被替代'
}

function sourceLabel(item: PlanVersion): string {
  const labels: Record<string, string> = {
    initial: '初始生成',
    suggest: '建议',
    direct: '代改',
    rollback: '回滚',
    revise: '修订'
  }
  return labels[item.source] ?? item.source
}

function canRollback(item: PlanVersion): boolean {
  return stateOf(item) === 'history'
}

function shortTime(value: string | null): string {
  if (value === null) {
    return ''
  }
  return value.slice(5, 16).replace('T', ' ')
}

function onSelect(item: PlanVersion): void {
  emit('select', item)
}
</script>

<template>
  <section class="vstrip">
    <header class="vstrip__head">
      <h3 class="vstrip__title">版本轨迹</h3>
      <p class="vstrip__sub">
        每次代改、回滚、学生提修订都会留一个新版本；点版本看它和上一版的差异。
      </p>
    </header>

    <ol v-if="ordered.length > 0" class="vstrip__list">
      <li
        v-for="(item, index) in ordered"
        :key="item.version"
        class="vstrip__item"
        :class="`vstrip__item--${stateOf(item)}`"
        :style="{ '--i': index }"
      >
        <button class="vstrip__card" type="button" @click="onSelect(item)">
          <span class="vstrip__top">
            <span class="vstrip__ver">v{{ item.version }}</span>
            <span class="vstrip__state">{{ stateLabel(item) }}</span>
          </span>
          <span class="vstrip__source">{{ sourceLabel(item) }}</span>
          <span class="vstrip__meta">
            {{ item.nodeCount }} 节点 · {{ shortTime(item.createdAt) }}
          </span>
          <span v-if="item.reason" class="vstrip__reason" :title="item.reason">
            {{ item.reason }}
          </span>
        </button>
        <button
          v-if="canRollback(item)"
          class="vstrip__rollback"
          type="button"
          @click.stop="emit('rollback', item)"
        >
          回滚到这版
        </button>
      </li>
    </ol>
    <p v-else class="vstrip__empty">还没有版本记录。</p>
  </section>
</template>

<style scoped>
.vstrip {
  padding: 14px 16px 10px;
  background: var(--st-bg-card);
  border: 1px solid var(--st-border-lighter);
  border-radius: var(--st-radius-teacher);
}

.vstrip__head {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 10px;
}

.vstrip__title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--st-text-primary);
}

.vstrip__sub {
  margin: 0;
  font-size: 12px;
  color: var(--st-text-secondary);
}

.vstrip__list {
  display: flex;
  gap: 10px;
  margin: 0;
  padding: 2px 2px 8px;
  overflow-x: auto;
  list-style: none;
  scroll-snap-type: x proximity;
}

.vstrip__item {
  position: relative;
  flex: none;
  width: 168px;
  scroll-snap-align: start;
  animation: vstrip-in 320ms var(--st-ease-decelerate) both;
  animation-delay: calc(var(--i) * 40ms);
}

@keyframes vstrip-in {
  from {
    opacity: 0;
    translate: 0 8px;
  }
  to {
    opacity: 1;
    translate: none;
  }
}

/* 版本之间的连接线，暗示"一条可回溯的链" */
.vstrip__item::after {
  position: absolute;
  top: 34px;
  right: -10px;
  width: 10px;
  height: 2px;
  content: '';
  background: var(--st-border-base);
}

.vstrip__item:last-child::after {
  display: none;
}

.vstrip__card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  width: 100%;
  padding: 9px 10px;
  border: 1px solid var(--st-border-light);
  border-radius: 8px;
  background: #fafbfc;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    border-color var(--st-duration-fast) var(--st-ease-standard),
    box-shadow var(--st-duration-fast) var(--st-ease-standard),
    transform var(--st-duration-fast) var(--st-ease-standard);
}

.vstrip__card:hover {
  border-color: var(--st-primary);
  transform: translateY(-1px);
  box-shadow: var(--st-shadow-card);
}

.vstrip__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.vstrip__ver {
  font-size: 14px;
  font-weight: 700;
  color: var(--st-text-primary);
  font-variant-numeric: tabular-nums;
}

.vstrip__state {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--st-info-light);
  color: var(--st-info);
  font-size: 10px;
  line-height: 1.6;
  white-space: nowrap;
}

.vstrip__source {
  color: var(--st-text-regular);
  font-size: 11px;
}

.vstrip__meta {
  color: var(--st-text-secondary);
  font-size: 10px;
}

.vstrip__reason {
  display: -webkit-box;
  margin-top: 2px;
  overflow: hidden;
  color: var(--st-text-secondary);
  font-size: 10px;
  line-height: 1.4;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.vstrip__rollback {
  width: 100%;
  margin-top: 5px;
  padding: 3px 0;
  border: 1px dashed var(--st-border-base);
  border-radius: 6px;
  background: transparent;
  color: var(--st-text-secondary);
  font-family: inherit;
  font-size: 11px;
  cursor: pointer;
  transition:
    color var(--st-duration-fast) var(--st-ease-standard),
    border-color var(--st-duration-fast) var(--st-ease-standard);
}

.vstrip__rollback:hover {
  border-color: var(--st-primary);
  color: var(--st-primary);
}

/* —— 状态色 —— */
.vstrip__item--current .vstrip__card {
  border-color: var(--st-primary);
  background: var(--st-primary-light);
  box-shadow: 0 0 0 2px rgba(64, 158, 255, 0.16);
}

.vstrip__item--current .vstrip__state {
  background: var(--st-primary);
  color: #fff;
}

.vstrip__item--pending .vstrip__card {
  border-color: #f5dab1;
  background: var(--st-warning-light);
}

.vstrip__item--pending .vstrip__state {
  background: #fff;
  color: var(--st-warning);
}

.vstrip__item--revision .vstrip__card {
  border-color: var(--st-danger);
  border-style: dashed;
  background: var(--st-danger-light);
}

.vstrip__item--revision .vstrip__state {
  background: var(--st-danger);
  color: #fff;
}

.vstrip__item--revision .vstrip__source,
.vstrip__item--revision .vstrip__reason {
  color: var(--st-danger);
}

.vstrip__item--superseded .vstrip__card {
  opacity: 0.72;
}

.vstrip__empty {
  margin: 0;
  color: var(--st-text-secondary);
  font-size: 12px;
}
</style>
