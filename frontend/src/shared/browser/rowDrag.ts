import { onBeforeUnmount, watch, type WatchSource } from 'vue'
import { media } from './media'
// Keep native scrolling until a stationary long press. Cancel the click that
// some browsers synthesize after a short swipe or a completed drag.
function blockClick(e: MouseEvent) {
  if (e.detail) {
    e.preventDefault()
    e.stopImmediatePropagation()
  }
}
// A captured pointer can outlive its owner. The floating copy belongs to
// document.body, so release it synchronously before the source disappears.
// Most rows are never dragged and need no controller.
export function useDragLifetime(source?: WatchSource) {
  let owner: AbortController | undefined
  function cancel() {
    owner?.abort()
    owner = undefined
  }
  onBeforeUnmount(cancel)
  // A library refresh can replace a prompt without closing its picker.
  if (source) watch(source, cancel, { flush: 'sync' })
  return () => (owner ??= new AbortController()).signal
}

export function rowDrag(
  down: PointerEvent,
  start: (e: PointerEvent) => void,
  move: (e: PointerEvent, slot: DragSlot) => void,
  end: (e: PointerEvent, cancel: boolean) => void,
  ...owners: AbortSignal[]
) {
  if (!down.isPrimary || down.button !== 0 || owners.some((owner) => owner.aborted)) return
  const el = down.currentTarget as HTMLElement
  // The pointer may already be gone. Without capture we cannot rely on
  // receiving its release, so never arm the long press or leave listeners.
  try {
    el.setPointerCapture(down.pointerId)
    if (!el.hasPointerCapture(down.pointerId)) return
  } catch (error) {
    if (error instanceof DOMException && ['NotFoundError', 'InvalidStateError'].includes(error.name)) return
    throw error
  }
  const controller = new AbortController()
  const options = { signal: controller.signal }
  const touch = down.pointerType !== 'mouse'
  let active: ReturnType<typeof preview> | undefined
  function block() {
    el.addEventListener('pointerdown', () => el.removeEventListener('click', blockClick, true), {
      once: true,
    })
    el.addEventListener('click', blockClick, { capture: true, once: true })
  }
  function begin(e: PointerEvent) {
    if (!el.isConnected) return
    active = preview(el.parentElement!, down)
    block()
    start(e)
    return active
  }
  const timer = touch ? window.setTimeout(() => begin(down), 350) : 0
  function finish(e: PointerEvent) {
    if (e.pointerId !== down.pointerId) return
    clearTimeout(timer)
    controller.abort()
    // Owner, blur and Escape can cancel before the drag threshold. Capture
    // still routes the release click to this row, possibly now a batch item.
    if (e === down && !active) block()
    if (active) {
      active.close()
      end(e, e.type !== 'pointerup')
    }
  }
  for (const owner of owners) owner.addEventListener('abort', () => finish(down), options)
  window.addEventListener('blur', () => finish(down), options)
  document.addEventListener('lostpointercapture', finish, options)
  document.addEventListener(
    'keydown',
    (e) => {
      if (e.key === 'Escape') finish(down)
    },
    options,
  )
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
        const initial = begin(e)
        if (initial) move(e, initial.move(e, true))
        return
      }
      move(e, active.move(e))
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

// Hit-test the resting slots, so moving neighbours never push the pointer
// back across the threshold. Track the container as its scroller moves.
function preview(source: HTMLElement, down: PointerEvent) {
  const parent = source.parentElement!
  const rows = Array.from(
    parent.querySelectorAll<HTMLElement>(':scope > .thread-entry, :scope > .template-option'),
  )
  const positions = new Map(rows.map((row, i) => [row, i]))
  const from = positions.get(source)!
  const rect = source.getBoundingClientRect()
  const ghost = source.cloneNode(true) as HTMLElement
  ghost.inert = true
  ghost.removeAttribute('data-session-key')
  ghost.removeAttribute('data-thread-id')
  ghost.classList.add('drag-preview')
  Object.assign(ghost.style, {
    left: rect.left + 'px',
    top: rect.top + 'px',
    width: rect.width + 'px',
    height: rect.height + 'px',
  })
  document.body.append(ghost)
  parent.classList.add('sorting-rows')
  source.dataset.dragSlot = ''
  const origin = parent.getBoundingClientRect()
  const initialScroll = parent.scrollTop
  const bounds = (row: HTMLElement) => row.getBoundingClientRect()
  const boxes = rows.map(bounds)
  positions.forEach((i, row) => (row.style.order = String(i)))
  const motions = new Map<HTMLElement, Animation>()
  let index = from
  function place(target?: HTMLElement, peers?: ReadonlyMap<string, unknown>) {
    const to = target ? positions.get(target) : from
    if (to === undefined || to === index) return
    // Restrict layout reads and order changes to the displaced range. A
    // reversal must restore prior slots, including any read-only gaps.
    const changed = rows
      .slice(Math.min(from, index, to), Math.max(from, index, to) + 1)
      .filter((row) => !peers || peers.has(row.dataset.sessionKey!))
    index = to
    const before = changed.map(bounds)
    motions.forEach((a) => a.cancel())
    motions.clear()
    const order = [...changed]
    order.splice(order.indexOf(target ?? source), 0, ...order.splice(order.indexOf(source), 1))
    order.forEach((row, i) => (row.style.order = String(positions.get(changed[i]))))
    if (matchMedia(media.reducedMotion).matches) return
    const next = changed.map(bounds)
    changed.forEach((row, i) => {
      const x = before[i].left - next[i].left,
        y = before[i].top - next[i].top
      if (row !== source && (x || y))
        motions.set(
          row,
          row.animate([{ transform: `translate(${x}px,${y}px)` }, { transform: 'none' }], {
            duration: 190,
            easing: 'cubic-bezier(.2,.75,.25,1)',
          }),
        )
    })
  }
  // Preserve each hit and edge scroll, including opposite edges reached
  // within one frame. Only coalesce layout and animation of displaced rows.
  let frame = 0
  let pending: Parameters<typeof place>
  const schedule: typeof place = (...args) => {
    pending = args
    frame ||= requestAnimationFrame(() => {
      frame = 0
      place(...pending)
    })
  }
  return {
    move(e: PointerEvent, immediate = false) {
      ghost.style.transform = `translate3d(${e.clientX - down.clientX}px,${e.clientY - down.clientY}px,0)`
      const bounds = parent.getBoundingClientRect()
      const x = e.clientX + origin.left - bounds.left,
        y = e.clientY + origin.top - bounds.top + parent.scrollTop - initialScroll
      const i = boxes.findIndex(
        (b) => x >= b.left - 9 && x <= b.right + 9 && y >= b.top - 3 && y <= b.bottom + 3,
      )
      return { target: rows[i], place: immediate ? place : schedule }
    },
    close() {
      if (frame) cancelAnimationFrame(frame)
      ghost.remove()
      motions.forEach((a) => a.cancel())
      rows.forEach((row) => row.style.removeProperty('order'))
      delete source.dataset.dragSlot
      parent.classList.remove('sorting-rows')
    },
  }
}
export type DragSlot = ReturnType<ReturnType<typeof preview>['move']>
