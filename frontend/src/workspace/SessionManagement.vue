<script setup lang="ts">
import { computed } from 'vue'
import SessionMenuFrame from './SessionMenuFrame.vue'
import type { LifecycleAction } from '../domain/lifecycle'
import type { ThreadSummary } from '../domain/session'

const props = defineProps<{
  anchor?: HTMLElement | null
  thread: ThreadSummary
  environment?: string
  archived: boolean
  actions: { kind: LifecycleAction; enabled: boolean }[]
  busy: boolean
  pending: string[]
  notice: string
  error: string
  canViewRecords: boolean
  canCopy: boolean
  fullscreen: boolean
  canInspect: boolean
  preferences?: { pinned: boolean; busy: boolean; notice?: string }
  shortcuts?: boolean
}>()
const emit = defineEmits<{
  fullscreen: []
  close: []
  copyId: []
  copyResume: []
  inspect: ['search' | 'details']
  action: [LifecycleAction]
  check: []
  records: []
  pin: []
  shortcuts: []
}>()
const labels: Record<LifecycleAction, string> = {
  rename: '重命名',
  archive: '归档',
  unarchive: '恢复归档',
  delete: '永久删除',
}
const organizationActions = computed(() => props.actions.filter((action) => action.kind !== 'delete'))
const deletion = computed(() => props.actions.find((action) => action.kind === 'delete'))
</script>

<template>
  <SessionMenuFrame
    :title="thread.title"
    :environment="environment"
    :cwd="thread.cwd"
    :anchor="anchor"
    :busy="busy"
    @close="emit('close')"
  >
    <div class="menu-primary" :class="{ 'with-resume': !archived }" role="group" aria-label="查看与复制">
      <button
        type="button"
        class="menu-action"
        :disabled="busy || !canCopy"
        @click="archived ? emit('copyId') : emit('copyResume')"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <rect x="8" y="8" width="12" height="12" rx="2" />
          <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
        </svg>
        {{ archived ? '复制会话 ID' : '复制终端恢复命令' }}
      </button>
      <button v-if="canInspect" type="button" class="menu-action" @click="emit('fullscreen')">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <path v-if="fullscreen" d="M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6" />
          <path v-else d="M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6" />
        </svg>
        {{ fullscreen ? '退出全屏' : '窗口内全屏' }}
      </button>
      <button
        v-if="canInspect"
        type="button"
        class="menu-action"
        :disabled="busy"
        @click="emit('inspect', 'search')"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <circle cx="10.5" cy="10.5" r="6.5" />
          <path d="m15 15 5 5" stroke-linecap="round" />
        </svg>
        查找消息
      </button>
      <button
        v-if="canInspect"
        type="button"
        class="menu-action"
        :disabled="busy"
        @click="emit('inspect', 'details')"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <circle cx="12" cy="12" r="8" />
          <path d="M12 11v5m0-8h.01" stroke-linecap="round" />
        </svg>
        会话详情
      </button>
    </div>
    <div
      v-if="!archived || canViewRecords || shortcuts"
      class="menu-action-list menu-section"
      role="group"
      aria-label="会话工具"
    >
      <button
        v-if="!archived"
        type="button"
        class="menu-action"
        :disabled="busy || !canCopy"
        @click="emit('copyId')"
      >
        复制会话 ID
      </button>
      <button
        v-if="canViewRecords"
        type="button"
        class="menu-action"
        :disabled="busy"
        @click="emit('records')"
      >
        查看操作记录
      </button>
      <button v-if="shortcuts" type="button" class="menu-action" :disabled="busy" @click="emit('shortcuts')">
        快捷动作
      </button>
    </div>
    <div
      v-if="preferences || organizationActions.length"
      class="menu-action-list menu-section"
      role="group"
      aria-label="整理会话"
    >
      <button
        v-if="preferences"
        type="button"
        class="menu-action"
        :disabled="busy || preferences.busy"
        @click="emit('pin')"
      >
        {{ preferences.pinned ? '取消置顶' : '置顶会话' }}
      </button>
      <button
        v-for="action in organizationActions"
        :key="action.kind"
        type="button"
        class="menu-action"
        :disabled="busy || !action.enabled || !!pending.length"
        @click="emit('action', action.kind)"
      >
        {{ labels[action.kind] }}
      </button>
    </div>
    <p v-if="preferences?.notice" class="menu-feedback muted small">{{ preferences.notice }}</p>
    <p v-if="notice" class="menu-feedback muted small" role="status">{{ notice }}</p>
    <p v-if="error" class="menu-feedback error" role="alert">{{ error }}</p>
    <div v-if="pending.length" class="menu-feedback muted small" role="status">
      <p>{{ busy ? '正在等待操作回执…' : '操作结果待核对' }}</p>
      <code v-for="id in pending" :key="id">{{ id }}</code>
      <button type="button" class="menu-action" :disabled="busy" @click="emit('check')">核对管理操作</button>
    </div>
    <div v-if="deletion" class="menu-section">
      <button
        type="button"
        class="menu-action menu-danger"
        :disabled="busy || !!pending.length || !deletion.enabled"
        @click="emit('action', 'delete')"
      >
        {{ labels.delete }}
      </button>
    </div>
  </SessionMenuFrame>
</template>

<style scoped>
.menu-primary,
.menu-action-list {
  display: grid;
  gap: 6px;
}
.menu-primary {
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
}
.menu-primary.with-resume {
  grid-template-columns: minmax(0, 1.4fr);
}
.menu-action-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.menu-section {
  border-top: 1px solid var(--border);
  margin-top: 8px;
  padding-top: 8px;
}
.menu-action {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 38px;
  padding: 7px 9px;
  border-radius: 8px;
  color: var(--text);
  font-size: 13px;
  text-align: left;
  overflow-wrap: anywhere;
}
.menu-primary .menu-action {
  flex-direction: column;
  justify-content: center;
  min-height: 62px;
  padding: 6px 4px;
  background: var(--surface-soft);
  text-align: center;
}
.menu-primary svg {
  width: 18px;
  height: 18px;
  color: var(--chat-link);
}
.menu-action:hover:not(:disabled),
.menu-action:focus-visible {
  color: var(--accent);
  background: var(--accent-bg);
}
.menu-action:disabled {
  opacity: 0.55;
}
.menu-danger {
  width: 100%;
  color: var(--danger);
}
.menu-danger:hover:not(:disabled),
.menu-danger:focus-visible {
  background: var(--danger-bg);
  color: var(--danger);
}
.menu-feedback {
  margin: 7px 9px 0;
  overflow-wrap: anywhere;
}
@media (max-width: 760px) {
  .menu-action {
    min-height: 44px;
  }
}
</style>
