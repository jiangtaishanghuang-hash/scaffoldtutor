<script setup lang="ts">
import { useRouter } from 'vue-router'
import { showPendingTip } from '@/utils/tip'

const router = useRouter()

// 教师端没有独立入口页：这里给一个显式跳转，避免只能手输 URL。
function toTeacher(): void {
  void router.push({ path: '/login', query: { redirect: '/teacher/classes' } })
}
</script>

<template>
  <section class="page">
    <div class="page__intro">
      <h2 class="page__heading">我的</h2>
      <p class="page__desc">个人记忆、权限与导出能力将在后续任务中呈现于此。</p>
    </div>
    <div class="page__actions">
      <van-button type="primary" block round @click="showPendingTip('我的记忆')">
        我的记忆
      </van-button>
      <van-button type="default" block round @click="showPendingTip('数据导出')">
        数据导出
      </van-button>
      <van-button type="default" block round plain @click="toTeacher">
        教师端入口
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