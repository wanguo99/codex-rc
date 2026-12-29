import { onBeforeUnmount, onMounted, watch, type Ref } from 'vue'

const textMetrics = [
  'font-family',
  'font-size',
  'font-weight',
  'font-style',
  'font-stretch',
  'font-variant',
  'font-kerning',
  'font-feature-settings',
  'font-variation-settings',
  'line-height',
  'letter-spacing',
  'word-spacing',
  'white-space',
  'overflow-wrap',
  'word-break',
  'tab-size',
  'text-indent',
  'text-transform',
  'direction',
  'writing-mode',
  'padding',
  'border-width',
  'border-style',
  '-webkit-text-size-adjust',
  'text-size-adjust',
]

export function useEditorGeometry(area: Ref<HTMLTextAreaElement | null>) {
  let mounted = true
  // Measure outside the chat flex layout. Resetting the visible textarea to
  // height:auto before reading scrollHeight temporarily expands the transcript,
  // clamps its scroll position and wakes the scroll/virtualization observers.
  let ruler: HTMLTextAreaElement | undefined
  let resizeObserver: ResizeObserver | undefined
  let resizeFrame = 0
  let measuredWidth = 0
  let fitsOneLine = false
  function singleLine(input: HTMLTextAreaElement) {
    if (!input.value) return true
    if (input.value.includes('\n')) return false
    // An arrow may arrive before the next resize frame, including after recall.
    if (resizeFrame || input.getBoundingClientRect().width !== measuredWidth) resize()
    return fitsOneLine
  }
  function measurementArea() {
    if (!ruler) {
      ruler = document.createElement('textarea')
      ruler.rows = 1
      ruler.tabIndex = -1
      ruler.readOnly = true
      ruler.setAttribute('aria-hidden', 'true')
      Object.assign(ruler.style, {
        position: 'fixed',
        top: '0',
        left: '0',
        visibility: 'hidden',
        pointerEvents: 'none',
        display: 'block',
        boxSizing: 'border-box',
        margin: '0',
        height: '0px',
        minHeight: '0',
        maxHeight: 'none',
        minWidth: '0',
        maxWidth: 'none',
        overflow: 'hidden',
        resize: 'none',
      })
      document.body.append(ruler)
    }
    return ruler
  }
  function resize() {
    const el = area.value
    if (!el || !el.isConnected) return
    const width = el.getBoundingClientRect().width
    if (width <= 0) return
    const style = getComputedStyle(el)
    const probe = measurementArea()
    measuredWidth = width
    probe.style.width = width + 'px'
    for (const property of textMetrics) probe.style.setProperty(property, style.getPropertyValue(property))
    probe.wrap = el.wrap
    probe.value = el.value
    // Use the unclamped content height so soft wraps count even in a short viewport.
    const contentHeight = probe.scrollHeight
    const padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom)
    fitsOneLine = contentHeight <= Math.ceil(parseFloat(style.lineHeight) + padding)
    const height = contentHeight + parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth)
    probe.value = ''
    const next = Math.min(160, Math.max(34, Math.ceil(height))) + 'px'
    // CSS continues to apply narrower mode-specific / visual viewport caps.
    // Once saturated, typing changes only the input's internal scroll position.
    if (el.style.height !== next) el.style.height = next
  }
  function scheduleResize() {
    if (!mounted || resizeFrame) return
    resizeFrame = window.requestAnimationFrame(() => {
      resizeFrame = 0
      resize()
    })
  }
  watch(
    area,
    (el) => {
      resizeObserver?.disconnect()
      measuredWidth = 0
      if (!el) return
      if (typeof ResizeObserver !== 'undefined') {
        let lastHeight = 0
        let lastWidth = 0
        resizeObserver = new ResizeObserver(([entry]) => {
          // WebKit can report a transient zero size during a lazy preview.
          // Use the delivered box so we never force a new layout here.
          const width = entry.borderBoxSize?.[0]?.inlineSize ?? entry.contentRect.width
          if (!width) return
          // Rotation can wrap the draft onto more lines even when the keyboard
          // leaves a taller editor. Keep only a focused end caret at the bottom.
          const height = entry.contentRect.height
          if (
            (height < lastHeight || width < lastWidth) &&
            document.activeElement === el &&
            el.selectionStart === el.value.length
          )
            el.scrollTop = el.scrollHeight
          lastWidth = width
          lastHeight = height
          if (Math.abs(width - measuredWidth) > 0.5) scheduleResize()
        })
        resizeObserver.observe(el)
      }
      scheduleResize()
    },
    { flush: 'post' },
  )
  onMounted(() => {
    resize()
    window.addEventListener('resize', scheduleResize)
    document.fonts?.addEventListener('loadingdone', scheduleResize)
  })
  onBeforeUnmount(() => {
    mounted = false
    window.removeEventListener('resize', scheduleResize)
    document.fonts?.removeEventListener('loadingdone', scheduleResize)
    resizeObserver?.disconnect()
    window.cancelAnimationFrame(resizeFrame)
    ruler?.remove()
  })

  return { singleLine, scheduleResize }
}
