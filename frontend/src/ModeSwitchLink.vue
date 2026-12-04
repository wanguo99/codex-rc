<script setup lang="ts">
import { computed } from 'vue'
import type { DeploymentMode } from './domain/scope'

const props = defineProps<{ to: DeploymentMode; compact?: boolean }>()
const modeName = computed(() => (props.to === 'central' ? 'Central' : 'Local'))
const label = computed(() => '切换到 ' + modeName.value)
</script>

<template>
  <a
    class="outline mode-switch-link"
    :class="{ 'mode-switch-row': !compact }"
    :href="to === 'central' ? '/central/' : '/?mode=local'"
    :aria-label="label"
  >
    {{ compact ? modeName : label }}
  </a>
</template>

<style scoped>
.mode-switch-link {
  display: inline-flex;
  align-items: center;
  min-height: 34px;
  padding: 4px 8px;
  background: var(--panel);
  color: var(--text);
  text-decoration: none;
  white-space: nowrap;
}
.mode-switch-row {
  align-self: flex-end;
  flex: none;
  margin: 0 var(--session-control-gutter) 6px;
}
.mode-switch-link:hover {
  background: var(--surface-soft);
}
</style>
