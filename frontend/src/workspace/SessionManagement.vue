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
  canInspect: boolean
  preferences?: { pinned: boolean; busy: boolean; notice?: string }
  shortcuts?: boolean
}>()
const emit = defineEmits<{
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
const icons: Record<LifecycleAction, string> = {
  rename: 'M4 16 16 4l4 4L8 20H4zM13 7l4 4',
  archive: 'M3 4h18v5H3zM5 9v11h14V9M10 13h4',
  unarchive: 'M3 4h18v5H3zM5 9v11h14V9M12 17v-5m-3 3 3-3 3 3',
  delete: 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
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
    <div class="menu-grid">
      <div class="menu-primary" role="group" aria-label="查看与复制">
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
        class="menu-action-list"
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
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 9h15M4 15h15M10 4 7 20M17 4l-3 16" /></svg
          >复制会话 ID
        </button>
        <button
          v-if="canViewRecords"
          type="button"
          class="menu-action"
          :disabled="busy"
          @click="emit('records')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2" /></svg
          >查看操作记录
        </button>
        <button
          v-if="shortcuts"
          type="button"
          class="menu-action"
          :disabled="busy"
          @click="emit('shortcuts')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 2 4 14h7l-1 8 10-12h-7z" /></svg>快捷动作
        </button>
      </div>
      <div
        v-if="preferences || organizationActions.length"
        class="menu-action-list"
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
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3h8l-1 7 4 4H5l4-4zM12 14v7" /></svg
          >{{ preferences.pinned ? '取消置顶' : '置顶会话' }}
        </button>
        <button
          v-for="action in organizationActions"
          :key="action.kind"
          type="button"
          class="menu-action"
          :disabled="busy || !action.enabled || !!pending.length"
          @click="emit('action', action.kind)"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="icons[action.kind]" /></svg
          >{{ labels[action.kind] }}
        </button>
      </div>
    </div>
    <p v-if="preferences?.notice" class="menu-feedback muted small">{{ preferences.notice }}</p>
    <p v-if="notice" class="menu-feedback muted small" role="status">{{ notice }}</p>
    <p v-if="error" class="menu-feedback error" role="alert">{{ error }}</p>
    <div v-if="pending.length" class="menu-feedback muted small" role="status">
      <p>{{ busy ? '正在等待操作回执…' : '操作结果待核对' }}</p>
      <code v-for="id in pending" :key="id">{{ id }}</code>
      <button type="button" class="menu-action" :disabled="busy" @click="emit('check')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11a8 8 0 1 1 2 6M4 5v6h6" /></svg>核对管理操作
      </button>
    </div>
    <div v-if="deletion" class="menu-section">
      <button
        type="button"
        class="menu-action menu-danger"
        :disabled="busy || !!pending.length || !deletion.enabled"
        @click="emit('action', 'delete')"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.delete" /></svg>{{ labels.delete }}
      </button>
    </div>
  </SessionMenuFrame>
</template>

<style scoped>
.menu-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.menu-primary,
.menu-action-list {
  display: contents;
}
.menu-primary button:first-child {
  grid-column: 1/-1;
  background: var(--accent-bg);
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
  justify-content: center;
  min-height: 44px;
  border: 1px solid var(--border);
  background: var(--surface-soft);
  padding: 6px 3px;
  border-radius: 8px;
  color: var(--text);
  font-size: 13px;
  text-align: left;
  overflow-wrap: anywhere;
}
.menu-action svg {
  flex: none;
  width: 17px;
  height: 17px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.menu-action:not(.menu-danger) svg {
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
</style>
