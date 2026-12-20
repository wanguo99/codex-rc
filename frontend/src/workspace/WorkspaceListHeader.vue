<script setup lang="ts">
import { ref } from 'vue'

defineProps<{ title: string; scanComplete: boolean }>()
const header = ref<HTMLElement | null>(null)
defineExpose({
  focusRail: () =>
    header.value?.querySelector<HTMLButtonElement>('.account-trigger')?.focus({ preventScroll: true }),
})
</script>

<template>
  <header ref="header" class="list-header">
    <slot name="account" />
    <div class="list-heading">
      <h2>{{ title }}</h2>
      <span v-if="scanComplete" role="status" class="scan-complete">扫描完成</span>
    </div>
    <slot name="actions" />
  </header>
</template>

<style scoped>
.scan-complete {
  flex: none;
  font-size: 12px;
  color: var(--success);
  white-space: nowrap;
}
</style>
