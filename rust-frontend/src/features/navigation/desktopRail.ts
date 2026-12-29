import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'

export function useDesktopRail(pinned: Ref<boolean>, mobile: Readonly<Ref<boolean>>) {
  const preview = ref(false)
  const expanded = computed(() => pinned.value || preview.value)
  let pointerInside = false
  let menuOpen = false
  let timer: number | undefined
  let leaving: AbortController | undefined

  const pressed = new Set<number>()

  function cancelPending() {
    window.clearTimeout(timer)
    timer = undefined
    leaving?.abort()
    leaving = undefined
    pressed.clear()
  }

  function collapse() {
    timer = undefined
    if (!pressed.size) dismissPreview()
  }

  function release(event?: PointerEvent) {
    if (!pressed.size) return
    if (event) pressed.delete(event.pointerId)
    else pressed.clear()
    // If the 220 ms deadline passed, let the native click finish before moving the row.
    if (!pressed.size && !menuOpen && timer === undefined) timer = window.setTimeout(collapse, 0)
  }

  function watchPress() {
    // Capture before an outside press closes the account menu and restarts the timer.
    if (leaving) return
    leaving = new AbortController()
    const { signal } = leaving
    const capture = { capture: true, passive: true, signal }
    window.addEventListener(
      'pointerdown',
      (event) => {
        if (event.isPrimary && event.button === 0) pressed.add(event.pointerId)
      },
      capture,
    )
    window.addEventListener('pointerup', release, capture)
    window.addEventListener('pointercancel', release, capture)
    window.addEventListener(
      'pointermove',
      (event) => {
        if (!(event.buttons & 1)) release(event)
      },
      capture,
    )
    window.addEventListener('blur', () => release(), { signal })
  }

  function schedulePreview() {
    if (mobile.value || pinned.value || preview.value === pointerInside) {
      cancelPending()
    } else if (pointerInside) {
      cancelPending()
      if (!menuOpen) timer = window.setTimeout(() => (preview.value = true), 150)
    } else {
      watchPress()
      window.clearTimeout(timer)
      timer = menuOpen ? undefined : window.setTimeout(collapse, 220)
    }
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
    cancelPending()
    preview.value = pinned.value && pointerInside
    pinned.value = !pinned.value
  }

  function dismissPreview() {
    cancelPending()
    preview.value = false
  }

  watch(mobile, () => {
    pointerInside = false
    menuOpen = false
    dismissPreview()
  })
  onBeforeUnmount(cancelPending)

  return { expanded, enter, leave, accountMenuChanged, togglePin, dismissPreview }
}
