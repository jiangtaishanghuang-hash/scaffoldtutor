import { defineStore } from 'pinia'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { DEFAULT_ROUTE, keyFromPath } from '@/router'
import type { RouteKey } from '@/types'

export const useNavStore = defineStore('nav', () => {
  const route = useRoute()

  const activeKey = computed<RouteKey>(() => keyFromPath(route.path) ?? DEFAULT_ROUTE)

  return { activeKey }
})