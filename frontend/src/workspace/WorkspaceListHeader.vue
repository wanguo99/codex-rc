<script setup lang="ts">
import { ref } from 'vue'

defineProps<{
  title: string
  mobile: boolean
  railOpen: boolean
}>()
const emit = defineEmits<{ openRail: [] }>()
const rail = ref<HTMLButtonElement | null>(null)
const header = ref<HTMLElement | null>(null)
defineExpose({
  focusRail: () => rail.value?.focus({ preventScroll: true }),
  focusAccount: () =>
    header.value?.querySelector<HTMLButtonElement>('.account-trigger')?.focus({ preventScroll: true }),
})
</script>

<template>
  <header ref="header" class="list-header">
    <slot name="account" />
    <div class="list-heading">
      <h2>{{ title }}</h2>
    </div>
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
  </header>
</template>
