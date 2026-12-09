<script setup lang="ts">
defineProps<{ view: 'all' | 'active' | 'directory'; disabled?: boolean }>()
const emit = defineEmits<{ select: [view: 'all' | 'active' | 'directory'] }>()
</script>

<template>
  <nav class="session-view-tabs" aria-label="会话列表视图">
    <button type="button" :disabled="disabled" :aria-pressed="view === 'all'" @click="emit('select', 'all')">
      全部会话
    </button>
    <button
      type="button"
      :disabled="disabled"
      :aria-pressed="view === 'active'"
      @click="emit('select', 'active')"
    >
      活跃会话
    </button>
    <button
      type="button"
      :disabled="disabled"
      :aria-pressed="view === 'directory'"
      @click="emit('select', 'directory')"
    >
      目录列表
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
@media (max-width: 760px) {
  .session-view-tabs {
    position: sticky;
    bottom: 0;
    background: var(--browser-chrome);
    padding-inline: max(8px, env(safe-area-inset-left)) max(8px, env(safe-area-inset-right));
  }
}
.session-view-tabs button {
  display: flex;
  min-width: 0;
  justify-content: center;
  align-items: center;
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
</style>
