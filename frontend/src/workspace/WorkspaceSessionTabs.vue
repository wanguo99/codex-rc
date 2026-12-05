<script setup lang="ts">
defineProps<{ pending: boolean; pendingCount: number }>()
const emit = defineEmits<{ select: [view: 'all' | 'attention'] }>()
</script>

<template>
  <nav class="session-view-tabs" aria-label="会话列表视图">
    <button type="button" :aria-pressed="!pending" @click="emit('select', 'all')">所有会话</button>
    <button
      type="button"
      aria-label="待处理会话"
      :aria-description="pendingCount ? pendingCount + ' 个待处理会话' : undefined"
      :aria-pressed="pending"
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
  grid-template-columns: repeat(2, minmax(0, 1fr));
  flex: none;
  gap: 4px;
  padding: 6px 8px max(6px, env(safe-area-inset-bottom));
  border-top: 1px solid var(--border);
  background: var(--panel);
}
.session-view-tabs button {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 6px;
  min-height: 40px;
  padding: 6px;
  color: var(--muted);
  border-radius: 7px;
  font-size: 13px;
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
  padding: 1px 5px;
  color: #fff;
  background: #a33648;
  border-radius: 8px;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
</style>
