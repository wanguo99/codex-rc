<script setup lang="ts">
import { useDialogFocus } from '../dialogFocus'
import type { LifecycleAction } from '../domain/lifecycle'
import type { ThreadSummary } from '../domain/session'

defineProps<{
  thread: ThreadSummary
  environment?: string
  archived: boolean
  actions: { kind: LifecycleAction; enabled: boolean }[]
  busy: boolean
  pending: string[]
  notice: string
  error: string
}>()
const emit = defineEmits<{ close: []; copyId: []; copyResume: []; action: [LifecycleAction]; check: [] }>()
const { dialog, trap } = useDialogFocus()
const labels: Record<LifecycleAction, string> = {
  rename: '重命名',
  archive: '归档',
  unarchive: '恢复归档',
  delete: '永久删除',
}
</script>

<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section
      ref="dialog"
      class="dialog session-management"
      role="dialog"
      aria-modal="true"
      aria-label="会话管理"
      @keydown="trap"
      @keydown.esc.stop="!busy && emit('close')"
    >
      <header class="dialog-header">
        <h2>会话管理</h2>
        <button
          class="icon-btn dialog-close"
          aria-label="关闭会话管理"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body">
        <strong>{{ thread.title }}</strong>
        <p class="muted small">{{ environment ? environment + ' · ' : '' }}{{ thread.cwd }}</p>
        <code class="mono">{{ thread.id }}</code>
        <div class="management-actions">
          <button class="outline" :disabled="busy" @click="emit('copyId')">复制会话 ID</button>
          <button v-if="!archived" class="outline" :disabled="busy" @click="emit('copyResume')">
            复制终端恢复命令
          </button>
        </div>
        <div v-if="actions.length" class="management-actions">
          <button
            v-for="action in actions"
            :key="action.kind"
            class="outline"
            :class="{ 'danger-text': action.kind === 'delete' }"
            :disabled="busy || !action.enabled || !!pending.length"
            @click="emit('action', action.kind)"
          >
            {{ labels[action.kind] }}
          </button>
        </div>
        <p v-if="notice" class="muted small" role="status">{{ notice }}</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <div v-if="pending.length" class="muted small" role="status">
          <p>操作结果待核对</p>
          <code v-for="id in pending" :key="id">{{ id }}</code>
          <button class="outline" :disabled="busy" @click="emit('check')">核对管理操作</button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.session-management {
  width: min(100%, 27rem);
}
.session-management .dialog-body {
  display: grid;
  gap: 8px;
  overflow-wrap: anywhere;
}
.management-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
</style>
