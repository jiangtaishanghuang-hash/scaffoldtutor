<script setup lang="ts">
import { useRouter } from 'vue-router'
import { TEACHER_DEFAULT_PATH } from '@/teacher/routes'

const router = useRouter()

function onBack(): void {
  void router.replace(TEACHER_DEFAULT_PATH)
}
</script>

<template>
  <section class="teacher-not-found">
    <h2 class="teacher-not-found__title">页面不存在</h2>
    <p class="teacher-not-found__desc">
      你访问的教师端页面不存在，可返回班级总览继续操作。
    </p>
    <van-button type="primary" round @click="onBack">
      返回班级总览
    </van-button>
  </section>
</template>

<style scoped>
.teacher-not-found {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  min-height: 320px;
  text-align: center;
}
.teacher-not-found__title {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: #323233;
}
.teacher-not-found__desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: #969799;
}
</style>