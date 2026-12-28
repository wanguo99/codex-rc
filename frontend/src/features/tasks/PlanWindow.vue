<script setup lang="ts">
import { onMounted, useTemplateRef } from 'vue'

const props = defineProps<{ label: string; returnTo?: HTMLElement | null }>()
const emit = defineEmits<{ close: []; position: [value?: Record<string, string>] }>()
const panel = useTemplateRef<HTMLElement>('panel')

onMounted(() => {
  // The lazy chunk may arrive after the user has already returned to the composer.
  if (document.activeElement === document.body || document.activeElement === props.returnTo)
    panel.value?.focus({ preventScroll: true })
})

function move(x: number, y: number) {
  emit('position', { '--plan-x': x + 'px', '--plan-y': y + 'px' })
}
function dragHandle(event: Event) {
  const target = event.target as Element
  return !target.closest('button') && target.closest('.dialog-header')
}
function drag(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0 || !dragHandle(event)) return
  const el = event.currentTarget as HTMLElement
  const x = el.offsetLeft - event.clientX
  const y = el.offsetTop - event.clientY
  el.setPointerCapture(event.pointerId)
  // Firefox can start a native drag for a selection that crosses the title.
  // Suppress it only while this handle owns the pointer, not in the body.
  el.ondragstart = () => false
  el.onpointermove = (next) => {
    if (next.pointerId === event.pointerId) move(x + next.clientX, y + next.clientY)
  }
  el.onlostpointercapture = (end) => {
    if (end.pointerId === event.pointerId) el.onpointermove = el.onlostpointercapture = el.ondragstart = null
  }
}
function moveByKey(event: KeyboardEvent) {
  const el = event.currentTarget as HTMLElement
  const { key } = event
  if (key === 'Home') {
    emit('position')
  } else if (key.startsWith('Arrow')) {
    move(
      el.offsetLeft + (key === 'ArrowLeft' ? -24 : key === 'ArrowRight' ? 24 : 0),
      el.offsetTop + (key === 'ArrowUp' ? -24 : key === 'ArrowDown' ? 24 : 0),
    )
  } else return
  event.preventDefault()
}
</script>

<template>
  <div class="plan-layer">
    <section
      ref="panel"
      class="dialog plan-window"
      role="dialog"
      tabindex="0"
      :aria-label="label"
      aria-description="拖动标题栏移动浮窗。聚焦浮窗时可用方向键移动，Home 键复位。"
      @pointerdown="drag"
      @touchstart="dragHandle($event) && $event.preventDefault()"
      @keydown.self="moveByKey"
      @keydown.esc.stop.prevent="emit('close')"
    >
      <slot />
    </section>
  </div>
</template>

<style>
.plan-layer {
  position: fixed;
  z-index: 22;
  pointer-events: none;
  --top: max(8px, env(safe-area-inset-top));
  inset: calc(var(--app-top, 0px) + var(--top)) max(8px, env(safe-area-inset-right)) auto
    max(8px, env(safe-area-inset-left));
  height: calc(var(--app-height, 100dvh) - var(--top) - max(8px, env(safe-area-inset-bottom)));
}
.session-layers[inert]:not([aria-hidden]) .plan-layer {
  visibility: hidden;
}
.rc-keyboard-open .mobile-layout .plan-layer {
  max-height: max(72px, calc(var(--app-height) - var(--top) - 174px));
}
.plan-window {
  position: absolute;
  pointer-events: auto;
  --w: min(448px, 96%);
  --h: min(600px, max(160px, 58%), 100%);
  width: var(--w);
  height: var(--h);
  max-height: none;
  /* Resolve against the visible area again on rotation and keyboard changes. */
  left: clamp(0px, var(--plan-x, 100%), 100% - var(--w));
  top: clamp(0px, var(--plan-y, 60px), 100% - var(--h));
  box-shadow: var(--shadow-popup);
}
.plan-window .dialog-header {
  flex: none;
  align-items: center;
  padding: 8px 12px;
  gap: 8px;
  cursor: grab;
  touch-action: none;
  user-select: none;
}
.plan-window .dialog-header:active {
  cursor: grabbing;
}
.plan-window .dialog-header::before {
  content: '';
  flex: 0 0 10px;
  height: 20px;
  background: radial-gradient(circle, var(--muted) 1.2px, transparent 1.5px) 0 0 / 5px 5px;
}
.plan-window .dialog-body {
  padding: 12px;
  overscroll-behavior: contain;
}
/* Keep the chat toolbar reachable and use the rest of the safe area for reading. */
.mobile-layout .plan-layer:not(.compact-plan) .plan-window {
  --w: 100%;
  --h: max(min(100%, 160px), calc(100% - 52px));
}
.mobile-layout .plan-window .dialog-header {
  padding: 4px 8px;
  gap: 5px;
}
.mobile-layout .plan-window .dialog-header h2 {
  margin: 0;
  font-size: 16px;
}
.mobile-layout .plan-window .dialog-header .outline {
  padding-inline: 8px;
}
.mobile-layout .plan-window .dialog-body {
  padding: 8px;
  gap: 8px;
}
.mobile-layout .plan-window .task-card {
  padding: 8px;
  gap: 4px;
}
</style>
