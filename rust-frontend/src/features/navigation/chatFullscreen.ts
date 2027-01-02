import { nextTick, ref, type Ref } from 'vue'

export function useChatFullscreen(chat: Ref<HTMLElement | null>, following: Ref<boolean>) {
  const fullscreen = ref(false)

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
  }

  function toggleFullscreen() {
    layout(!fullscreen.value)
  }

  return { fullscreen, toggleFullscreen, exitFullscreen }
}
