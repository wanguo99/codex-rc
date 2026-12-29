import { computed, ref, onBeforeUnmount, watch, type Ref } from 'vue'

export function useMenuDrag(
  props: { saving: boolean },
  list: Readonly<Ref<HTMLElement | null>>,
  footer: Readonly<Ref<HTMLElement | null>>,
  move: (from: number, to: number) => void,
) {
  const cancelDrag = ref<() => void>()
  const locked = computed(() => props.saving || !!cancelDrag.value)
  // Preview on the original rows so that the handle keeps pointer capture.
  // Commit only on pointerup. Holding at either edge keeps the menu scrolling.
  function drag(event: PointerEvent, from: number) {
    if (
      !event.isPrimary ||
      event.button !== 0 ||
      locked.value ||
      !list.value ||
      list.value.children.length < 2
    )
      return
    const handle = event.currentTarget as HTMLElement
    const body = handle.closest<HTMLElement>('.session-menu-body')
    if (!body || !footer.value) return
    const container = list.value
    const bar = footer.value
    const rows = [...container.children] as HTMLElement[]
    const pitch = rows[1].offsetTop - rows[0].offsetTop
    if (!pitch) return
    const { pointerId, clientY } = event
    try {
      handle.setPointerCapture(pointerId)
      if (!handle.hasPointerCapture(pointerId)) return
    } catch {
      return
    }
    handle.focus({ preventScroll: true })
    const controller = new AbortController()
    const options = { signal: controller.signal }
    const scroll = body.scrollTop
    let y = clientY
    let frame = 0
    const position = () => {
      const delta = y - clientY + body.scrollTop - scroll
      const offset = Math.max(-from * pitch, Math.min((rows.length - from - 1) * pitch, delta))
      const to = from + Math.round(offset / pitch)
      rows.forEach((row, i) => {
        const dy = i === from ? offset : i > from && i <= to ? -pitch : i < from && i >= to ? pitch : 0
        row.style.transform = dy ? `translateY(${dy}px)` : ''
      })
      return to
    }
    const tick = () => {
      const top = body.getBoundingClientRect().top
      const bottom = bar.getBoundingClientRect().top
      const edge = Math.min(36, (bottom - top) / 4)
      const bounds = container.getBoundingClientRect()
      if (y < top + edge && bounds.top < top) body.scrollTop -= 8
      else if (y > bottom - edge && bounds.bottom > bottom) body.scrollTop += 8
      position()
      frame = requestAnimationFrame(tick)
    }
    function finish(end?: PointerEvent) {
      if (end && end.pointerId !== pointerId) return
      controller.abort()
      cancelAnimationFrame(frame)
      cancelDrag.value = undefined
      const to = frame && end?.type === 'pointerup' ? position() : from
      rows[from].classList.remove('dragging')
      for (const row of rows) row.style.removeProperty('transform')
      if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId)
      move(from, to)
    }
    cancelDrag.value = () => finish()
    window.addEventListener('blur', cancelDrag.value, options)
    document.addEventListener('visibilitychange', cancelDrag.value, options)
    handle.addEventListener(
      'pointermove',
      (e) => {
        if (e.pointerId !== pointerId) return
        y = e.clientY
        if (!frame && Math.abs(y - clientY) >= 3) {
          rows[from].classList.add('dragging')
          tick()
        }
      },
      options,
    )
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture'] as const)
      handle.addEventListener(type, finish, options)
  }
  watch(
    () => props.saving,
    () => cancelDrag.value?.(),
  )
  onBeforeUnmount(() => cancelDrag.value?.())
  return { locked, drag, cancelDrag }
}
