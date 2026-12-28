<script setup lang="ts">
import { computed } from 'vue'
import type { ThreadSummary } from '../domain/session'
import type { ModeSwitch } from '../application/commands/usePlanMode'

const props = defineProps<{ thread: ThreadSummary; control: ModeSwitch; disabled?: boolean }>()
const locked = computed(() => props.disabled || !props.control.enabled)
</script>

<template>
  <label
    class="plan-mode"
    :class="{ active: thread.collaborationMode === 'plan', disabled: locked }"
    :title="
      !thread.modeRevision
        ? '无法核实原生设置，请在原终端核对模式。'
        : '切换会影响同一会话的其他客户端，保留当前草稿。'
    "
  >
    <input
      type="checkbox"
      aria-label="Plan 模式"
      :checked="thread.collaborationMode === 'plan'"
      :indeterminate="!thread.collaborationMode"
      :disabled="locked"
      @click.prevent="control.toggle()"
    />
    {{
      control.changing
        ? '切换中…'
        : thread.collaborationMode
          ? 'Plan 模式'
          : thread.modeRevision
            ? '启用 Plan'
            : 'Plan 待核对'
    }}
  </label>
</template>

<style scoped>
.plan-mode {
  flex: none;
  color: var(--text);
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  cursor: pointer;
  font-size: 13px;
}
.plan-mode input {
  width: 16px;
  height: 16px;
  margin: 0;
  accent-color: var(--chat-link);
}
.plan-mode.active {
  color: var(--chat-link);
  font-weight: 600;
}
.plan-mode.disabled:not(.active) {
  color: var(--muted);
}
.plan-mode.disabled {
  cursor: default;
}
</style>
