import { defineStore } from 'pinia'
import { ref } from 'vue'
import { apiClient } from '@/api/client'
import type { ConnectivityPhase, HealthProbeResult } from '@/types'

export const useConnectivityStore = defineStore('connectivity', () => {
  const phase = ref<ConnectivityPhase>('unknown')
  const lastResult = ref<HealthProbeResult | undefined>(undefined)

  let inflight: Promise<void> | undefined

  async function probe(): Promise<void> {
    if (inflight) {
      return inflight
    }
    phase.value = 'probing'
    inflight = (async () => {
      try {
        const result = await apiClient.probe()
        lastResult.value = result
        phase.value = result.reachable ? 'reachable' : 'unreachable'
      } catch {
        lastResult.value = { reachable: false, degraded: false }
        phase.value = 'unreachable'
      } finally {
        inflight = undefined
      }
    })()
    return inflight
  }

  return { phase, lastResult, probe }
})

/**
 * 注册浏览器环境信号监听：网络变化与前后台切换时重探连通性，
 * 但不改变当前页面与导航选中态（spec 5.4.1-1/3）。
 */
export function setupConnectivityListeners(): void {
  const store = useConnectivityStore()

  const reProbe = (): void => {
    void store.probe()
  }

  window.addEventListener('online', reProbe)
  window.addEventListener('offline', reProbe)
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      reProbe()
    }
  })

  reProbe()
}