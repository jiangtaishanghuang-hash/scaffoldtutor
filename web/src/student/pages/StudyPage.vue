<script setup lang="ts">
import { showPendingTip } from '@/utils/tip'
</script>

<template>
  <section class="page">
    <div class="page__intro">
      <h2 class="page__heading">学习</h2>
      <p class="page__desc">学习计划与内容流将在后续任务中呈现于此。</p>
    </div>
    <div class="page__actions">
      <van-button type="primary" block round @click="showPendingTip('继续学习')">
        继续学习
      </van-button>
      <van-button type="default" block round @click="showPendingTip('查看计划')">
        查看计划
      </van-button>
    </div>
    <p class="page__pending">本页能力待后续任务实现。</p>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  min-height: 100%;
  box-sizing: border-box;
  padding: 16px;
}
.page__heading {
  margin: 0 0 8px;
  font-size: 20px;
  color: #323233;
}
.page__desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: #969799;
}
.page__actions {
  margin-top: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.page__pending {
  margin: 16px 0 0;
  font-size: 12px;
  color: #c8c9cc;
  text-align: center;
}
</style>