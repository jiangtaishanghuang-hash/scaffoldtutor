import { defineStore } from 'pinia'
import { ref } from 'vue'
import {
  fetchCurrentUser,
  login as loginRequest,
  logout as logoutRequest,
  type CurrentUser
} from '@/api/auth'
import type { HttpResult } from '@/types'

export type Principal = CurrentUser

export const useAuthStore = defineStore('auth', () => {
  const principal = ref<Principal | null>(null)
  const checking = ref(false)

  async function loadPrincipal(): Promise<HttpResult<Principal>> {
    checking.value = true
    try {
      const result = await fetchCurrentUser()
      if (result.ok && result.data) {
        principal.value = result.data
      } else if (result.status === 401) {
        principal.value = null
      }
      return result
    } finally {
      checking.value = false
    }
  }

  async function login(
    username: string,
    password: string
  ): Promise<HttpResult<Principal>> {
    const result = await loginRequest(username, password)
    if (result.ok && result.data) {
      principal.value = result.data
    }
    return result
  }

  async function logout(): Promise<HttpResult<void>> {
    const result = await logoutRequest()
    if (result.ok) {
      principal.value = null
    }
    return result
  }

  function clear(): void {
    principal.value = null
  }

  return {
    principal,
    checking,
    loadPrincipal,
    login,
    logout,
    clear
  }
})