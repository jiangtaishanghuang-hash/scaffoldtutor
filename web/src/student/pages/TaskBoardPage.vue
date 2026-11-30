<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import { apiClient } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { rememberTurn } from '@/stores/recentTurns'

const TOPIC_MAX_LENGTH = 500

const router = useRouter()
const auth = useAuthStore()
const topic = ref('')
const submitting = ref(false)
const ready = ref(false)

function toLogin(): void {
  void router.replace({ path: '/login', query: { redirect: '/task-board' } })
}

// 回合归属必须来自服务端签发的身份：后端会校验 payload.student_id
// 与登录用户一致，前端不允许再自报学号。
onMounted(async () => {
  if (auth.principal !== null) {
    ready.value = true
    return
  }
  const result = await auth.loadPrincipal()
  if (result.ok && result.data) {
    if (result.data.role === 'teacher') {
      showToast('教师账号请前往教师端')
      void router.replace('/teacher/classes')
      return
    }
    ready.value = true
    return
  }
  toLogin()
})

function validate(): string | null {
  const trimmed = topic.value.trim()
  if (trimmed === '') {
    return '请输入学习主题'
  }
  if (trimmed.length > TOPIC_MAX_LENGTH) {
    return '主题过长，请精简后重试'
  }
  return null
}

async function onSubmit(): Promise<void> {
  const principal = auth.principal
  if (principal === null) {
    toLogin()
    return
  }
  const error = validate()
  if (error) {
    showToast(error)
    return
  }
  if (submitting.value) {
    return
  }
  submitting.value = true
  try {
    const result = await apiClient.createTurn({
      studentId: principal.userId,
      topic: topic.value.trim()
    })
    if (result.ok && result.data) {
      rememberTurn(result.data.turnId, topic.value)
      void router.push(`/stream/${result.data.turnId}`)
    } else if (result.status === 401) {
      auth.clear()
      toLogin()
    } else {
      showToast(result.error?.message ?? '服务暂不可用，请稍后重试')
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <section class="page">
    <div class="page__intro">
      <h2 class="page__heading">任务台</h2>
      <p class="page__desc">输入一个学习主题，开启一段人机协同学习。</p>
    </div>
    <div class="page__form">
      <van-field
        v-model="topic"
        type="textarea"
        rows="4"
        autosize
        :maxlength="TOPIC_MAX_LENGTH"
        show-word-limit
        placeholder="例如：机器学习基础"
      />
      <van-button
        type="primary"
        block
        round
        :loading="submitting"
        :disabled="!ready"
        loading-text="提交中…"
        class="page__submit"
        @click="onSubmit"
      >
        开始学习
      </van-button>
    </div>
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
.page__form {
  margin-top: 24px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.page__submit {
  margin-top: 4px;
}
</style>