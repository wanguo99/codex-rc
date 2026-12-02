<script setup lang="ts">
defineProps<{
  label: string
  count: number
  pending: number
  collapsed: boolean
  selected: boolean
  foldable: boolean
  ungrouped?: boolean
}>()
const emit = defineEmits<{ toggle: [] }>()
</script>
<template>
  <div class="group-header folder-header" :class="{ 'contains-current': selected && collapsed }">
    <button
      class="group-toggle folder-toggle"
      type="button"
      :aria-expanded="!collapsed"
      :disabled="!foldable"
      :aria-label="label + '，' + count + ' 个会话' + (pending ? '，' + pending + ' 个待处理' : '')"
      @click="emit('toggle')"
    >
      <svg
        class="folder-chevron"
        :class="{ folded: collapsed }"
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        stroke-width="1.6"
        aria-hidden="true"
      >
        <path d="m5 6 3 3 3-3" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <svg
        v-if="!ungrouped"
        class="folder-icon"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.65"
        aria-hidden="true"
      >
        <path
          d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"
          stroke-linejoin="round"
        />
      </svg>
      <svg
        v-else
        class="folder-icon"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.65"
        aria-hidden="true"
      >
        <path d="M4 8h16v10H4zM7 5h10M9 12h6" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <span class="folder-name" :title="label">{{ label }}</span>
      <small v-if="pending" class="folder-pending" :title="pending + ' 个待处理会话'"
        ><i class="red-dot" aria-hidden="true"></i>{{ pending }}</small
      >
      <small class="folder-count" :title="count + ' 个会话'">{{ count }}</small>
    </button>
  </div>
</template>
<style scoped>
.folder-header {
  margin: 4px 0 2px;
  padding: 0;
  border-radius: 8px;
  background: transparent;
  border: 1px solid transparent;
}
.folder-header.contains-current {
  border-color: var(--chat-agent-border);
  background: var(--chat-inset-bg);
}
.folder-toggle {
  display: flex;
  align-items: center;
  min-width: 0;
  text-align: left;
  gap: 7px;
  width: 100%;
  min-height: 36px;
  padding: 6px 9px;
  border-radius: 7px;
  font-size: 13px;
  color: var(--text);
  font-weight: 650;
}
.folder-toggle:not(:disabled):hover {
  background: var(--surface-soft);
}
.folder-toggle:disabled {
  opacity: 1;
  cursor: default;
}
.folder-chevron {
  width: 15px;
  height: 15px;
  flex: none;
  color: var(--muted);
  transition: transform 0.15s;
}
.folder-chevron.folded {
  transform: rotate(-90deg);
}
.folder-icon {
  width: 18px;
  height: 18px;
  flex: none;
  color: var(--muted);
}
.folder-name {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.folder-toggle .folder-count {
  min-width: 24px;
  text-align: right;
  color: var(--muted);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  font-weight: 500;
}
.folder-toggle .folder-pending {
  display: flex;
  align-items: center;
  flex: none;
  gap: 4px;
  color: var(--chat-diff-del-text);
  font-size: 11px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
@media (max-width: 760px) {
  .folder-toggle {
    min-height: 39px;
    padding: 7px 8px;
  }
}
</style>
