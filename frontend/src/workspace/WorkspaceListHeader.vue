<script setup lang="ts">
import { ref } from 'vue'

defineProps<{
  title: string
  mobile: boolean
  railOpen: boolean
  connected: boolean
  recovering: boolean
  connectionTitle: string
}>()
const emit = defineEmits<{ openRail: [] }>()
const rail = ref<HTMLButtonElement | null>(null)
defineExpose({
  focusRail: () => rail.value?.focus({ preventScroll: true }),
})
</script>

<template>
  <header class="list-header">
    <button
      v-if="mobile"
      ref="rail"
      type="button"
      class="outline mobile-rail-trigger"
      aria-label="展开导航侧栏"
      :aria-expanded="railOpen"
      @click="emit('openRail')"
    >
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
        <path d="M4 6h16M4 12h16M4 18h16" stroke-linecap="round" />
      </svg>
    </button>
    <div class="list-heading">
      <h2>{{ title }}</h2>
      <span v-if="mobile" class="mobile-list-status" role="status" :title="connectionTitle">
        <span class="status-light" :class="{ online: connected && !recovering, waiting: recovering }"></span>
        <span>{{ recovering ? '重连中' : connected ? '已连接' : '未连接' }}</span>
      </span>
    </div>
  </header>
</template>
