<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()

function goHome(): void {
  void router.replace('/task-board')
}
</script>

<template>
  <section class="page">
    <p class="page__code">404</p>
    <p class="page__title">页面不存在</p>
    <p class="page__desc">你访问的地址无法匹配任何页面。</p>
    <van-button type="primary" round class="page__action" @click="goHome">
      回到任务台
    </van-button>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 100%;
  box-sizing: border-box;
  padding: 16px;
  text-align: center;
}
.page__code {
  margin: 0;
  font-size: 48px;
  font-weight: 700;
  color: var(--st-border-light);
}
.page__title {
  margin: 8px 0 0;
  font-size: 18px;
  color: var(--st-text-primary);
}
.page__desc {
  margin: 4px 0 0;
  font-size: 14px;
  color: var(--st-text-secondary);
}
.page__action {
  margin-top: 24px;
  min-width: 160px;
}
</style>