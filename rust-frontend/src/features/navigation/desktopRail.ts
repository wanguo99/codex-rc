import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'

export function useDesktopRail(pinned: Ref<boolean>, mobile: Readonly<Ref<boolean>>) {
  const preview = ref(false)
  const expanded = computed(() => pinned.value || preview.value)
  let pointerInside = false
  let menuOpen = false
  let timer: number | undefined

  function cancelTimer() {
    window.clearTimeout(timer)
    timer = undefined
  }

  function schedulePreview() {
    cancelTimer()
    if (mobile.value || pinned.value || menuOpen || preview.value === pointerInside) return
    const show = pointerInside
    timer = window.setTimeout(() => (preview.value = show), show ? 150 : 220)
  }

  function enter(event: PointerEvent) {
    if (event.pointerType !== 'mouse') return
    pointerInside = true
    schedulePreview()
  }

  function leave(event: PointerEvent) {
    if (event.pointerType !== 'mouse') return
    pointerInside = false
    schedulePreview()
  }

  function accountMenuChanged(open: boolean) {
    menuOpen = open
    schedulePreview()
  }

  function togglePin() {
    cancelTimer()
    preview.value = pinned.value && pointerInside
    pinned.value = !pinned.value
  }

  function dismissPreview() {
    cancelTimer()
    preview.value = false
  }

  watch(mobile, () => {
    pointerInside = false
    menuOpen = false
    dismissPreview()
  })
  onBeforeUnmount(cancelTimer)

  return { expanded, enter, leave, accountMenuChanged, togglePin, dismissPreview }
}
