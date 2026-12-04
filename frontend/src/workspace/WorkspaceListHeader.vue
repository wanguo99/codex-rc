<script setup lang="ts">
import { ref } from 'vue'

defineProps<{
  title: string
  mobile: boolean
  railOpen: boolean
  searchOpen: boolean
  connected: boolean
  recovering: boolean
  connectionTitle: string
  scanTitle: string
  scanLabel: string
  scanning: boolean
  scanDisabled: boolean
}>()
const emit = defineEmits<{ openRail: []; toggleSearch: []; scan: [] }>()
const rail = ref<HTMLButtonElement | null>(null)
const search = ref<HTMLButtonElement | null>(null)
defineExpose({
  focusRail: () => rail.value?.focus({ preventScroll: true }),
  focusSearch: () => search.value?.focus({ preventScroll: true }),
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
    <button
      ref="search"
      type="button"
      class="outline list-search-toggle"
      :class="{ active: searchOpen }"
      :aria-expanded="searchOpen"
      :aria-label="searchOpen ? '关闭会话搜索' : '搜索会话'"
      :title="searchOpen ? '关闭会话搜索' : '搜索会话'"
      @click="emit('toggleSearch')"
    >
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
        <template v-if="!searchOpen">
          <circle cx="10.5" cy="10.5" r="6.5" />
          <path d="m15.5 15.5 4.5 4.5" stroke-linecap="round" />
        </template>
        <path v-else d="m6 6 12 12M18 6 6 18" stroke-linecap="round" />
      </svg>
    </button>
    <button
      type="button"
      class="scan-button"
      :title="scanTitle"
      :aria-label="scanLabel"
      :disabled="scanDisabled"
      @click="emit('scan')"
    >
      <span :class="{ spinning: scanning }" aria-hidden="true">↻</span>
    </button>
    <slot v-if="mobile && !railOpen" name="account" />
  </header>
</template>
