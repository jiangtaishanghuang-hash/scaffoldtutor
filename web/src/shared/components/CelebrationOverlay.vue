<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { useCelebrationStore } from '@/stores/celebration'

/**
 * 学生完成任务后的大拇指庆祝层。
 * 只做 1.5s 的覆盖反馈：不拦截点击（pointer-events: none），
 * 不阻塞下一步操作；屏幕阅读器通过 role="status" 播报标题。
 */
const store = useCelebrationStore()
const { visible, title, detail, tone } = storeToRefs(store)

const sparks = computed(() => Array.from({ length: 10 }, (_, index) => index))
</script>

<template>
  <Transition name="celebrate">
    <div
      v-if="visible"
      class="celebrate"
      :class="`celebrate--${tone}`"
      role="status"
      aria-live="polite"
    >
      <div class="celebrate__stage">
        <span
          v-for="index in sparks"
          :key="index"
          class="celebrate__spark"
          :style="{ '--spark-index': index }"
          aria-hidden="true"
        ></span>
        <span class="celebrate__ring" aria-hidden="true"></span>
        <span class="celebrate__medal" aria-hidden="true">
          <van-icon name="good-job" />
        </span>
        <p class="celebrate__title">{{ title }}</p>
        <p v-if="detail" class="celebrate__detail">{{ detail }}</p>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.celebrate {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(15, 23, 42, 0.32);
  pointer-events: none;
}

.celebrate__stage {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  text-align: center;
}

.celebrate__medal {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 116px;
  height: 116px;
  border-radius: 50%;
  color: #fff;
  font-size: 60px;
  background: linear-gradient(135deg, #2878e5 0%, #66b1ff 55%, #8fd0ff 100%);
  box-shadow:
    0 18px 40px rgba(64, 158, 255, 0.45),
    inset 0 -6px 18px rgba(0, 0, 0, 0.12);
  animation: medal-pop 620ms cubic-bezier(0.16, 1, 0.3, 1) both;
}

.celebrate__ring {
  position: absolute;
  top: 0;
  left: 50%;
  width: 116px;
  height: 116px;
  margin-left: -58px;
  border: 3px solid rgba(255, 255, 255, 0.9);
  border-radius: 50%;
  animation: ring-burst 720ms cubic-bezier(0.16, 1, 0.3, 1) 60ms both;
}

.celebrate__spark {
  position: absolute;
  top: 58px;
  left: 50%;
  width: 8px;
  height: 8px;
  margin: -4px 0 0 -4px;
  border-radius: 50%;
  background: #ffd666;
  animation: spark-fly 680ms cubic-bezier(0.16, 1, 0.3, 1) both;
  animation-delay: calc(var(--spark-index) * 22ms);
}

.celebrate__spark:nth-child(3n) {
  background: #95de64;
}

.celebrate__spark:nth-child(3n + 1) {
  background: #ff9c6e;
}

.celebrate__title {
  margin: 18px 0 0;
  color: #fff;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: 0.5px;
  text-shadow: 0 4px 16px rgba(15, 23, 42, 0.35);
  animation: text-in 360ms var(--st-ease-decelerate) 220ms both;
}

.celebrate__detail {
  margin: 6px 0 0;
  color: rgba(255, 255, 255, 0.9);
  font-size: 13px;
  animation: text-in 360ms var(--st-ease-decelerate) 300ms both;
}

.celebrate--finish .celebrate__medal {
  background: linear-gradient(135deg, #52c41a 0%, #73d13d 55%, #b7eb8f 100%);
  box-shadow:
    0 18px 40px rgba(82, 196, 26, 0.42),
    inset 0 -6px 18px rgba(0, 0, 0, 0.12);
}

.celebrate--submit .celebrate__medal {
  background: linear-gradient(135deg, #faad14 0%, #ffc53d 55%, #ffe58f 100%);
  box-shadow:
    0 18px 40px rgba(250, 173, 20, 0.4),
    inset 0 -6px 18px rgba(0, 0, 0, 0.12);
}

@keyframes medal-pop {
  0% {
    opacity: 0;
    transform: scale(0.35) rotate(-14deg);
  }
  62% {
    opacity: 1;
    transform: scale(1.12) rotate(3deg);
  }
  100% {
    opacity: 1;
    transform: scale(1) rotate(0deg);
  }
}

@keyframes ring-burst {
  0% {
    opacity: 0.9;
    transform: scale(0.72);
  }
  100% {
    opacity: 0;
    transform: scale(1.85);
  }
}

@keyframes spark-fly {
  0% {
    opacity: 0;
    transform: rotate(calc(var(--spark-index) * 36deg)) translateY(0) scale(0.6);
  }
  25% {
    opacity: 1;
  }
  100% {
    opacity: 0;
    transform: rotate(calc(var(--spark-index) * 36deg)) translateY(-104px) scale(0.2);
  }
}

@keyframes text-in {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.celebrate-enter-active {
  transition: opacity 160ms var(--st-ease-standard);
}
.celebrate-leave-active {
  transition: opacity 220ms var(--st-ease-standard);
}
.celebrate-enter-from,
.celebrate-leave-to {
  opacity: 0;
}
</style>
