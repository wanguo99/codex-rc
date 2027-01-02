<script setup lang="ts">
import PlanModeSwitch from './PlanModeSwitch.vue'
import type { ModeSwitch } from '../application/commands/usePlanMode'
import WorkingIndicator from '../WorkingIndicator.vue'
import type { ThreadSummary } from '../domain/session'
import type { Appearance } from '../appearance'

defineProps<{
  thread: ThreadSummary
  buttons: Appearance['chatButtons']
  retry?: string | null
  control: ModeSwitch
  notice: string
}>()
const emit = defineEmits<{ plan: [event: MouseEvent]; dismiss: [] }>()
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
      v-else-if="buttons.includes('plan') && (thread.proposalRevision || thread.proposalPending)"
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
    <PlanModeSwitch
      v-if="thread.attached && buttons.includes('planMode')"
      :thread="control.display ?? thread"
      :control="control"
    />
  </div>
</template>

<style scoped>
.composer-status,
.mode-note,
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
.composer-status:empty {
  display: none;
}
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
  margin-left: auto;
}
.mode-note {
  color: var(--muted);
}
.mode-note button {
  margin-left: auto;
  font-size: 20px;
  min-width: 44px;
}
</style>
