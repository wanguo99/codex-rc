<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, useId } from 'vue'

const strip = ref<HTMLElement | null>(null)
const primary = ref<HTMLElement | null>(null)
const secondary = ref<HTMLElement | null>(null)
const wrapped = ref(false)
const expanded = ref(false)
const secondaryId = useId()
let resize: ResizeObserver | undefined
let changes: MutationObserver | undefined
let frame = 0

// Measure untruncated content, including the hidden row. Using the rendered row
// widths would make the fold decision oscillate when a row is hidden or clipped.
function measure() {
  const el = strip.value
  if (!el || !primary.value || !secondary.value || !el.clientWidth) return
  const style = getComputedStyle(el)
  const available = el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
  const gap = parseFloat(style.columnGap) || 0
  // Measuring takes both rows out of flow. Keep their space during the layout
  // read or the browser enlarges the transcript and clamps its scrollTop.
  const previousHeight = el.style.height
  el.style.height = style.height
  let first: number, second: number
  try {
    el.setAttribute('data-measuring', '')
    first = primary.value.getBoundingClientRect().width
    second = secondary.value.getBoundingClientRect().width
  } finally {
    el.removeAttribute('data-measuring')
    el.style.height = previousHeight
  }
  const next = first > 0 && second > 0 && first + second + gap > available
  if (next !== wrapped.value) {
    expanded.value = false
    wrapped.value = next
  }
}
function scheduleMeasure() {
  if (frame) return
  frame = requestAnimationFrame(() => {
    frame = 0
    measure()
  })
}
onMounted(() => {
  measure()
  if (!strip.value) return
  resize = new ResizeObserver(scheduleMeasure)
  resize.observe(strip.value)
  // A late quota can wrap a second row while the transcript is resizing.
  // Measure once per frame, together with box changes.
  changes = new MutationObserver(scheduleMeasure)
  for (const row of [primary.value, secondary.value]) {
    if (row) changes.observe(row, { childList: true, characterData: true, subtree: true })
  }
  window.addEventListener('resize', scheduleMeasure)
  document.fonts?.addEventListener('loadingdone', scheduleMeasure)
})
onBeforeUnmount(() => {
  resize?.disconnect()
  changes?.disconnect()
  cancelAnimationFrame(frame)
  window.removeEventListener('resize', scheduleMeasure)
  document.fonts?.removeEventListener('loadingdone', scheduleMeasure)
})
</script>
<template>
  <div
    ref="strip"
    class="status-strip"
    :class="{ 'status-wrapped': wrapped }"
    role="group"
    aria-label="会话状态栏"
  >
    <div v-if="$slots.primary" ref="primary" class="status-row status-row-primary">
      <slot name="primary" />
    </div>
    <button
      v-if="wrapped"
      type="button"
      class="status-control status-fold"
      :aria-expanded="expanded"
      :aria-controls="secondaryId"
      :aria-label="expanded ? '收起会话状态' : '展开会话状态'"
      :title="expanded ? '收起会话状态' : '展开会话状态'"
      @click="expanded = !expanded"
    >
      <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
        <path
          :d="expanded ? 'm4 10 4-4 4 4' : 'm4 6 4 4 4-4'"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
    </button>
    <div
      v-if="$slots.secondary"
      v-show="!wrapped || expanded"
      :id="secondaryId"
      ref="secondary"
      class="status-row status-row-secondary"
    >
      <slot name="secondary" />
    </div>
  </div>
</template>
<style scoped>
.status-strip {
  display: flex;
  align-items: start;
  overflow-x: clip;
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
  align-items: flex-start;
  flex: 0 1 auto;
  min-width: 0;
  max-width: 100%;
  gap: 6px;
}
.status-strip.status-wrapped {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
}
.status-wrapped .status-row-primary {
  grid-column: 1;
  justify-self: start;
}
.status-fold svg {
  width: 16px;
  height: 16px;
}
.status-wrapped .status-row-secondary {
  grid-column: 1 / -1;
  justify-self: start;
}
.status-strip:not([data-measuring]) .status-row-secondary {
  flex-wrap: wrap;
  row-gap: 0;
}
/* Both groups share one line until the next frame measures a late quota.
   With no primary controls or with the fold button between rows, the
   secondary fields have their own line and can wrap to their full height. */
.status-row-primary:not(:empty) + .status-row-secondary {
  min-width: max-content;
}
.status-strip[data-measuring] .status-row {
  position: fixed;
  opacity: 0;
  pointer-events: none;
  inset: 0 auto auto 0;
  display: flex !important;
  width: max-content;
  max-width: none;
  flex: none;
}
.status-strip[data-measuring] .status-row :deep(.status-control) {
  max-width: none;
  flex: none;
}
.status-strip[data-measuring] .status-row:empty {
  display: none !important;
}
.status-row:empty {
  display: none;
}
.status-strip :deep(.status-control) {
  border: 0;
  background: transparent;
  color: inherit;
  /* A native button vertically centers text in its minimum height, whereas a
     span starts at its padding. Match line-height + padding to the control
     height so both have the same text baseline, including on narrow screens. */
  display: block;
  font: inherit;
  line-height: 18px;
  text-align: start;
  padding: 4px 5px;
  min-width: 0;
  min-height: 26px;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  border-radius: 4px;
}
.status-wrapped .status-fold {
  grid-column: 2;
  display: grid;
  place-items: center;
  min-width: 30px;
  padding: 3px;
}
.status-strip :deep(button.status-control) {
  appearance: none;
  cursor: pointer;
}
.status-strip :deep(button.status-control:hover:not(:disabled)) {
  background: var(--accent-bg);
}
.status-strip :deep(.quota-reset-control) {
  flex: 0 0 auto;
  white-space: normal;
  overflow-wrap: anywhere;
}
.status-strip :deep(.model-control) {
  flex: 0 2 auto;
}
:global(.workspace.mobile-layout .status-strip) {
  gap: 0 6px;
  padding: 1px 4px max(1px, env(safe-area-inset-bottom));
  font-size: 11px;
}
:global(.workspace.mobile-layout .status-row) {
  gap: 3px;
}
:global(.workspace.mobile-layout .status-strip .status-control) {
  line-height: 16px;
  padding: 5px 4px;
}
</style>
