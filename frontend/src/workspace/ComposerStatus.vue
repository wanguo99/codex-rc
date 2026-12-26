<script setup lang="ts">
import WorkingIndicator from '../WorkingIndicator.vue'
import type { ThreadSummary } from '../domain/session'

defineProps<{
  thread: ThreadSummary
  retry?: string | null
  enabled: boolean
  changing: boolean
  notice: string
}>()
const emit = defineEmits<{ toggle: []; plan: [event: MouseEvent]; dismiss: [] }>()
</script>

<template>
  <div v-if="notice" class="mode-note small" role="status">
    {{ notice }}
    <button type="button" aria-label="关闭模式提示" @click="emit('dismiss')">×</button>
  </div>
  <div v-if="thread.activeTurnId || thread.attached" class="composer-status">
    <WorkingIndicator
      v-if="thread.activeTurnId"
      :started-at="thread.activeTurnStartedAt"
      :retry-progress="retry"
    />
    <button
      v-else-if="thread.proposalRevision || thread.proposalPending"
      class="view-plan"
      type="button"
      @click="emit('plan', $event)"
    >
      <svg
        width="17"
        height="17"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.8"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="m3 6 2 2 4-4m3 2h9M3 13l2 2 4-4m3 2h9M3 20h18" />
      </svg>
      {{ thread.proposalPending ? '方案整理中' : '查看计划' }}
    </button>
    <label
      v-if="thread.attached"
      class="plan-mode"
      :class="{ active: thread.collaborationMode === 'plan', disabled: !enabled }"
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
        :disabled="!enabled"
        @click.prevent="emit('toggle')"
      />
      {{
        changing
          ? '切换中…'
          : thread.collaborationMode
            ? 'Plan 模式'
            : thread.modeRevision
              ? '启用 Plan'
              : 'Plan 待核对'
      }}
    </label>
  </div>
</template>

<style scoped>
.composer-status,
.mode-note,
.plan-mode,
.view-plan {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 6px;
}
.composer-status .working {
  margin: 0;
  min-width: 0;
}
.plan-mode,
.view-plan,
.mode-note button {
  cursor: pointer;
  min-height: 44px;
  font-size: 13px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--chat-link);
}
.plan-mode {
  flex: none;
  margin-left: auto;
  color: var(--text);
  padding-left: 6px;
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
.plan-mode.disabled:not(.active),
.mode-note {
  color: var(--muted);
}
.plan-mode.disabled {
  cursor: default;
}
.mode-note button {
  margin-left: auto;
  font-size: 20px;
  min-width: 44px;
}
</style>
