import { ref, type CSSProperties } from 'vue'
import { media } from '../../shared/browser/media'
import { observeViewport } from '../../shared/browser/viewport'
import { workspaceViewport, fitViewport } from './workspaceViewport'

interface Navigation {
  restoreFocus(): void
  leavePage(): void
  clearLocator(): void
}

export function useWorkspaceNavigation(options: Navigation) {
  const layout = window.matchMedia(media.workspace)
  const mobile = ref(layout.matches)
  const mobileChat = ref(false)
  const drawerOpen = ref(false)
  const railViewportStyle = ref<CSSProperties>()
  const frame = workspaceViewport(mobile, drawerOpen, railViewportStyle)

  function update() {
    mobile.value = layout.matches
    if (!mobile.value) closeDrawer(false)
    frame.schedule()
  }
  function observe(signal: AbortSignal) {
    if (signal.aborted) return
    layout.addEventListener('change', update, { signal })
    const stop = observeViewport(update)
    signal.addEventListener(
      'abort',
      () => {
        stop()
        frame.cancel()
        fitViewport()
      },
      { once: true },
    )
    update()
  }
  function openDrawer() {
    drawerOpen.value = true
    frame.schedule()
  }
  function closeDrawer(restoreFocus = true) {
    if (!drawerOpen.value) return
    drawerOpen.value = false
    railViewportStyle.value = undefined
    if (restoreFocus) options.restoreFocus()
  }
  // Returning explicitly must forget the locator. Hiding a temporarily
  // unavailable conversation during a reconnect must keep it.
  function showList() {
    mobileChat.value = false
  }
  function backToList() {
    options.leavePage()
    options.clearLocator()
    showList()
  }
  function showChat() {
    mobileChat.value = true
  }
  return {
    mobile,
    mobileChat,
    drawerOpen,
    railViewportStyle,
    observe,
    openDrawer,
    closeDrawer,
    showList,
    showChat,
    backToList,
  }
}
