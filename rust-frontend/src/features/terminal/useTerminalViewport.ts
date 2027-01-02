import { computed, onBeforeUnmount, onMounted, ref, type Ref, useTemplateRef } from 'vue'
import { media } from '../../shared/browser/media'

/** Geometry, native viewport changes and the compact history marker have
 * the lifetime of the pane, independent of connection and keyboard mode. */
export function useTerminalViewport(
  pageId: string,
  hidden: Ref<boolean>,
  fit: { fit(): void },
  dismissControls: () => void,
  minimize: () => void,
  blur: () => void,
  signal: AbortSignal,
) {
  const host = useTemplateRef<HTMLElement>('host')
  const frame = useTemplateRef<HTMLElement>('frame')
  const maximized = ref(false)
  let observer: ResizeObserver
  let animation = 0
  const position = ref<{ left: string; top: string }>()
  const mobile = matchMedia(media.terminal)
  const compact = ref(mobile.matches)
  const viewport = ref<Record<string, string>>({})
  const placement = computed(() =>
    compact.value ? viewport.value : maximized.value ? undefined : position.value,
  )
  function historyEntry() {
    if (compact.value && !hidden.value && history.state?.terminalPage !== pageId)
      history.pushState({ ...history.state, terminalPage: pageId }, '')
  }
  function pop() {
    if (history.state?.terminalPage === pageId && !history.state?.directoryPicker) history.back()
  }
  function viewportChanged() {
    if (compact.value !== mobile.matches) {
      dismissControls()
      compact.value = mobile.matches
      if (compact.value) blur()
    }
    const v = window.visualViewport
    viewport.value = {
      left: (v?.offsetLeft ?? 0) + 'px',
      top: (v?.offsetTop ?? 0) + 'px',
      width: (v?.width ?? innerWidth) + 'px',
      height: (v?.height ?? innerHeight) + 'px',
    }
    historyEntry()
    layout()
  }

  function layout() {
    cancelAnimationFrame(animation)
    animation = requestAnimationFrame(() => {
      if (!host.value?.clientWidth || !host.value.clientHeight) return
      fit.fit()
      if (!compact.value && position.value && !maximized.value && frame.value) {
        const box = frame.value.getBoundingClientRect()
        move(box.left, box.top)
      }
    })
  }
  function move(left: number, top: number) {
    if (!frame.value) return
    position.value = {
      left: Math.max(0, Math.min(left, window.innerWidth - frame.value.offsetWidth)) + 'px',
      top: Math.max(0, Math.min(top, window.innerHeight - frame.value.offsetHeight)) + 'px',
    }
  }
  function drag(e: PointerEvent) {
    if (
      compact.value ||
      maximized.value ||
      !frame.value ||
      e.button !== 0 ||
      (e.target as Element).closest('button')
    )
      return
    const bar = e.currentTarget as HTMLElement
    const box = frame.value.getBoundingClientRect()
    bar.setPointerCapture(e.pointerId)
    bar.onpointermove = (event) =>
      move(box.left + event.clientX - e.clientX, box.top + event.clientY - e.clientY)
    bar.onlostpointercapture = () => {
      bar.onpointermove = null
    }
  }

  onMounted(() => {
    const options = { signal }
    window.addEventListener(
      'popstate',
      () => {
        if (!hidden.value && compact.value && history.state?.terminalPage !== pageId) minimize()
      },
      options,
    )
    window.visualViewport?.addEventListener('resize', viewportChanged, options)
    window.visualViewport?.addEventListener('scroll', viewportChanged, options)
    mobile.addEventListener('change', viewportChanged, options)
    viewportChanged()
    observer = new ResizeObserver(layout)
    observer.observe(host.value!)
    window.addEventListener('resize', viewportChanged, options)
  })
  onBeforeUnmount(() => {
    observer?.disconnect()
    cancelAnimationFrame(animation)
  })
  return { host, frame, maximized, compact, placement, historyEntry, pop, layout, drag }
}
