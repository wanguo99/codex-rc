// Keep native scrolling until a stationary long press. Cancel the click that
// some browsers synthesize after a short swipe or a completed drag.
function blockClick(e: MouseEvent) {
  if (e.detail) {
    e.preventDefault()
    e.stopImmediatePropagation()
  }
}
export function rowDrag(
  down: PointerEvent,
  start: (e: PointerEvent) => void,
  move: (e: PointerEvent) => void,
  end: (e: PointerEvent, cancel: boolean) => void,
) {
  if (!down.isPrimary || down.button !== 0) return
  const el = down.currentTarget as HTMLElement
  el.removeEventListener('click', blockClick, true)
  const controller = new AbortController()
  const options = { signal: controller.signal }
  const touch = down.pointerType !== 'mouse'
  let active = false
  function block() {
    el.addEventListener('click', blockClick, { capture: true, once: true })
  }
  function begin(e: PointerEvent) {
    if (!el.isConnected) return
    active = true
    block()
    start(e)
  }
  const timer = touch ? window.setTimeout(() => begin(down), 350) : 0
  function finish(e: PointerEvent) {
    if (e.pointerId !== down.pointerId) return
    clearTimeout(timer)
    controller.abort()
    if (active) end(e, e.type !== 'pointerup')
  }
  el.setPointerCapture(down.pointerId)
  el.addEventListener(
    'pointermove',
    (e) => {
      if (e.pointerId !== down.pointerId) return
      if (!active) {
        if (Math.hypot(e.clientX - down.clientX, e.clientY - down.clientY) < 7) return
        if (touch) {
          block()
          finish(e)
          return
        }
        begin(e)
      }
      move(e)
    },
    options,
  )
  if (touch) {
    el.addEventListener(
      'touchmove',
      (e) => {
        if (active && e.cancelable) {
          e.preventDefault()
          e.stopPropagation()
        }
      },
      { ...options, passive: false },
    )
    el.addEventListener('contextmenu', (e) => e.preventDefault(), options)
  }
  for (const name of ['pointerup', 'pointercancel', 'lostpointercapture'] as const)
    el.addEventListener(name, finish, options)
}
