import { nextTick, onBeforeUnmount, ref, type Ref } from 'vue'

export function useChatFullscreen(chat: Ref<HTMLElement | null>, following: Ref<boolean>) {
  const fullscreen = ref(false)
  let requested = false
  const root = document.documentElement

  function layout(active: boolean) {
    const viewport = chat.value
    const top = viewport?.getBoundingClientRect().top ?? 0
    const anchor =
      viewport && !following.value
        ? Array.from(viewport.querySelectorAll<HTMLElement>('.message')).find(
            (item) => item.getBoundingClientRect().bottom > top,
          )
        : undefined
    const offset = anchor ? anchor.getBoundingClientRect().top - top : 0
    fullscreen.value = active
    if (viewport && anchor)
      void nextTick(() => {
        if (viewport === chat.value && viewport.contains(anchor) && !following.value)
          viewport.scrollTop +=
            anchor.getBoundingClientRect().top - viewport.getBoundingClientRect().top - offset
      })
  }

  function exitFullscreen() {
    if (!fullscreen.value) return
    layout(false)
    if (requested && document.fullscreenElement === root) void document.exitFullscreen().catch(() => {})
    requested = false
  }

  function toggleFullscreen() {
    if (fullscreen.value) return exitFullscreen()
    layout(true)
    // Keep dialogs and teleported approvals inside the browser's fullscreen tree.
    // The workspace layout also works when native fullscreen is unavailable.
    if (!document.fullscreenEnabled || document.fullscreenElement || !root.requestFullscreen) return
    requested = true
    void root
      .requestFullscreen()
      .then(() => {
        if (!fullscreen.value && document.fullscreenElement === root)
          void document.exitFullscreen().catch(() => {})
      })
      .catch(() => {
        requested = false
      })
  }
  function changed() {
    if (requested && document.fullscreenElement !== root) exitFullscreen()
  }
  document.addEventListener('fullscreenchange', changed)
  onBeforeUnmount(() => {
    document.removeEventListener('fullscreenchange', changed)
    exitFullscreen()
  })
  return { fullscreen, toggleFullscreen, exitFullscreen }
}
