import type { CSSProperties, Ref } from 'vue'
import { createFrameScheduler, viewportBounds } from '../viewport'
export function fitViewport(height = 0, top = 0) {
  const root = document.documentElement
  root.classList.toggle('rc-mobile-viewport', height > 0)
  // Focus can remain after dismissing the keyboard. Ignore small changes
  // from browser chrome and use the unzoomed visual viewport instead.
  root.classList.toggle('rc-keyboard-open', height > 0 && window.innerHeight - height >= 110)
  if (height > 0) {
    root.style.setProperty('--app-height', height + 'px')
    root.style.setProperty('--app-top', top + 'px')
  } else {
    root.style.removeProperty('--app-height')
    root.style.removeProperty('--app-top')
  }
}
export function workspaceViewport(
  mobile: Ref<boolean>,
  drawerOpen: Ref<boolean>,
  railViewportStyle: Ref<CSSProperties | undefined>,
) {
  return createFrameScheduler(() => {
    const viewport = viewportBounds('layout-scale')
    const fit =
      viewport.visual && (mobile.value || viewport.height < window.innerHeight - 1 || viewport.top > 1)
    if (fit) fitViewport(Math.round(viewport.height), Math.max(0, Math.round(viewport.top)))
    else fitViewport()
    if (drawerOpen.value) {
      const visual = viewportBounds()
      railViewportStyle.value =
        visual.visual && !viewport.visual
          ? {
              left: visual.left + 'px',
              top: visual.top + 'px',
              height: visual.height + 'px',
              '--drawer-viewport-width': visual.width + 'px',
            }
          : undefined
    }
  })
}
