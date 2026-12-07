<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import TableReader from './TableReader.vue'
import { copyText } from './clipboard'
import { renderMarkdown } from './markdown'
const props = defineProps<{ text: string }>()
const html = computed(() => renderMarkdown(props.text))
const reader = ref<{ rows: string[][]; header: boolean; truncated: boolean } | null>(null)
let tableFocus: HTMLElement | null = null
const root = ref<HTMLElement | null>(null)
let observer: ResizeObserver | undefined
function markOverflow() {
  for (const wrap of root.value?.querySelectorAll<HTMLElement>('.table-wrap') ?? []) {
    const scroll = wrap.querySelector<HTMLElement>('.table-scroll')
    wrap.classList.toggle('wide-table', !!scroll && scroll.scrollWidth > scroll.clientWidth + 1)
  }
}
watch(
  [root, html],
  async () => {
    observer?.disconnect()
    await nextTick()
    if (!root.value) return
    markOverflow()
    if (root.value.querySelector('[data-math-formula]')) {
      // Only formula-containing messages request the math runtime and fonts.
      const target = root.value
      void import('./mathRenderer')
        .then((module) => {
          if (root.value === target && target.isConnected) module.renderFormulas(target)
        })
        .catch(() => {
          /* raw source remains readable */
        })
    }
    observer = new ResizeObserver(markOverflow)
    observer.observe(root.value)
  },
  { flush: 'post' },
)
onBeforeUnmount(() => observer?.disconnect())
function closeTable() {
  reader.value = null
  if (tableFocus?.isConnected) void nextTick(() => tableFocus?.focus({ preventScroll: true }))
}
async function handleClick(event: MouseEvent) {
  const open =
    event.target instanceof Element
      ? event.target.closest<HTMLButtonElement>('button[data-open-table]')
      : null
  if (open) {
    const table = open.closest('.table-wrap')?.querySelector('table')
    if (!table) return
    tableFocus = open
    reader.value = {
      rows: Array.from(table.rows)
        .slice(0, 1000)
        .map((row) => Array.from(row.cells).map((c) => c.textContent ?? '')),
      header: !!table.tHead,
      truncated: table.rows.length > 1000,
    }
    return
  }
  const target =
    event.target instanceof Element ? event.target.closest<HTMLButtonElement>('button[data-copy-code]') : null
  if (!target) return
  const code = target.closest('.code-block')?.querySelector('code')?.textContent ?? ''
  const copied = await copyText(code)
  target.textContent = copied ? '已复制' : '请手动选择复制'
  window.setTimeout(() => {
    if (target.isConnected) target.textContent = '复制'
  }, 1600)
}
</script>
<template>
  <div ref="root" class="markdown-body" v-html="html" @click="handleClick"></div>
  <TableReader v-if="reader" v-bind="reader" @close="closeTable" />
</template>
