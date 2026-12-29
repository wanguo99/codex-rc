import DOMPurify from 'dompurify'

export interface Flowchart {
  svg: SVGSVGElement
  width: number
  height: number
}

type Layout = { svg: string; width: number; height: number }
type Result = Layout | { error: 'syntax' | 'limit' | 'unavailable' }

// Keep the Markdown whitelist unchanged. Only passive SVG geometry and text
// can leave this separate sanitizer. Do not import chart CSS, classes or IDs.
function cleanChart({ svg, width, height }: Layout): Flowchart | null {
  if (
    typeof svg !== 'string' ||
    svg.length > 320_000 ||
    ![width, height].every((value) => Number.isFinite(value) && value > 0 && value <= 12000)
  )
    return null
  const fragment = DOMPurify.sanitize(svg, {
    RETURN_DOM_FRAGMENT: true,
    ALLOWED_TAGS: [
      'svg',
      'g',
      'path',
      'line',
      'circle',
      'ellipse',
      'rect',
      'polygon',
      'polyline',
      'text',
      'tspan',
      'title',
      'desc',
    ],
    ALLOWED_ATTR: [
      'viewBox',
      'width',
      'height',
      'x',
      'y',
      'x1',
      'y1',
      'x2',
      'y2',
      'cx',
      'cy',
      'r',
      'rx',
      'ry',
      'd',
      'points',
      'transform',
      'fill',
      'fill-opacity',
      'opacity',
      'stroke',
      'stroke-width',
      'stroke-dasharray',
      'stroke-linecap',
      'stroke-linejoin',
      'text-anchor',
      'font-size',
      'font-weight',
      'font-style',
      'xml:space',
      'dy',
      'dx',
    ],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
  })
  const image = fragment.firstElementChild
  if (!(image instanceof SVGSVGElement) || !image.querySelector('g')) return null
  // SVG paint attributes also accept URLs. Restrict them to the renderer's
  // palette tokens; the application's CSS supplies all colors.
  for (const element of fragment.querySelectorAll('[fill],[stroke]')) {
    for (const attr of ['fill', 'stroke']) {
      const value = element.getAttribute(attr)
      if (value && !/^(?:none|currentColor|var\(--_(?:bg|fg|m|l|s|a|b|c)\))$/.test(value))
        element.removeAttribute(attr)
    }
  }
  image.setAttribute('role', 'img')
  image.setAttribute('aria-label', 'Mermaid 流程图')
  return { svg: image, width, height }
}

// At most one layout at a time, even when a long history page arrives.
// A fresh worker per job keeps memory and parser state scoped to that fence.
let pending = Promise.resolve()
function layout(source: string, signal: AbortSignal) {
  return new Promise<Result>((resolve) => {
    const worker = new Worker(new URL('./flowchartWorker.ts', import.meta.url), { type: 'module' })
    let settled = false
    const cancel = () => finish({ error: 'unavailable' })
    const timer = window.setTimeout(cancel, 5000)
    function finish(result: Result) {
      if (settled) return
      settled = true
      clearTimeout(timer)
      worker.onmessage = worker.onerror = worker.onmessageerror = null
      signal.removeEventListener('abort', cancel)
      worker.terminate()
      resolve(result)
    }
    worker.onmessage = (event: MessageEvent<Result>) => finish(event.data)
    worker.onerror = cancel
    worker.onmessageerror = cancel
    signal.addEventListener('abort', cancel, { once: true })
    try {
      worker.postMessage(source)
    } catch {
      cancel()
    }
  })
}

export function renderFlowchart(source: string, signal: AbortSignal) {
  const task = pending
    .then(async () => {
      if (signal.aborted) return null
      if (source.length > 16_000) return 'limit' as const
      const result = await layout(source, signal)
      if (signal.aborted) return null
      return 'error' in result ? result.error : cleanChart(result)
    })
    .catch(() => 'unavailable' as const)
  pending = task.then(() => {})
  return task
}
