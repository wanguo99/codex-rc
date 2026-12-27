<script setup lang="ts">
import { backdropDismiss } from '../backdropDismiss'
import { onBeforeUnmount, onMounted, ref, watch, type CSSProperties } from 'vue'
import { useDialogFocus } from '../dialogFocus'
import { createFrameScheduler, observeViewport, viewportBounds } from '../viewport'

const props = defineProps<{
  title: string
  environment: string
  cwd?: string
  anchor?: HTMLElement | null
  coveredBy?: HTMLButtonElement
  busy?: boolean
  editing?: boolean
}>()
const emit = defineEmits<{ close: [] }>()
const { dialog, trap } = useDialogFocus()
watch(
  () => props.coveredBy,
  (trigger, previous) => {
    if (!trigger && previous) {
      // Another device can remove or reorder this shortcut while the task is open.
      const target =
        previous.isConnected && !previous.disabled
          ? previous
          : dialog.value?.querySelector<HTMLButtonElement>('.dialog-close')
      target?.focus({ preventScroll: true })
    }
  },
  { flush: 'post' },
)
const placement = ref<CSSProperties>()
function place() {
  const anchor = props.anchor
  if (!anchor?.isConnected) {
    placement.value = undefined
    return
  }
  const view = viewportBounds()
  const rect = anchor.getBoundingClientRect()
  const width = Math.min(360, Math.max(0, view.width - 24))
  const bottom = view.top + view.height - 12
  const top = Math.max(view.top + 12, Math.min(rect.bottom + 8, bottom - Math.min(280, view.height * 0.75)))
  const left = Math.max(view.left + 12, Math.min(rect.right - width, view.left + view.width - width - 12))
  placement.value = {
    left: left + 'px',
    top: top + 'px',
    width: width + 'px',
    maxHeight: bottom - top + 'px',
  }
}
const frame = createFrameScheduler(place)
let stopObserving: (() => void) | undefined
onMounted(() => {
  place()
  stopObserving = observeViewport(frame.schedule, 'capture')
})
watch(() => props.anchor, place, { flush: 'post' })
onBeforeUnmount(() => {
  stopObserving?.()
  frame.cancel()
})

const backdropEvents = backdropDismiss(() => !props.busy && emit('close'))
</script>

<template>
  <div
    class="modal-scrim session-menu-scrim"
    :inert="!!coveredBy"
    :aria-hidden="coveredBy ? true : undefined"
    :class="{ 'session-menu-anchored': placement, 'session-menu-editing': editing }"
    v-on="backdropEvents"
  >
    <section
      ref="dialog"
      class="dialog session-menu-dialog"
      :style="placement"
      role="dialog"
      aria-modal="true"
      aria-label="会话管理"
      @keydown="trap"
      @keydown.esc.stop.prevent="!busy && emit('close')"
    >
      <header class="dialog-header">
        <div class="menu-context">
          <h2 :title="title">{{ title }}</h2>
          <p :title="environment">{{ environment }}</p>
          <p v-if="cwd" class="menu-session-directory" dir="auto">{{ cwd }}</p>
        </div>
        <button
          type="button"
          class="dialog-close icon-btn"
          title="关闭会话管理"
          aria-label="关闭会话管理"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body session-menu-body"><slot /></div>
    </section>
  </div>
</template>

<style>
.session-menu-dialog {
  width: min(100%, 360px);
  border-radius: 14px;
}
.session-menu-anchored {
  background: color-mix(in srgb, var(--surface) 22%, transparent);
  backdrop-filter: none;
}
.session-menu-anchored .session-menu-dialog {
  position: fixed;
  box-shadow: var(--shadow-popup);
}
.session-menu-dialog .dialog-header {
  flex: none;
  padding: 9px 12px;
}
.menu-context p {
  margin: 0;
  font-size: 12px;
  color: var(--muted);
}
.menu-session-directory {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  user-select: text;
}
.menu-context {
  grid-template-columns: minmax(0, 1fr);
  max-height: min(34dvh, 142px);
  overflow-y: auto;
  grid-auto-rows: max-content;
  display: grid;
  gap: 3px;
  min-width: 0;
}
.session-menu-dialog h2 {
  margin: 0;
  font-size: 16px;
}
.menu-context h2,
.menu-context p:first-of-type {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.session-menu-body {
  padding: 10px;
  overscroll-behavior-y: contain;
}
@media (max-height: 700px) {
  .session-menu-dialog .dialog-header {
    padding-block: 7px;
  }
  .menu-context {
    gap: 1px;
    line-height: 1.3;
  }
  .session-menu-body {
    padding-block: 6px;
  }
}
.mobile-layout .session-menu-scrim {
  padding: 14px;
  /* Keep two rows of shortcuts within thumb reach, including on long screens. */
  padding-bottom: max(14px, env(safe-area-inset-bottom), min(16dvh, calc(var(--app-height, 100dvh) - 510px)));
  align-items: end;
  backdrop-filter: none;
}
.mobile-layout .session-menu-scrim.session-menu-editing {
  padding-bottom: max(14px, env(safe-area-inset-bottom));
}
.mobile-layout .session-menu-dialog {
  width: 100%;
  max-width: 340px;
  max-height: min(100%, calc(var(--app-height, 100dvh) - 32px));
  border-radius: 16px;
}
.mobile-layout .session-menu-dialog .dialog-close {
  min-width: 44px;
  min-height: 44px;
}
</style>
