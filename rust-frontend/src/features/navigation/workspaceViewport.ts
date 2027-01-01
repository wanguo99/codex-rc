import type { CSSProperties, Ref } from 'vue'
import { createFrameScheduler, viewportBounds } from '../../shared/browser/viewport'
export function fitViewport(height = 0, top = 0, keyboard = false) {
  const root = document.documentElement
  root.classList.toggle('rc-mobile-viewport', height > 0)
  root.classList.toggle('rc-keyboard-open', keyboard)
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
  let width = window.innerWidth
  let restingHeight = window.innerHeight
  return createFrameScheduler(() => {
    // Some mobile windows shrink both viewports. Preserve the pre-focus height
    // through intermediate animation frames, but never carry it across rotation.
    const editing = document.activeElement?.matches('.composer-editor textarea')
    if (width !== window.innerWidth || !mobile.value || !editing) {
      width = window.innerWidth
      restingHeight = window.innerHeight
    }
    restingHeight = Math.max(restingHeight, window.innerHeight)
    const visual = window.visualViewport
    // Normalize pinch zoom without changing layout while zoomed.
    const visible = visual ? visual.height * visual.scale : window.innerHeight
    const keyboard = mobile.value && restingHeight - visible >= 110
    const viewport = viewportBounds('layout-scale')
    const fit =
      viewport.visual && (mobile.value || viewport.height < window.innerHeight - 1 || viewport.top > 1)
    if (fit) fitViewport(Math.round(viewport.height), Math.max(0, Math.round(viewport.top)), keyboard)
    else fitViewport(0, 0, keyboard)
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
