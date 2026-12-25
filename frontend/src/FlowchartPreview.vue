<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
  type ObjectDirective,
} from 'vue'
import { renderFlowchart, type Flowchart } from './flowchart'
import { observeVisibility } from './observeVisibility'
import WorkspaceModal from './workspace/WorkspaceModal.vue'

const props = defineProps<{ target: HTMLElement }>()
const chart = shallowRef<Flowchart>()
const sourceView = ref(false)
const error = ref('')
const controller = new AbortController()
let observer: IntersectionObserver | undefined

async function prepare(block: HTMLElement) {
  const code = block.querySelector('pre code')?.textContent
  if (!code) return
  const prefix = props.target.dataset.flowchart
  const result = await renderFlowchart(prefix ? prefix + '\n' + code : code, controller.signal)
  if (controller.signal.aborted || !props.target.isConnected) return
  if (result && typeof result !== 'string') chart.value = result
  else if (result === 'limit') error.value = '流程图过大，已保留源码'
  else if (result === 'syntax') error.value = '无法解析流程图，已保留源码'
  else error.value = '流程图暂不可用，已保留源码'
}

onMounted(() => {
  const block = props.target.parentElement
  if (!block) return
  observer = observeVisibility(
    block,
    (visible) => {
      if (!visible || controller.signal.aborted) return
      observer?.disconnect()
      void prepare(block)
    },
    { rootMargin: '360px' },
  )
})
onBeforeUnmount(() => {
  observer?.disconnect()
  controller.abort()
})

// Clone only the sanitized SVG. Neither the chat nor the reader parses raw SVG as HTML.
const vChart: ObjectDirective<HTMLElement, Flowchart> = {
  mounted(element, { value }) {
    element.append(value.svg.cloneNode(true))
  },
}

const expanded = ref(false)
const trigger = shallowRef<HTMLElement | null>(null)
const viewport = ref<HTMLElement | null>(null)
const fit = ref(1)
const scale = ref<number | null>(null)
const zoom = computed(() => scale.value ?? fit.value)
const percent = computed(() => Math.round(zoom.value * 100) + '%')
watch(viewport, (element, _prior, cleanup) => {
  const image = chart.value
  if (!element || !image) return
  const resize = new ResizeObserver(() => {
    if (element.clientWidth && element.clientHeight)
      fit.value = Math.min(2, element.clientWidth / image.width, element.clientHeight / image.height)
  })
  resize.observe(element)
  cleanup(() => resize.disconnect())
})
function open(event: MouseEvent) {
  trigger.value = event.currentTarget as HTMLElement
  scale.value = null
  expanded.value = true
}
async function changeZoom(factor: number) {
  const view = viewport.value
  if (!view) return
  const centerX = (view.scrollLeft + view.clientWidth / 2) / view.scrollWidth
  const centerY = (view.scrollTop + view.clientHeight / 2) / view.scrollHeight
  scale.value = Math.min(4, Math.max(Math.min(fit.value, 0.25), zoom.value * factor))
  await nextTick()
  view.scrollLeft = centerX * view.scrollWidth - view.clientWidth / 2
  view.scrollTop = centerY * view.scrollHeight - view.clientHeight / 2
}
</script>

<template>
  <Teleport :to="target">
    <div v-if="chart" class="flowchart-panel" :class="{ 'show-source': sourceView }">
      <div class="chart-bar">
        <strong title="Mermaid 流程图">
          <svg
            width="16"
            height="16"
            viewBox="0 0 20 20"
            fill="none"
            stroke="currentColor"
            stroke-width="1.6"
            aria-hidden="true"
          >
            <rect x="6" y="1" width="8" height="5" rx="1" />
            <path d="M10 6v4M4 14v-4h12v4" />
            <rect x="1" y="14" width="6" height="5" rx="1" />
            <rect x="13" y="14" width="6" height="5" rx="1" />
          </svg>
          流程图
        </strong>
        <button type="button" @click="sourceView = !sourceView">{{ sourceView ? '预览' : '源码' }}</button>
        <button type="button" @click="open">放大</button>
        <button type="button" aria-label="复制流程图源码" data-copy-code="复制流程图源码">复制</button>
      </div>
      <div v-show="!sourceView" class="chart-thumbnail">
        <span v-chart="chart" class="chart-canvas" :style="{ maxWidth: chart.width + 'px' }" />
        <button type="button" aria-label="放大查看流程图" @click="open" />
      </div>
    </div>
    <div v-else-if="error" class="chart-error">{{ error }}</div>
  </Teleport>
  <Teleport v-if="expanded && chart" to="body">
    <WorkspaceModal label="流程图" class="chart-reader" :return-to="trigger" @close="expanded = false">
      <header class="dialog-header">
        <h2>流程图</h2>
        <button
          type="button"
          class="outline"
          aria-label="缩小"
          :disabled="zoom <= Math.min(fit, 0.25)"
          @click="changeZoom(0.8)"
        >
          −
        </button>
        <button type="button" class="zoom-reset" :aria-label="percent + '，恢复原始大小'" @click="scale = 1">
          {{ percent }}
        </button>
        <button
          type="button"
          class="outline"
          aria-label="放大"
          :disabled="zoom >= 4"
          @click="changeZoom(1.25)"
        >
          +
        </button>
        <button type="button" class="outline" @click="scale = null">适应</button>
        <button type="button" class="dialog-close icon-btn" aria-label="关闭流程图" @click="expanded = false">
          ×
        </button>
      </header>
      <div ref="viewport" class="chart-scroll" role="region" aria-label="流程图，可双向滚动" tabindex="0">
        <div v-chart="chart" class="chart-canvas" :style="{ width: chart.width * zoom + 'px' }" />
      </div>
    </WorkspaceModal>
  </Teleport>
