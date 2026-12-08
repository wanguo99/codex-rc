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
  const capture = scroll === 'capture'
  window.addEventListener('resize', update)
  if (scroll) window.addEventListener('scroll', update, { capture, passive: true })
  visual?.addEventListener('resize', update)
  visual?.addEventListener('scroll', update)
  return () => {
    window.removeEventListener('resize', update)
    if (scroll) window.removeEventListener('scroll', update, capture)
    visual?.removeEventListener('resize', update)
    visual?.removeEventListener('scroll', update)
  }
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
