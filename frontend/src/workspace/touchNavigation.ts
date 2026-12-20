import { ref } from 'vue'

function start(e: TouchEvent) {
  const point = e.touches[0]
  if (e.defaultPrevented || e.touches.length !== 1 || !point || window.getSelection()?.isCollapsed === false)
    return
  return { id: point.identifier, x: point.clientX, y: point.clientY, time: e.timeStamp }
}

export function chatSwipe(scope: () => string | undefined, action: (back: boolean) => void) {
  let origin: (NonNullable<ReturnType<typeof start>> & { key: string }) | undefined
  function cancel() {
    origin = undefined
  }
  return {
    touchstart(e: TouchEvent) {
      cancel()
      const key = scope()
      if (
        !key ||
        !(e.target instanceof Element) ||
        !e.target.closest('.transcript,.chat-header') ||
        e.target.closest(
          'input,textarea,button,a,select,summary,pre,table,[contenteditable],[role=button],[role=slider]',
        )
      )
        return
      const point = start(e)
      if (!point || point.x < 24 || point.x > innerWidth - 24) return
      for (let el: Element | null = e.target; el && el !== e.currentTarget; el = el.parentElement) {
        if (el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(el).overflowX)) return
      }
      origin = { ...point, key }
    },
    touchcancel: cancel,
    touchmove(e: TouchEvent) {
      if (!origin) return
      const p = e.touches[0]
      if (
        e.touches.length !== 1 ||
        p.identifier !== origin.id ||
        Math.abs(p.clientY - origin.y) > Math.max(12, Math.abs(p.clientX - origin.x))
      )
        cancel()
    },
    touchend(e: TouchEvent) {
      const from = origin
      cancel()
      const p = e.changedTouches[0]
      if (
        !from ||
        !p ||
        e.touches.length ||
        p.identifier !== from.id ||
        e.defaultPrevented ||
        e.timeStamp - from.time > 650 ||
        window.getSelection()?.isCollapsed === false ||
        scope() !== from.key
      )
        return
      const dx = p.clientX - from.x
      if (Math.abs(dx) < Math.max(60, 1.8 * Math.abs(p.clientY - from.y))) return
      if (e.cancelable) e.preventDefault()
      action(dx > 0)
    },
  }
}

export function pullRefresh(scope: () => string | undefined, refresh: () => Promise<void>) {
  const distance = ref(0)
  const pending = ref(false)
  const threshold = 74
  let origin: (NonNullable<ReturnType<typeof start>> & { key: string }) | undefined
  function cancel() {
    origin = undefined
    distance.value = 0
  }
  function valid(e: TouchEvent) {
    return (
      origin &&
      origin.key === scope() &&
      (e.currentTarget as HTMLElement).scrollTop <= 0 &&
      !e.defaultPrevented
    )
  }
  const events = {
    touchstart(e: TouchEvent) {
      cancel()
      const key = scope()
      if (!key || pending.value || (e.currentTarget as HTMLElement).scrollTop > 0) return
      const point = start(e)
      if (point) origin = { ...point, key }
    },
    touchcancel: cancel,
    touchmove(e: TouchEvent) {
      if (!origin) return
      const p = e.touches[0]
      if (!valid(e) || e.touches.length !== 1 || p.identifier !== origin.id) return cancel()
      const dy = p.clientY - origin.y
      if (dy < -4 || Math.abs(p.clientX - origin.x) > Math.max(10, dy * 0.7)) return cancel()
      if (dy < 5) {
        distance.value = 0
        return
      }
      if (e.cancelable) e.preventDefault()
      distance.value = Math.min(dy, 120)
    },
    async touchend(e: TouchEvent) {
      const ready =
        valid(e) &&
        !e.touches.length &&
        e.changedTouches[0]?.identifier === origin?.id &&
        distance.value >= threshold
      cancel()
      if (!ready) return
      if (e.cancelable) e.preventDefault()
      pending.value = true
      try {
        await refresh()
      } finally {
        pending.value = false
      }
    },
  }
  return { events, distance, pending, threshold }
}
