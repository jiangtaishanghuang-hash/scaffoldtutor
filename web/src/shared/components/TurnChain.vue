<script setup lang="ts">
import { computed } from 'vue'

/**
 * 一条学习回合的"链路进度条"：计划 → 放行 → 执行 → 提交 → 评价。
 * 学生端与教师端共用同一套视觉，评委一眼能看出这条链路走到哪一步。
 */
const props = withDefaults(
  defineProps<{
    version: number | null
    status: string
    stepsDone: number
    stepsTotal: number
    submissionCount?: number | null
    score?: number | null
    showSubmit?: boolean
    showScore?: boolean
    /** 嵌在已有卡片里时用 flat：去掉自己的边框/阴影/圆角 */
    flat?: boolean
  }>(),
  { submissionCount: null, score: null, showSubmit: true, showScore: true, flat: false }
)

type StageState = 'done' | 'current' | 'todo'

interface Stage {
  key: string
  label: string
  value: string
  state: StageState
}

const released = computed(() =>
  ['READY', 'RUNNING', 'DONE'].includes(props.status)
)

const stages = computed<Stage[]>(() => {
  const list: Stage[] = []

  list.push({
    key: 'plan',
    label: '计划',
    value: props.version === null ? '未生成' : `v${props.version}`,
    state: props.version === null ? 'todo' : released.value ? 'done' : 'current'
  })

  list.push({
    key: 'release',
    label: '教师放行',
    value: released.value ? '已放行' : props.status === 'PENDING_GATE' ? '待放行' : '待生成',
    state: released.value ? 'done' : props.status === 'PENDING_GATE' ? 'current' : 'todo'
  })

  const total = props.stepsTotal
  const done = props.stepsDone
  list.push({
    key: 'execute',
    label: '执行',
    value: total === 0 ? '待展开' : `${done} / ${total} 步`,
    state:
      total > 0 && done >= total
        ? 'done'
        : released.value && total > 0
          ? 'current'
          : released.value
            ? 'todo'
            : 'todo'
  })

  if (props.showSubmit) {
    const count = props.submissionCount
    list.push({
      key: 'submit',
      label: '提交复盘',
      value: count === null ? '—' : `${count} 份`,
      state: count !== null && count > 0 ? 'done' : done > 0 ? 'current' : 'todo'
    })
  }

  if (props.showScore) {
    const score = props.score
    list.push({
      key: 'evaluate',
      label: '教师评价',
      value: score === null ? '待确认' : `${score} 分`,
      state: score !== null ? 'done' : done > 0 ? 'current' : 'todo'
    })
  }

  return list
})
</script>

<template>
  <section class="chain" :class="{ 'chain--flat': flat }" aria-label="学习链路进度">
    <ol class="chain__list">
      <li
        v-for="(stage, index) in stages"
        :key="stage.key"
        class="chain__item"
        :class="`chain__item--${stage.state}`"
        :style="{ '--i': index }"
      >
        <span class="chain__dot" aria-hidden="true">
          <van-icon v-if="stage.state === 'done'" name="success" />
          <i v-else class="chain__hole"></i>
        </span>
        <span class="chain__body">
          <span class="chain__label">{{ stage.label }}</span>
          <span class="chain__value">{{ stage.value }}</span>
        </span>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.chain {
  padding: 10px 12px;
  background: var(--st-bg-card);
  border: 1px solid var(--st-border-lighter);
  border-radius: var(--st-radius-student);
  box-shadow: var(--st-shadow-card);
}

.chain--flat {
  padding: 0;
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
}

.chain__list {
  display: flex;
  align-items: stretch;
  gap: 0;
  margin: 0;
  padding: 0;
  list-style: none;
}

.chain__item {
  position: relative;
  display: flex;
  flex: 1;
  align-items: center;
  gap: 6px;
  min-width: 0;
  animation: chain-in 300ms var(--st-ease-decelerate) both;
  animation-delay: calc(var(--i) * 45ms);
}

/* 连接线：由左指向右，已完成的段落是蓝色 */
.chain__item::after {
  flex: 1;
  height: 2px;
  margin: 0 6px;
  content: '';
  background: var(--st-border-light);
}

.chain__item:last-child::after {
  display: none;
}

.chain__item--done::after {
  background: var(--st-primary);
}

.chain__dot {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border: 2px solid var(--st-border-base);
  border-radius: 50%;
  background: #fff;
  color: #fff;
  font-size: 11px;
  transition:
    background var(--st-duration-base) var(--st-ease-standard),
    border-color var(--st-duration-base) var(--st-ease-standard);
}

.chain__hole {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--st-border-base);
}

.chain__item--done .chain__dot {
  border-color: var(--st-primary);
  background: var(--st-primary);
}

.chain__item--done .chain__hole {
  background: #fff;
}

.chain__item--current .chain__dot {
  border-color: var(--st-primary);
  box-shadow: 0 0 0 3px rgba(64, 158, 255, 0.18);
}

.chain__item--current .chain__hole {
  background: var(--st-primary);
  animation: chain-pulse 1.6s ease-in-out infinite;
}

.chain__body {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.2;
}

.chain__label {
  color: var(--st-text-secondary);
  font-size: 10px;
  white-space: nowrap;
}

.chain__value {
  overflow: hidden;
  color: var(--st-text-regular);
  font-size: 11px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chain__item--done .chain__value {
  color: var(--st-primary);
}

.chain__item--current .chain__value {
  color: var(--st-text-primary);
}

@keyframes chain-in {
  from {
    opacity: 0;
    translate: 0 6px;
  }
  to {
    opacity: 1;
    translate: none;
  }
}

@keyframes chain-pulse {
  0%,
  100% {
    transform: scale(1);
    opacity: 1;
  }
  50% {
    transform: scale(1.4);
    opacity: 0.6;
  }
}

@media (prefers-reduced-motion: reduce) {
  .chain__item,
  .chain__item--current .chain__hole {
    animation: none;
  }
}

/* 手机宽度：5 段横排放不下连接线，改成等分列 + 竖排文字 */
@media (max-width: 480px) {
  .chain {
    padding: 8px 10px;
  }

  .chain__list {
    gap: 2px;
  }

  .chain__item {
    flex-direction: column;
    align-items: center;
    gap: 2px;
    text-align: center;
  }

  .chain__item::after {
    display: none;
  }

  .chain__dot {
    width: 14px;
    height: 14px;
    font-size: 9px;
  }

  .chain__hole {
    width: 5px;
    height: 5px;
  }

  .chain__label {
    font-size: 9px;
  }

  .chain__value {
    max-width: 100%;
    font-size: 9px;
  }
}
</style>
