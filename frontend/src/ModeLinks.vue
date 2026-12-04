<script setup lang="ts">
import type { DeploymentMode } from './domain/scope'

defineProps<{ mode: DeploymentMode }>()
</script>

<template>
  <nav class="mode-links" aria-label="选择运行模式">
    <a href="/central/" :aria-current="mode === 'central' ? 'page' : undefined">Central</a>
    <a href="/?mode=local" :aria-current="mode === 'local' ? 'page' : undefined">Local</a>
  </nav>
</template>

<style scoped>
.mode-links {
  display: flex;
  gap: 6px;
  margin: 12px 0;
}
.mode-links a {
  flex: 1;
  padding: 8px;
  text-align: center;
  border: 1px solid var(--border);
  border-radius: 8px;
  color: var(--text);
  text-decoration: none;
}
.mode-links a:hover,
.mode-links a[aria-current='page'] {
  background: var(--surface-soft);
}
.mode-links a[aria-current='page'] {
  border-color: currentColor;
  font-weight: 700;
}
</style>