</template>

<style scoped>
:global(.markdown-body .flowchart-slot:has(.flowchart-panel) + .code-header),
:global(.markdown-body .flowchart-slot:has(.flowchart-panel:not(.show-source)) ~ pre) {
  display: none;
}
:global(.markdown-body .code-block:has(.flowchart-panel)) {
  border-color: var(--border);
}
:global(.markdown-body .code-block:has(.flowchart-panel:not(.show-source))) {
  background: var(--panel);
}
:global(.markdown-body .flowchart-slot:has(.show-source) ~ pre) {
  max-height: 48dvh;
  overflow: auto;
}
.chart-bar,
.chart-bar strong,
.chart-reader .dialog-header {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.chart-bar {
  padding: 5px 8px;
  color: var(--text);
  background: var(--surface-soft);
  border-bottom: 1px solid var(--border);
  font-size: 12px;
}
.chart-bar strong {
  margin-right: auto;
  gap: 6px;
  color: var(--accent);
}
.chart-bar button,
.chart-reader button {
  min-height: 32px;
  padding: 4px 8px;
  font-size: 12px;
  color: var(--text);
  border-radius: 6px;
}
.chart-bar button:hover {
  background: var(--panel);
}
.chart-error {
  padding: 5px 12px;
  background: var(--warning-bg);
  color: var(--warning);
  font-size: 12px;
}
.chart-thumbnail {
  position: relative;
  background: var(--panel);
  padding: 4px;
}
.chart-thumbnail button {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  background: transparent;
  cursor: zoom-in;
  border-radius: 0;
}
.chart-thumbnail button:focus-visible {
  outline-offset: -3px;
}
.chart-canvas {
  display: block;
  margin: auto;
  --_bg: var(--panel);
  --_fg: var(--text);
  --_m: var(--muted);
  --_l: var(--chat-link);
  --_s: var(--surface-soft);
  --_a: var(--surface);
  --_b: var(--focus);
  --_c: var(--accent);
}
.chart-canvas :deep(svg) {
  display: block;
  margin: auto;
  width: 100%;
  height: auto;
  font: 16px sans-serif;
}
.chart-canvas :deep(rect:not([rx])) {
  rx: 5px;
}
.chart-thumbnail :deep(svg) {
  max-height: min(48dvh, 460px);
}
.chart-reader :deep(.dialog) {
  width: min(100%, 1400px);
  height: 100%;
}
.chart-reader .dialog-header {
  flex: none;
  padding: 8px;
}
.chart-reader h2 {
  font-size: 15px;
  margin-right: auto;
}
.chart-reader button {
  min-width: 32px;
  min-height: 36px;
}
.chart-reader .zoom-reset {
  min-width: 48px;
  padding-inline: 2px;
  font-variant-numeric: tabular-nums;
}
.chart-reader .dialog-close {
  font-size: 22px;
}
.chart-scroll {
  flex: 1;
  min-height: 0;
  display: flex;
  overflow: auto;
  overscroll-behavior: contain;
  background: var(--panel);
}
.chart-scroll .chart-canvas {
  flex: none;
}
@media (max-width: 540px), (max-height: 480px) {
  .chart-reader {
    padding: 6px;
  }
  .chart-reader .dialog-header {
    gap: 3px;
    padding: 5px;
  }
}
</style>
