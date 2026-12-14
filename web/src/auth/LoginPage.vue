<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toastError, toastInfo } from '@/utils/toast'
import { useAuthStore } from '@/stores/auth'
import { resolveRedirect } from '@/auth/redirect'
import RippleLoader from '@/shared/components/RippleLoader.vue'
import type { Principal } from '@/stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const username = ref('')
const password = ref('')
const showPassword = ref(false)
const submitting = ref(false)
const checking = ref(true)

// 同一套前端，两个入口：8080 学生端，8081 教师端；仅做入口提示，不改变登录后的角色路由。
const portal = window.location.port === '8081' ? 'teacher' : 'student'
const portalLabel = portal === 'teacher' ? '教师端入口 · 8081' : '学生端入口 · 8080'
const demoHint =
  portal === 'teacher'
    ? '教师端演示账号：teacher1，本机口令：ChangeMe!2026。'
    : '学生端演示账号：student1，本机口令：ChangeMe!2026。'

function hasTeacherRedirect(): boolean {
  const raw = route.query.redirect
  return typeof raw === 'string' && raw.startsWith('/teacher')
}

function forward(principal: Principal): void {
  if (principal.role === 'teacher') {
    const target = resolveRedirect(route.query.redirect)
    void router.replace(target ?? '/teacher/workbench')
    return
  }
  if (hasTeacherRedirect()) {
    toastInfo('教师端仅限教师访问')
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
    toastInfo('请输入用户名和口令')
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
    toastError(result.error?.message ?? '操作失败，请稍后重试')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-page__inner">
      <header class="login-hero">
        <div class="login-brand st-anim-fade">
          <span class="login-brand__mark">学</span>
          <span class="login-brand__name">ScaffoldTutor</span>
        </div>
        <p class="login-portal st-anim-fade">{{ portalLabel }}</p>
        <h1 class="login-title st-anim-rise" style="--st-delay: 40ms">
          把学习计划，<br />一步一步走清楚
        </h1>
        <p class="login-sub st-anim-rise" style="--st-delay: 80ms">
          教师制定脚手架，学生按步执行；每一步都有提示、评价与路径调整。
        </p>
      </header>

      <svg
        class="login-illustration st-anim-pop"
        style="--st-delay: 120ms"
        viewBox="0 0 360 168"
        fill="none"
        aria-hidden="true"
        xmlns="http://www.w3.org/2000/svg"
      >
        <ellipse cx="180" cy="150" rx="132" ry="12" fill="#2878E5" opacity="0.1" />
        <rect x="46" y="44" width="268" height="92" rx="14" fill="#FFFFFF" />
        <rect x="46" y="44" width="268" height="92" rx="14" stroke="#A0CFFF" />
        <circle cx="82" cy="76" r="12" fill="#2878E5" opacity="0.16" />
        <path d="M82 69v9M77 82h10" stroke="#2878E5" stroke-width="3" stroke-linecap="round" />
        <rect x="106" y="62" width="118" height="10" rx="5" fill="#D9ECFF" />
        <rect x="106" y="82" width="168" height="8" rx="4" fill="#EDF2F7" />
        <rect x="106" y="98" width="86" height="8" rx="4" fill="#EDF2F7" />
        <rect x="210" y="94" width="84" height="26" rx="13" fill="#2878E5" />
        <path d="M234 107h20M248 101l6 6-6 6" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
        <circle cx="300" cy="60" r="16" fill="#67C23A" opacity="0.16" />
        <path d="M293 60l5 5 9-10" stroke="#67C23A" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
        <circle cx="62" cy="32" r="7" fill="#A0CFFF" />
        <circle cx="320" cy="112" r="5" fill="#A0CFFF" />
        <path d="M296 34l4 8 8 4-8 4-4 8-4-8-8-4 8-4 4-8Z" fill="#E6A23C" opacity="0.5" />
      </svg>

      <section class="login-card st-anim-rise" style="--st-delay: 160ms" aria-label="登录">
        <template v-if="checking">
          <p class="login-checking">正在确认登录状态…</p>
        </template>
        <form v-else class="login-form" @submit.prevent="onSubmit">
          <label class="st-field">
            <span class="st-field__label">用户名</span>
            <input
              v-model="username"
              class="st-input login-input"
              type="text"
              name="username"
              placeholder="请输入用户名"
              autocomplete="username"
              autofocus
            />
          </label>
          <label class="st-field">
            <span class="st-field__label">口令</span>
            <span class="login-password">
              <input
                v-model="password"
                class="st-input login-input login-password__input"
                :type="showPassword ? 'text' : 'password'"
                name="password"
                placeholder="请输入口令"
                autocomplete="current-password"
              />
              <button
                type="button"
                class="login-password__toggle"
                :aria-label="showPassword ? '隐藏口令' : '显示口令'"
                @click="showPassword = !showPassword"
              >
                <van-icon :name="showPassword ? 'eye-o' : 'closed-eye'" />
              </button>
            </span>
          </label>
          <button
            v-magnetic="8"
            class="st-btn login-submit"
            type="submit"
            :disabled="submitting"
          >
            <RippleLoader v-if="submitting" />
            {{ submitting ? '登录中…' : '登录' }}
          </button>
          <p class="login-hint">{{ demoHint }}</p>
        </form>
      </section>

      <footer class="login-foot">
        <span>ScaffoldTutor · 学习脚手架系统</span>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  min-height: 100dvh;
  padding: 32px 20px 16px;
  background:
    radial-gradient(1200px 620px at 15% 6%, #e6f2ff 0%, rgba(230, 242, 255, 0) 62%),
    radial-gradient(980px 520px at 88% 26%, #e9f8ee 0%, rgba(233, 248, 238, 0) 58%),
    #eaf2fe;
  background-size: 200% 200%, 200% 200%, 100% 100%;
  animation: login-aurora 22s ease-in-out infinite alternate;
}
/* 首屏极光：只动 background-position，合成层零成本，且 22s 慢到不抢注意力。 */
@keyframes login-aurora {
  from {
    background-position: 0% 0%, 100% 0%, 0 0;
  }
  to {
    background-position: 55% 45%, 45% 55%, 0 0;
  }
}
.login-page__inner {
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: 420px;
  margin: 0 auto;
}
.login-hero {
  padding-top: 8px;
}
.login-brand {
  display: flex;
  align-items: center;
  gap: 8px;
}
.login-brand__mark {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--st-primary);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
}
.login-brand__name {
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.3px;
  color: var(--st-primary);
}
.login-portal {
  display: inline-flex;
  align-items: center;
  margin: 12px 0 0;
  padding: 3px 9px;
  border: 1px solid #cfe4ff;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.72);
  color: #2878e5;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.4px;
}
.login-title {
  margin: 24px 0 10px;
  font-size: 28px;
  font-weight: 700;
  line-height: 1.35;
  color: var(--st-text-primary);
}
.login-sub {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--st-text-regular);
}
.login-illustration {
  display: block;
  width: 100%;
  max-width: 360px;
  margin: 12px auto 0;
}
.login-card {
  padding: 20px;
  border-radius: var(--st-radius-student);
  background: var(--st-bg-card);
  box-shadow: var(--st-shadow-card);
}
.login-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.login-checking {
  margin: 0;
  padding: 20px 0;
  color: var(--st-text-secondary);
  font-size: 13px;
  text-align: center;
}
.login-input {
  height: 46px;
  padding: 0 14px;
  border-radius: 12px;
  background: #f7f9fc;
  border-color: #e6eef7;
}
.login-password {
  position: relative;
  display: block;
}
.login-password__input {
  padding-right: 44px;
}
.login-password__toggle {
  position: absolute;
  top: 50%;
  right: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  padding: 0;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--st-text-secondary);
  font-size: 16px;
  transform: translateY(-50%);
  cursor: pointer;
}
.login-submit {
  margin-top: 4px;
  gap: 8px;
}
.login-hint {
  margin: 0;
  padding-top: 2px;
  color: var(--st-text-secondary);
  font-size: 12px;
  line-height: 1.6;
  text-align: center;
}
.login-foot {
  padding-top: 20px;
  color: #9bb4cc;
  font-size: 11px;
  text-align: center;
}
</style>
