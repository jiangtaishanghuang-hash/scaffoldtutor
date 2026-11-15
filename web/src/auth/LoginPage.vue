<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import { useAuthStore } from '@/stores/auth'
import { resolveRedirect } from '@/auth/redirect'
import type { Principal } from '@/stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const username = ref('')
const password = ref('')
const submitting = ref(false)
const checking = ref(true)

function hasTeacherRedirect(): boolean {
  const raw = route.query.redirect
  return typeof raw === 'string' && raw.startsWith('/teacher')
}

function forward(principal: Principal): void {
  if (principal.role === 'teacher') {
    const target = resolveRedirect(route.query.redirect)
    void router.replace(target ?? '/teacher/classes')
    return
  }
  if (hasTeacherRedirect()) {
    showToast('教师端仅限教师访问')
  }
  void router.replace('/task-board')
}

onMounted(async () => {
  if (auth.principal !== null) {
    forward(auth.principal)
    checking.value = false
    return
  }
  const result = await auth.loadPrincipal()
  if (result.ok && result.data) {
    forward(result.data)
    return
  }
  checking.value = false
})

async function onSubmit(): Promise<void> {
  if (submitting.value || checking.value) {
    return
  }
  const name = username.value.trim()
  if (name === '' || password.value === '') {
    showToast('请输入用户名和口令')
    return
  }
  submitting.value = true
  try {
    const result = await auth.login(name, password.value)
    if (result.ok && result.data) {
      password.value = ''
      forward(result.data)
      return
    }
    showToast(result.error?.message ?? '操作失败，请稍后重试')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-page__card">
      <h1 class="login-page__title">登录</h1>
      <p class="login-page__desc">使用账号进入学习系统</p>
      <template v-if="checking">
        <p class="login-page__checking">正在确认登录状态…</p>
      </template>
      <template v-else>
        <van-field
          v-model="username"
          label="用户名"
          placeholder="请输入用户名"
          autocomplete="username"
        />
        <van-field
          v-model="password"
          type="password"
          label="口令"
          placeholder="请输入口令"
          autocomplete="current-password"
          @keyup.enter="onSubmit"
        />
        <van-button
          type="primary"
          block
          round
          :loading="submitting"
          loading-text="登录中…"
          class="login-page__submit"
          @click="onSubmit"
        >
          登录
        </van-button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  min-height: 100dvh;
  box-sizing: border-box;
  padding: 24px;
  background: #f7f8fa;
}
.login-page__card {
  width: 100%;
  max-width: 420px;
  box-sizing: border-box;
  padding: 32px 28px;
  background: #fff;
  border: 1px solid #ebedf0;
  border-radius: 12px;
}
.login-page__title {
  margin: 0 0 8px;
  font-size: 24px;
  font-weight: 600;
  color: #323233;
}
.login-page__desc {
  margin: 0 0 24px;
  font-size: 14px;
  line-height: 1.6;
  color: #969799;
}
.login-page__checking {
  margin: 0;
  font-size: 14px;
  color: #969799;
}
.login-page__submit {
  margin-top: 24px;
}
</style>