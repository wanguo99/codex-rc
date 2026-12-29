<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, useTemplateRef, useAttrs } from 'vue'
import { remember } from '../../shared/browser/planSize'

const props = defineProps<{ label: string; returnTo?: HTMLElement | null }>()
const emit = defineEmits<{ close: []; position: [value?: Record<string, string>] }>()
const panel = useTemplateRef<HTMLElement>('panel')

onMounted(() => {
  // The lazy chunk may arrive after the user has already returned to the composer.
  if (document.activeElement === document.body || document.activeElement === props.returnTo)
    panel.value?.focus({ preventScroll: true })
})

const attrs = useAttrs()
function move(x: number, y: number, size = attrs.style as Record<string, string>) {
  emit('position', { ...size, '--plan-x': x + 'px', '--plan-y': y + 'px' })
}
function resize(el: HTMLElement, w: number, h: number, right: number, top: number) {
  const layer = el.parentElement!
  const width = Math.min(layer.clientWidth, Math.max(320, w))
  const height = Math.min(layer.clientHeight, Math.max(210, h))
  move(Math.max(0, right - width), top, {
    '--plan-width': width + 'px',
    '--plan-height': height + 'px',
  })
}
function dragHandle(event: Event) {
  const target = event.target as Element
  return !target.closest('button') && target.closest('.dialog-header')
}
function containWheel(event: WheelEvent) {
  // At a scroll edge Firefox can chain a fixed panel's wheel to the page
  // even with overscroll-behavior: contain. Leave native scrolling intact.
  if (!event.deltaY || event.ctrlKey || event.metaKey || event.shiftKey || !event.cancelable) return
  const target = event.target
  if (!(target instanceof Element) || target.closest('select, textarea')) return
  const body = target.closest('.dialog-body')
  if (!body) return
  const edge =
    event.deltaY < 0 ? body.scrollTop <= 0 : body.scrollHeight - body.clientHeight - body.scrollTop < 1
  if (edge) event.preventDefault()
}
let gesture: number | undefined
let sizeRevision = 0
function cancelGesture() {
  // A reset takes precedence over both lostpointercapture and a pending
  // keyboard resize. Neither may repopulate storage after Home.
  sizeRevision++
  const el = panel.value
  if (el && gesture !== undefined) {
    el.onpointermove = el.onlostpointercapture = el.ondragstart = null
    if (el.hasPointerCapture(gesture)) el.releasePointerCapture(gesture)
  }
  gesture = undefined
}
onBeforeUnmount(cancelGesture)
function drag(event: PointerEvent) {
  const sizing = (event.target as Element).matches('.plan-grip')
  if (!event.isPrimary || event.button !== 0 || (!sizing && !dragHandle(event))) return
  const el = event.currentTarget as HTMLElement
  // Keep WebKit from starting a native title selection during pointer capture.
  if (event.pointerType === 'mouse') event.preventDefault()
  const x = el.offsetLeft - event.clientX
  const y = el.offsetTop - event.clientY
  const right = el.offsetLeft + el.offsetWidth
  const top = el.offsetTop
  const height = el.offsetHeight
  if (gesture !== undefined) return
  el.setPointerCapture(event.pointerId)
  gesture = event.pointerId
  // Firefox can start a native drag for a selection that crosses the title.
  // Suppress it only while this handle owns the pointer, not in the body.
  el.ondragstart = () => false
  el.onpointermove = (next) => {
    if (next.pointerId !== event.pointerId) return
    if (sizing) resize(el, right - x - next.clientX, height + next.clientY - event.clientY, right, top)
    else move(x + next.clientX, y + next.clientY)
  }
  el.onlostpointercapture = (end) => {
    if (end.pointerId !== event.pointerId) return
    if (sizing) remember(el.offsetWidth, el.offsetHeight)
    cancelGesture()
  }
}
function moveByKey(event: KeyboardEvent) {
  const el = event.currentTarget as HTMLElement
  const { key } = event
  if (key === 'Home') {
    cancelGesture()
    remember()
    emit('position')
  } else if (key.startsWith('Arrow')) {
    if (event.shiftKey) {
      resize(
        el,
        el.offsetWidth + (key === 'ArrowLeft' ? 24 : key === 'ArrowRight' ? -24 : 0),
        el.offsetHeight + (key === 'ArrowUp' ? -24 : key === 'ArrowDown' ? 24 : 0),
        el.offsetLeft + el.offsetWidth,
        el.offsetTop,
      )
      const revision = ++sizeRevision
      void nextTick(() => {
        if (revision === sizeRevision) remember(el.offsetWidth, el.offsetHeight)
      })
    } else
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
      aria-description="拖动标题栏移动浮窗。聚焦浮窗时可用方向键移动，拖动左下角或按 Shift 加方向键调整大小，Home 键复位。"
      @pointerdown="drag"
      @wheel="containWheel"
      @touchstart="dragHandle($event) && $event.preventDefault()"
      @keydown.self="moveByKey"
      @keydown.esc.stop.prevent="emit('close')"
    >
      <slot />
      <div class="plan-grip" title="拖动调整大小，Home 键复位" aria-hidden="true" />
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
  --w: min(var(--plan-width, min(448px, 96%)), 100%);
  --h: min(var(--plan-height, min(600px, max(160px, 58%))), 100%);
  width: var(--w);
  height: var(--h);
  max-height: none;
  /* Resolve against the visible area again on rotation and keyboard changes. */
  left: clamp(0px, var(--plan-x, 100%), 100% - var(--w));
  top: clamp(0px, var(--plan-y, 60px), 100% - var(--h));
  box-shadow: var(--shadow-popup);
}
.plan-grip {
  position: absolute;
  bottom: 0;
  left: 0;
  width: 24px;
  height: 24px;
  touch-action: none;
  cursor: nesw-resize;
  background: repeating-linear-gradient(45deg, var(--muted) 0 2px, var(--dialog-bg) 2px 5px);
  clip-path: polygon(0 0, 100% 100%, 0 100%);
}
.mobile-layout .compact-plan .plan-window {
  --w: min(448px, 96%);
  --h: min(600px, max(160px, 58%), 100%);
}
.mobile-layout .plan-grip {
  display: none;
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
