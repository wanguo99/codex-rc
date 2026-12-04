<template>
  <div class="status-strip" role="group" aria-label="会话状态栏">
    <div v-if="$slots.primary" class="status-row status-row-primary"><slot name="primary" /></div>
    <div v-if="$slots.secondary" class="status-row status-row-secondary"><slot name="secondary" /></div>
  </div>
</template>
<style scoped>
.status-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 1px 10px;
  min-width: 0;
  width: 100%;
  box-sizing: border-box;
  flex: none;
  padding: 2px 10px;
  background: var(--surface-soft);
  border-top: 1px solid var(--border);
  color: var(--muted);
  font-size: 12px;
}
.status-row {
  display: flex;
  align-items: center;
  flex: 0 1 auto;
  min-width: 0;
  max-width: 100%;
  gap: 6px;
}
.status-row:empty {
  display: none;
}
.status-strip :deep(.status-control) {
  border: 0;
  background: transparent;
  color: inherit;
  font-size: inherit;
  line-height: 1.4;
  padding: 4px 5px;
  min-width: 0;
  min-height: 26px;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  border-radius: 4px;
}
.status-strip :deep(button.status-control) {
  cursor: pointer;
}
.status-strip :deep(button.status-control:hover:not(:disabled)) {
  background: var(--accent-bg);
}
.status-strip :deep(.context-control) {
  flex: 0 1 auto;
}
.status-strip :deep(.quota-control) {
  flex: 0 1 auto;
}
.status-strip :deep(.model-control) {
  flex: 0 2 auto;
}
.status-strip :deep(.permission-control) {
  flex: 0 1 auto;
}
.status-strip :deep(.status-branch) {
  flex: 0 10 auto;
}
@media (max-width: 760px) {
  .status-strip {
    gap: 0 6px;
    padding: 1px 4px max(1px, env(safe-area-inset-bottom));
    font-size: 11px;
  }
  .status-row {
    gap: 3px;
  }
  .status-strip :deep(.status-control) {
    padding: 3px 4px;
  }
}
</style>
