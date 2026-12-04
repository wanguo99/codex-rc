<script setup lang="ts">
import { ref } from 'vue'
withDefaults(
  defineProps<{
    title: string
    subtitle: string
    closeLabel: string
    hostClass?: string
    panelClass?: string
    disabled?: boolean
    dock?: boolean
  }>(),
  { dock: true },
)
const emit = defineEmits<{ close: [] }>()
const element = ref<HTMLElement | null>(null)
defineExpose({ element })
</script>
<template>
  <component
    :is="dock ? 'aside' : 'div'"
    :class="[dock ? 'interaction-dock-host' : 'central-inline-interaction', hostClass]"
  >
    <section
      ref="element"
      :class="[dock ? 'dialog interaction-dock' : 'central-interaction-inline', panelClass]"
      :role="dock ? 'region' : 'group'"
      :aria-label="title"
      :tabindex="dock ? -1 : undefined"
    >
      <header v-if="dock" class="dialog-header">
        <div>
          <h2>{{ title }}</h2>
          <p class="muted small">{{ subtitle }}</p>
        </div>
        <button
          type="button"
          class="dialog-close icon-btn"
          :aria-label="closeLabel"
          :title="closeLabel"
          :disabled="disabled"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div :class="dock ? 'dialog-body' : 'central-interaction-content'"><slot /></div>
      <footer v-if="dock" class="dialog-footer">
        <small class="muted">仅手动操作才会提交响应 · 面板内 Esc 关闭</small>
      </footer>
    </section>
  </component>
</template>

<style scoped>
.central-interaction-dialog .dialog-header,
.central-interaction-dialog .dialog-footer {
  flex: none;
}
.central-interaction-dialog .dialog-body,
.central-interaction-content {
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.central-inline-interaction {
  min-width: 0;
  max-height: min(42vh, 320px);
  overflow: auto;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.central-interaction-dialog .dialog-body {
  overflow-wrap: anywhere;
}
@media (max-width: 760px) {
  .central-interaction-dialog .dialog-header,
  .central-interaction-dialog .dialog-body,
  .central-interaction-dialog .dialog-footer {
    padding: 8px 10px;
  }
}
</style>
