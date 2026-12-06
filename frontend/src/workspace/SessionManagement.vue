<script setup lang="ts">
import SessionMenuFrame from './SessionMenuFrame.vue'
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
  canViewRecords: boolean
  preferences?: { pinned: boolean; todo: boolean; hidden: boolean; busy: boolean; notice?: string }
  shortcuts?: boolean
}>()
const emit = defineEmits<{
  close: []
  copyId: []
  copyResume: []
  action: [LifecycleAction]
  check: []
  records: []
  pin: []
  todo: []
  hide: []
  tags: []
  shortcuts: []
}>()
const labels: Record<LifecycleAction, string> = {
  rename: '重命名',
  archive: '归档',
  unarchive: '恢复归档',
  delete: '永久删除',
}
</script>

<template>
  <SessionMenuFrame :title="thread.title" :busy="busy" @close="emit('close')">
    <p class="muted small">{{ environment ? environment + ' · ' : '' }}{{ thread.cwd }}</p>
    <code class="mono">{{ thread.id }}</code>
    <div class="menu-action-list menu-section">
      <button class="menu-action" :disabled="busy" @click="emit('copyId')">复制会话 ID</button>
      <button v-if="!archived" class="menu-action" :disabled="busy" @click="emit('copyResume')">
        复制终端恢复命令
      </button>
      <button v-if="canViewRecords" class="menu-action" :disabled="busy" @click="emit('records')">
        查看操作记录
      </button>
    </div>
    <div v-if="preferences || shortcuts" class="menu-action-list menu-section">
      <template v-if="preferences">
        <button class="menu-action" :disabled="busy || preferences.busy" @click="emit('pin')">
          {{ preferences.pinned ? '取消置顶' : '置顶会话' }}
        </button>
        <button
          v-if="!archived"
          class="menu-action"
          :disabled="busy || preferences.busy"
          @click="emit('todo')"
        >
          {{ preferences.todo ? '取消待办' : '标记为待办' }}
        </button>
        <button
          v-if="!archived"
          class="menu-action"
          :disabled="busy || preferences.busy || (thread.needsAttention && !preferences.hidden)"
          @click="emit('hide')"
        >
          {{ preferences.hidden ? '取消隐藏' : '隐藏会话' }}
        </button>
        <button class="menu-action" :disabled="busy || preferences.busy" @click="emit('tags')">
          编辑标签
        </button>
        <p v-if="preferences.notice" class="muted small">{{ preferences.notice }}</p>
      </template>
      <button v-if="shortcuts" class="menu-action" :disabled="busy" @click="emit('shortcuts')">
        快捷动作
      </button>
    </div>
    <div v-if="actions.length" class="menu-action-list menu-section">
      <button
        v-for="action in actions"
        :key="action.kind"
        class="menu-action"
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
      <button class="menu-action" :disabled="busy" @click="emit('check')">核对管理操作</button>
    </div>
  </SessionMenuFrame>
</template>
