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
    <router-view />
  </AppShell>
</template>