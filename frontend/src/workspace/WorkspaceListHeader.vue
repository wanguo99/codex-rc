<script setup lang="ts">
import { ref } from 'vue'

defineProps<{ title: string }>()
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
    </div>
    <slot name="actions" />
  </header>
</template>
