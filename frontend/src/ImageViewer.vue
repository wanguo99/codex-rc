<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { backdropDismiss } from './shared/browser/backdropDismiss'

defineProps<{ src: string; history?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const backdrop = backdropDismiss(() => emit('close'))
const stage = ref<HTMLElement>()
const photo = ref<HTMLImageElement>()
const closer = ref<HTMLButtonElement>()
const scale = ref(1)
const x = ref(0)
const y = ref(0)
const maxZoom = 8
type Point = { x: number; y: number }
const pointers = new Map<number, Point>()
function reset() {
  pointers.clear()
  scale.value = 1
  x.value = y.value = 0
}
const observer = new ResizeObserver(reset)
onMounted(() => {
  observer.observe(stage.value!)
  closer.value?.focus({ preventScroll: true })
})
onUnmounted(() => observer.disconnect())

function clamp(offset: number, size: number, viewport: number) {
  const bound = Math.max(0, (size * scale.value - viewport) / 2)
  return Math.min(bound, Math.max(-bound, offset))
}
// Preserve the image point under the cursor or moving midpoint of the fingers.
function zoom(next: number, from?: Point, to = from) {
  const image = photo.value!
  const rect = stage.value!.getBoundingClientRect()
  const bounded = Math.max(1, Math.min(maxZoom, next))
  const ratio = bounded / scale.value
  scale.value = bounded
  function move(value: number, axis: 'x' | 'y', center: number) {
    return from && to ? to[axis] - center + (value + center - from[axis]) * ratio : value * ratio
  }
  x.value = clamp(move(x.value, 'x', rect.left + rect.width / 2), image.offsetWidth, rect.width)
  y.value = clamp(move(y.value, 'y', rect.top + rect.height / 2), image.offsetHeight, rect.height)
}
function wheel(event: WheelEvent) {
  const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? stage.value!.clientHeight : 1
  zoom(scale.value * Math.exp(-event.deltaY * unit * 0.002), { x: event.clientX, y: event.clientY })
}
function down(event: PointerEvent) {
  if (event.button !== 0 || pointers.size >= 2) return
  const target = event.target as HTMLElement
  target.setPointerCapture(event.pointerId)
  pointers.set(event.pointerId, { x: event.clientX, y: event.clientY })
}
function gesture() {
  const [a, b = a] = [...pointers.values()]
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, distance: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)) }
}
function movePointer(event: PointerEvent) {
  if (!pointers.has(event.pointerId)) return
  const before = gesture()
  pointers.set(event.pointerId, { x: event.clientX, y: event.clientY })
  const after = gesture()
  zoom((scale.value * after.distance) / before.distance, before, after)
}
</script>
<template>
  <Teleport to="body">
    <div class="modal-scrim image-overlay" @wheel.prevent>
      <section
        class="image-viewer"
        role="dialog"
        aria-modal="true"
        :aria-label="history ? '会话图片预览' : '待发送图片预览'"
        @keydown.esc.stop.prevent="emit('close')"
      >
        <header>
          <span>{{ history ? '图片预览' : '待发送图片 · 未上传' }}</span>
          <button ref="closer" aria-label="关闭图片预览" @click="emit('close')">×</button>
        </header>
        <div
          ref="stage"
          class="image-stage"
          role="region"
          aria-label="图片查看区"
          :class="{ zoomed: scale > 1 }"
          v-on="scale === 1 ? backdrop : {}"
          @wheel.prevent.stop="wheel"
          @pointerdown="down"
          @pointermove="movePointer"
          @pointerup="pointers.delete($event.pointerId)"
          @pointercancel="pointers.delete($event.pointerId)"
          @lostpointercapture="pointers.delete($event.pointerId)"
        >
          <img
            ref="photo"
            :src="src"
            :alt="history ? '会话图片大图' : '待发送图片大图'"
            draggable="false"
            :style="{ transform: 'translate3d(' + x + 'px,' + y + 'px,0) scale(' + scale + ')' }"
          />
        </div>
        <footer>
          <button aria-label="缩小" :disabled="scale <= 1" @click="zoom(scale / 1.5)">−</button>
          <button class="percent" aria-label="重置缩放" title="重置缩放" @click="reset">
            {{ Math.round(scale * 100) }}%
          </button>
          <button aria-label="放大" :disabled="scale >= maxZoom" @click="zoom(scale * 1.5)">+</button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>
<style scoped>
.modal-scrim.image-overlay {
  padding: 0;
  align-items: center;
  background: rgb(4 9 15 / 94%);
  overscroll-behavior: none;
}
.image-viewer {
  --bar: max(52px, calc(44px + env(safe-area-inset-top)), calc(44px + env(safe-area-inset-bottom)));
  display: grid;
  grid-template-rows: var(--bar) minmax(0, 1fr) var(--bar);
  width: 100%;
  height: 100%;
  color: #f6f9ff;
  user-select: none;
  touch-action: none;
}
header,
footer {
  display: flex;
  align-items: center;
  padding-inline: max(12px, env(safe-area-inset-left)) max(12px, env(safe-area-inset-right));
}
header {
  justify-content: space-between;
  font-size: 14px;
  padding-top: env(safe-area-inset-top);
}
footer {
  justify-content: center;
  gap: 6px;
  padding-bottom: env(safe-area-inset-bottom);
}
.image-viewer button {
  background: #ffffff12;
  border: 1px solid #ffffff26;
  border-radius: 12px;
  color: inherit;
  font-size: 23px;
  min-width: 42px;
  height: 40px;
  padding: 0 8px;
}
.image-viewer .percent {
  font-size: 14px;
  min-width: 74px;
  font-variant-numeric: tabular-nums;
}
.image-stage {
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  touch-action: none;
  min-width: 0;
}
.image-stage img {
  display: block;
  max-width: 100%;
  max-height: 100%;
  width: auto;
  height: auto;

  flex: none;
}
.zoomed {
  cursor: grab;
}
.zoomed:active {
  cursor: grabbing;
}
</style>
