<script setup lang="ts">
defineProps<{ view: 'all' | 'directory' | 'attention'; pendingCount: number; disabled?: boolean }>()
const emit = defineEmits<{ select: [view: 'all' | 'directory' | 'attention'] }>()
</script>

<template>
  <nav class="session-view-tabs" aria-label="会话列表视图">
    <button type="button" :disabled="disabled" :aria-pressed="view === 'all'" @click="emit('select', 'all')">
      所有会话
    </button>
    <button
      type="button"
      :disabled="disabled"
      :aria-pressed="view === 'directory'"
      @click="emit('select', 'directory')"
    >
      目录列表
    </button>
    <button
      type="button"
      aria-label="待处理会话"
      :aria-description="pendingCount ? pendingCount + ' 个待处理会话' : undefined"
      :aria-pressed="view === 'attention'"
      :disabled="disabled"
      @click="emit('select', 'attention')"
    >
      待处理会话
      <span v-if="pendingCount" class="session-view-count" aria-hidden="true">{{
        pendingCount > 99 ? '99+' : pendingCount
      }}</span>
    </button>
  </nav>
</template>

<style scoped>
.session-view-tabs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  flex: none;
  gap: 4px;
  padding: 6px 8px max(6px, env(safe-area-inset-bottom));
  border-top: 1px solid var(--border);
  background: var(--panel);
}
.session-view-tabs button {
  display: flex;
  position: relative;
  min-width: 0;
  justify-content: center;
  align-items: center;
  gap: 3px;
  min-height: 40px;
  padding: 5px 2px;
  white-space: nowrap;
  color: var(--muted);
  border-radius: 7px;
  font-size: 12px;
}
.session-view-tabs button[aria-pressed='true'] {
  background: var(--accent-bg);
  color: var(--text);
  font-weight: 650;
}
.session-view-tabs button:hover:not([aria-pressed='true']) {
  background: var(--surface-soft);
}
.session-view-count {
  position: absolute;
  top: 1px;
  right: 2px;
  padding: 0 4px;
  line-height: 13px;
  color: var(--on-danger);
  background: var(--danger-solid);
  border-radius: 8px;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
}
</style>
