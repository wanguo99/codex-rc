<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, ref, shallowRef, watch } from 'vue'
import TableReader from './TableReader.vue'
import { copyText } from './clipboard'
import { renderMarkdownBlocks } from './markdown'
import { tableTsv } from './tableClipboard'
const FlowchartPreview = defineAsyncComponent(() => import('./FlowchartPreview.vue'))
const props = defineProps<{ text: string; streaming?: boolean }>()
const blocks = shallowRef<ReturnType<typeof renderMarkdownBlocks>>([])
const charts = shallowRef<{ key: symbol; target: HTMLElement }[]>([])
watch(
  () => [props.text, props.streaming] as const,
  ([text, streaming]) => (blocks.value = renderMarkdownBlocks(text, !!streaming, blocks.value)),
  { immediate: true },
)
const reader = ref<{ rows: string[][]; header: boolean; truncated: boolean } | null>(null)
let tableFocus: HTMLElement | null = null
const root = ref<HTMLElement | null>(null)
const hasTable = computed(() => blocks.value.some((block) => block.html.includes('class="table-wrap"')))
function markOverflow() {
  for (const wrap of root.value?.querySelectorAll<HTMLElement>('.table-wrap') ?? []) {
    const scroll = wrap.querySelector<HTMLElement>('.table-scroll')
    const columns = wrap.querySelector('tr')?.cells.length ?? 0
    wrap.classList.toggle(
      'wide-table',
      !!scroll && (scroll.scrollWidth > scroll.clientWidth + 1 || columns * 72 > scroll.clientWidth),
    )
  }
}
watch(
  [root, hasTable],
  ([element, table], _old, cleanup) => {
    if (!element || !table) return
    const observer = new ResizeObserver(markOverflow)
    observer.observe(element)
    cleanup(() => observer.disconnect())
  },
  { flush: 'post' },
)
watch(
  [root, blocks],
  ([element]) => {
    if (!element) return
    markOverflow()
    // Keep the existing code block as the fallback and clipboard source.
    // A stable slot also preserves the reader's view while later text streams.
    if (charts.value.length || /mermaid|flowchart/i.test(props.text)) {
      const slots = Array.from(element.querySelectorAll<HTMLElement>('.flowchart-slot')).slice(0, 20)
      if (
        charts.value.length !== slots.length ||
        slots.some((target, i) => charts.value[i]?.target !== target)
      )
        charts.value = slots.map((target, i) =>
          charts.value[i]?.target === target ? charts.value[i] : { key: Symbol(), target },
        )
    }
    if (element.querySelector('[data-math-formula]:not([data-rendered])')) {
      // Only formula-containing messages request the math runtime and fonts.
      void import('./mathRenderer')
        .then((module) => {
          if (root.value === element && element.isConnected) {
            module.renderFormulas(element)
            markOverflow()
          }
        })
        .catch(() => {
          /* raw source remains readable */
        })
    }
  },
  { flush: 'post' },
)
function closeTable() {
  reader.value = null
  if (tableFocus?.isConnected) void nextTick(() => tableFocus?.focus({ preventScroll: true }))
}
function tableRows(table: HTMLTableElement, limit = table.rows.length) {
  return Array.from(table.rows)
    .slice(0, limit)
    .map((row) => Array.from(row.cells).map((cell) => cell.textContent ?? ''))
}
const feedbackTimers = new WeakMap<HTMLButtonElement, number>()
async function handleClick(event: MouseEvent) {
  if (!(event.target instanceof Element)) return
  const button = event.target.closest<HTMLButtonElement>(
    'button[data-open-table], button[data-copy-table], button[data-copy-code]',
  )
  if (!button) return
  const table = button.closest('.table-wrap')?.querySelector('table')
  if (button.hasAttribute('data-open-table')) {
    if (!table) return
    tableFocus = button
    reader.value = {
      rows: tableRows(table, 1000),
      header: !!table.tHead,
      truncated: table.rows.length > 1000,
    }
    return
  }
  const label = button.dataset.copyCode ?? '复制表格'
  const text = table
    ? tableTsv(tableRows(table))
    : button.closest('.code-block')?.querySelector('code')?.textContent
  if (text == null) return
  const copied = await copyText(text)
  if (!button.isConnected) return
  clearTimeout(feedbackTimers.get(button))
  button.textContent = copied ? '已复制' : '复制失败'
  button.setAttribute('aria-label', copied ? '已' + label : label + '失败')
  feedbackTimers.set(
    button,
    window.setTimeout(() => {
      button.textContent = button.dataset.copyCode ? '复制' : label
      button.setAttribute('aria-label', label)
    }, 1600),
  )
}
</script>
<template>
  <div ref="root" class="markdown-body" @click="handleClick">
    <div v-for="(block, index) in blocks" :key="index" class="markdown-block" v-html="block.html"></div>
  </div>
  <FlowchartPreview v-for="chart in charts" :key="chart.key" :target="chart.target" />
  <TableReader v-if="reader" v-bind="reader" @close="closeTable" />
</template>
