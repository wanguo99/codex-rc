export function viewportBounds(mode: 'visual' | 'layout-scale' = 'visual') {
  const candidate = window.visualViewport
  const visual = candidate && (mode === 'visual' || Math.abs(candidate.scale - 1) < 0.01) ? candidate : null
  return {
    visual: !!visual,
    left: visual?.offsetLeft ?? 0,
    top: visual?.offsetTop ?? 0,
    width: visual?.width ?? window.innerWidth,
    height: visual?.height ?? window.innerHeight,
  }
}

export function observeViewport(update: () => void, scroll?: 'window' | 'capture') {
  const visual = window.visualViewport
  const binding = new AbortController()
  const options = { signal: binding.signal }
  window.addEventListener('resize', update, options)
  if (scroll)
    window.addEventListener('scroll', update, { ...options, capture: scroll === 'capture', passive: true })
  visual?.addEventListener('resize', update, options)
  visual?.addEventListener('scroll', update, options)
  return () => binding.abort()
}

export function createFrameScheduler(update: () => void) {
  let frame: number | null = null
  return {
    schedule() {
      if (frame !== null) return
      frame = requestAnimationFrame(() => {
        frame = null
        update()
      })
    },
    cancel() {
      if (frame === null) return
      cancelAnimationFrame(frame)
      frame = null
    },
  }
}
