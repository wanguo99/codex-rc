import { computed, nextTick, ref, shallowRef, watch, type Ref } from 'vue'
import { copyText } from '../../clipboard'
import { renderMarkdownBlocks } from '../../markdown'
import { tableTsv } from '../../tableClipboard'

export function useMarkdownView(
  props: { text: string; streaming?: boolean },
  root: Readonly<Ref<HTMLElement | null>>,
) {
  const blocks = shallowRef<ReturnType<typeof renderMarkdownBlocks>>([])
  const charts = shallowRef<{ key: symbol; target: HTMLElement }[]>([])
  watch(
    () => [props.text, props.streaming] as const,
    ([text, streaming]) => (blocks.value = renderMarkdownBlocks(text, !!streaming, blocks.value)),
    { immediate: true },
  )
  const reader = ref<{ rows: string[][]; header: boolean; truncated: boolean } | null>(null)
  let tableFocus: HTMLElement | null = null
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
      if (!element || !table || typeof ResizeObserver === 'undefined') return
      const observer = new ResizeObserver(() => {
        if (root.value === element) markOverflow()
      })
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
        ) {
          // A preceding fence can disappear while this slot stays mounted.
          const mounted = new Map(charts.value.map((chart) => [chart.target, chart]))
          charts.value = slots.map((target) => mounted.get(target) ?? { key: Symbol(), target })
        }
      }
      if (element.querySelector('[data-math-formula]:not([data-rendered])')) {
        // Only formula-containing messages request the math runtime and fonts.
        void import('../../mathRenderer')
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
    const trigger = tableFocus
    tableFocus = null
    void nextTick(() => {
      if (!reader.value && trigger?.isConnected) trigger.focus({ preventScroll: true })
    })
  }
  function tableRows(table: HTMLTableElement, limit = table.rows.length) {
    return Array.from(table.rows)
      .slice(0, limit)
      .map((row) => Array.from(row.cells).map((cell) => cell.textContent ?? ''))
  }
  const feedback = new WeakMap<HTMLButtonElement, { timer?: number }>()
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
    const action = { timer: feedback.get(button)?.timer }
    feedback.set(button, action)
    const current = () => button.isConnected && feedback.get(button) === action
    const copied = await copyText(text, current)
    if (!current()) return
    clearTimeout(action.timer)
    button.textContent = copied ? '已复制' : '复制失败'
    button.setAttribute('aria-label', copied ? '已' + label : label + '失败')
    action.timer = window.setTimeout(() => {
      button.textContent = button.dataset.copyCode ? '复制' : label
      button.setAttribute('aria-label', label)
    }, 1600)
  }
  return { blocks, charts, reader, handleClick, closeTable }
}
