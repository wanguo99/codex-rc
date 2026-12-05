<script setup lang="ts" generic="T extends string">
const props = defineProps<{
  label: string
  tabs: readonly { id: T; label: string }[]
  active: T
  controls: string
  disabled?: boolean
}>()
const emit = defineEmits<{ select: [id: T] }>()

function move(event: KeyboardEvent) {
  const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End']
  if (props.disabled || !keys.includes(event.key)) return
  const count = props.tabs.length
  const current = props.tabs.findIndex((tab) => tab.id === props.active)
  const index =
    event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? count - 1
        : (current + (event.key === 'ArrowRight' ? 1 : count - 1)) % count
  const tab = props.tabs[index]
  if (!tab) return
  event.preventDefault()
  emit('select', tab.id)
  const buttons = (event.currentTarget as HTMLElement).querySelectorAll('button')
  buttons[index]?.focus()
}
</script>

<template>
  <div class="workspace-tabs" role="tablist" :aria-label="label" @keydown="move">
    <button
      v-for="tab in tabs"
      :id="controls + '-tab-' + tab.id"
      :key="tab.id"
      type="button"
      role="tab"
      :aria-controls="active === tab.id ? controls : undefined"
      :aria-selected="active === tab.id"
      :tabindex="active === tab.id ? 0 : -1"
      :disabled="disabled"
      @click="emit('select', tab.id)"
    >
      {{ tab.label }}
    </button>
  </div>
</template>

<style scoped>
.workspace-tabs {
  flex: none;
  display: flex;
  gap: 12px;
  padding-inline: 24px;
  border-bottom: 1px solid var(--border);
  overflow-x: auto;
  scrollbar-width: thin;
}
.workspace-tabs button {
  flex: none;
  padding: 10px 12px 9px;
  color: var(--muted);
  border-bottom: 2px solid transparent;
  white-space: nowrap;
}
.workspace-tabs button[aria-selected='true'] {
  color: var(--text);
  font-weight: 650;
  border-color: var(--accent);
}
.workspace-tabs button:hover:not(:disabled) {
  color: var(--text);
  background: var(--surface-soft);
}
.workspace-tabs button:focus-visible {
  outline-offset: -3px;
}
@media (max-width: 760px) {
  .workspace-tabs {
    gap: 4px;
    padding-inline: 14px;
  }
}
</style>
