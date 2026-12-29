<script setup lang="ts">
import { backdropDismiss } from '../browser/backdropDismiss'
import { useDialogFocus } from '../accessibility/dialogFocus'

const props = defineProps<{
  title: string
  closeLabel: string
  mobile: boolean
  busy?: boolean
  blocked?: boolean
}>()
const emit = defineEmits<{ close: [] }>()
const { trap } = useDialogFocus()

function close() {
  if (!props.busy && !props.blocked) emit('close')
}

const backdropEvents = backdropDismiss(close)
</script>

<template>
  <div class="workspace-panel-scrim" :class="{ 'mobile-panel': mobile }" v-on="backdropEvents">
    <section
      ref="dialog"
      class="dialog workspace-panel"
      role="dialog"
      :aria-modal="mobile || undefined"
      :aria-label="title"
      :inert="blocked"
      @keydown="mobile && trap($event)"
      @keydown.esc.stop="close"
    >
      <header class="dialog-header workspace-panel-header">
        <h2>{{ title }}</h2>
        <button
          class="icon-btn dialog-close"
          type="button"
          :aria-label="closeLabel"
          :disabled="busy"
          @click="close"
        >
          ×
        </button>
      </header>
      <slot name="tabs" />
      <div class="dialog-body workspace-panel-body"><slot /></div>
    </section>
  </div>
</template>

<style scoped>
.workspace-panel-scrim {
  position: absolute;
  inset: 0 0 0 var(--rail-width);
  z-index: 26;
  display: grid;
  place-items: center;
  padding: clamp(18px, 4vw, 56px);
  background: var(--backdrop);
}
.workspace-panel {
  width: min(100%, 1120px);
  height: min(100%, 780px);
  min-width: 0;
  max-height: 100%;
  box-shadow: var(--shadow-dialog);
}
.workspace-panel-header {
  flex: none;
  align-items: center;
  padding: 14px 24px;
}
.workspace-panel-body {
  flex: 1;
  padding: 20px 24px;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}
.workspace-panel-scrim.mobile-panel {
  inset: 0;
  padding: 10px;
}
.mobile-panel .workspace-panel-header,
.mobile-panel .workspace-panel-body {
  padding: 12px 14px;
}
</style>
