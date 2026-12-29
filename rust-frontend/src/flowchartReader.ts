import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch, type Ref } from 'vue'
import { renderFlowchart, type Flowchart } from './flowchart'
import { observeVisibility } from './observeVisibility'

// Keep the interaction model in the lazy chart graph.
export function useFlowchartReader(
  props: { target: HTMLElement },
  viewport: Readonly<Ref<HTMLElement | null>>,
) {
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
    if (!block || typeof IntersectionObserver === 'undefined') return
    observer = observeVisibility(
      block,
      (visible) => {
        if (!visible || !observer || controller.signal.aborted) return
        observer.disconnect()
        observer = undefined
        void prepare(block)
      },
      { rootMargin: '360px' },
    )
  })
  onBeforeUnmount(() => {
    observer?.disconnect()
    controller.abort()
  })

  const expanded = ref(false)
  const trigger = shallowRef<HTMLElement | null>(null)
  const fit = ref(1)
  const scale = ref<number | null>(null)
  const zoom = computed(() => scale.value ?? fit.value)
  const percent = computed(() => Math.round(zoom.value * 100) + '%')
  watch(viewport, (element, _prior, cleanup) => {
    const image = chart.value
    if (!element || !image) return
    const measure = () => {
      if (viewport.value === element && element.clientWidth && element.clientHeight)
        fit.value = Math.min(2, element.clientWidth / image.width, element.clientHeight / image.height)
    }
    if (typeof ResizeObserver === 'undefined') {
      measure()
      window.addEventListener('resize', measure)
      cleanup(() => window.removeEventListener('resize', measure))
      return
    }
    const resize = new ResizeObserver(measure)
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
    if (viewport.value !== view) return
    view.scrollLeft = centerX * view.scrollWidth - view.clientWidth / 2
    view.scrollTop = centerY * view.scrollHeight - view.clientHeight / 2
  }
  return { chart, sourceView, error, expanded, trigger, fit, scale, zoom, percent, open, changeZoom }
}
