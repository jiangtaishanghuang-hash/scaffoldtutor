<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AppShell from '@/layout/AppShell.vue'

const route = useRoute()
const isBare = computed(() => route.meta.shell === 'bare')
const title = computed(() => (route.meta.title as string | undefined) ?? '')
</script>

<template>
  <router-view v-if="isBare" />
  <AppShell v-else :title="title">
    <!-- 学生端路由切换：淡入 + 8px 上移，离开只淡出不位移（避免两页同时动）。 -->
    <router-view v-slot="{ Component, route: current }">
      <Transition name="st-route" mode="out-in">
        <component :is="Component" :key="current.path" />
      </Transition>
    </router-view>
  </AppShell>
</template>
