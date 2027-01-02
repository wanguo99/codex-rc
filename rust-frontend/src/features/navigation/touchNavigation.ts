import { media } from '../../shared/browser/media'
import { ref, onBeforeUnmount, watch } from 'vue'

function start(e: TouchEvent) {
  const point = e.touches[0]
  if (e.defaultPrevented || e.touches.length !== 1 || !point || window.getSelection()?.isCollapsed === false)
    return
  return { id: point.identifier, x: point.clientX, y: point.clientY, time: e.timeStamp }
}

export function chatSwipe(
  scope: () => string | undefined,
  action: (back: boolean) => void,
  mode?: 'rail' | 'task' | ((open: boolean) => void),
) {
  const rail = mode === 'rail'
  const task = mode === 'task'
  const preview = typeof mode === 'function' ? mode : undefined
  let origin: (NonNullable<ReturnType<typeof start>> & { key: string }) | undefined
  // The open menu uses the same animation in reverse.
  const closing = !preview
  let frame: HTMLElement | undefined
  let width = 0
  let progress = 0
  let direction = 0
  let timer = 0
  function reset() {
    clearTimeout(timer)
    timer = 0
    origin = undefined
    direction = 0
    progress = 0
    if (!frame) return
    delete frame.dataset.swipe
    frame.style.removeProperty('--swipe')
    frame.style.removeProperty('--slide-time')
    if (task) frame.style.removeProperty('--task-width')
    frame = undefined
    preview?.(false)
  }
  watch(scope, reset, { flush: 'sync' })
  onBeforeUnmount(reset)
  function settle(commit = false) {
    const key = origin?.key
    origin = undefined
    if (!frame || !direction) return reset()
    const back = direction > 0
    // A panel already dragged most of the way offscreen needs only a short finish.
    const finish = task || frame.dataset.swipe === 'menu' ? Math.round(210 * (1 - progress)) : 210
    const duration = matchMedia(media.reducedMotion).matches ? 0 : commit ? finish : 160
    frame.style.setProperty('--slide-time', duration + 'ms')
    frame.style.setProperty('--swipe', commit !== closing ? '1' : '0')
    timer = window.setTimeout(() => {
      reset()
      if (commit && key === scope()) action(back)
    }, duration)
  }
  return {
    touchstart(e: TouchEvent) {
      if (timer) return
      reset()
      const key = scope()
      if (
        !key ||
        !(e.target instanceof Element) ||
        // The editor stops handle drags. Also protect its draft from swipes on the shared header.
        (!mode && (e.currentTarget as Element).querySelector('.session-menu-editor')) ||
        (task &&
          e.target.closest(
            'input,textarea,select,button,label,a,summary,[contenteditable],[role=slider],.plan-window .dialog-header',
          )) ||
        (rail &&
          (!e.target.closest('.rail-drawer,.rail-scrim') ||
            e.target.closest('select,input,textarea,[role=slider]'))) ||
        (!closing &&
          (!e.target.closest('.transcript,.chat-header') ||
            e.target.closest(
              'input,textarea,button,a,select,summary,pre,table,[contenteditable],[role=button],[role=slider]',
            )))
      )
        return
      const point = start(e)
      if (!point || point.x < 24 || point.x > innerWidth - 24) return
      for (let el: Element | null = e.target; el && el !== e.currentTarget; el = el.parentElement) {
        if (el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(el).overflowX)) return
      }
      origin = { ...point, key }
    },
    touchcancel: () => {
      if (origin) settle()
    },
    touchmove(e: TouchEvent) {
      if (!origin) return
      const p = e.touches[0]
      if (
        e.touches.length !== 1 ||
        p.identifier !== origin.id ||
        e.defaultPrevented ||
        window.getSelection()?.isCollapsed === false
      )
        return settle()
      const dx = p.clientX - origin.x,
        dy = Math.abs(p.clientY - origin.y)
      if (!direction) {
        if (Math.max(Math.abs(dx), dy) < 9) return
        if ((closing && (rail ? dx > 0 : dx < 0)) || Math.abs(dx) < 1.5 * dy) return reset()
        direction = Math.sign(dx)
        const container = e.currentTarget as HTMLElement
        // Task and menu share a gesture frame, so the original menu can appear under the moving panel.
        frame = rail ? container : container.parentElement!
        if (task) {
          const panel = container.querySelector('.dialog')
          width = Math.max(1, innerWidth - (panel?.getBoundingClientRect().left ?? 0))
          frame.style.setProperty('--task-width', width + 'px')
        } else if (rail) {
          width = frame.querySelector<HTMLElement>('.rail-drawer')?.offsetWidth || innerWidth
        } else width = innerWidth
        frame.dataset.swipe = rail ? 'rail' : task ? 'task' : direction > 0 && !closing ? 'back' : 'menu'
        if (direction < 0) preview?.(true)
      }
      if (e.cancelable) e.preventDefault()
      progress = Math.min(1, Math.max(0, (direction * dx) / width))
      frame!.style.setProperty('--swipe', String(closing ? 1 - progress : progress))
    },
    touchend(e: TouchEvent) {
      if (!origin) return
      const p = e.changedTouches[0]
      if (
        !direction ||
        !p ||
        e.touches.length ||
        p.identifier !== origin.id ||
        e.defaultPrevented ||
        window.getSelection()?.isCollapsed === false ||
        scope() !== origin.key
      )
        return settle()
      if (e.cancelable) e.preventDefault()
      const distance = (p.clientX - origin.x) * direction
      const threshold =
        distance / (e.timeStamp - origin.time || 1) > 0.55 ? 48 : Math.min(110, innerWidth * 0.26)
      settle(distance >= threshold && distance > 1.5 * Math.abs(p.clientY - origin.y))
    },
  }
}

export function listGestures(
  scope: () => string | undefined,
  refresh: () => Promise<void>,
  openDrawer: () => void,
  canRefresh: () => boolean,
  actions: (key: string) => void,
) {
  const distance = ref(0)
  const pending = ref(false)
  const threshold = 74
  let origin: (NonNullable<ReturnType<typeof start>> & { key: string; row?: string }) | undefined
  let horizontal = false
  // Compare the scope throughout the gesture. A lock or modal may open
  // and close between two touch events, restoring the same visible list.
  let stop: (() => void) | undefined
  function cancel() {
    stop?.()
    stop = undefined
    origin = undefined
    horizontal = false
    distance.value = 0
  }
  onBeforeUnmount(cancel)
  function valid(e: TouchEvent) {
    return origin && origin.key === scope() && !e.defaultPrevented
  }
  function atTop(e: TouchEvent) {
    return !pending.value && canRefresh() && (e.currentTarget as HTMLElement).scrollTop <= 0
  }
  const events = {
    touchstart(e: TouchEvent) {
      cancel()
      const key = scope()
      if (
        !key ||
        !(e.target instanceof Element) ||
        e.target.closest('button:not(.thread-row),input,select,a,label')
      )
        return
      const point = start(e)
      if (!point) return
      origin = { ...point, key, row: e.target.closest<HTMLElement>('.thread-entry')?.dataset.sessionKey }
      stop = watch(scope, cancel, { flush: 'sync' })
    },
    touchcancel: cancel,
    touchmove(e: TouchEvent) {
      if (!origin) return
      const p = e.touches[0]
      if (!valid(e) || e.touches.length !== 1 || p.identifier !== origin.id) return cancel()
      const dx = p.clientX - origin.x,
        dy = p.clientY - origin.y
      if (!horizontal && !distance.value) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) < 9) return
        if (
          (dx > 0 || origin.row) &&
          Math.abs(dx) > 1.5 * Math.abs(dy) &&
          origin.x >= 24 &&
          e.timeStamp - origin.time < 350
        )
          horizontal = true
        else if (dy <= 0 || Math.abs(dx) > dy * 0.7) return cancel()
      }
      if (!horizontal) {
        if (!atTop(e) || dy <= 0 || Math.abs(dx) > Math.max(10, dy * 0.7)) return cancel()
        distance.value = Math.min(dy, 120)
      }
      if (e.cancelable) e.preventDefault()
    },
    async touchend(e: TouchEvent) {
      const p = e.changedTouches[0]
      if (!origin || !valid(e) || e.touches.length || p?.identifier !== origin.id) return cancel()
      const dx = p.clientX - origin.x
      const row = origin.row
      const open =
        horizontal &&
        Math.abs(dx) >= Math.min(90, innerWidth * 0.22) &&
        Math.abs(dx) > 1.5 * Math.abs(p.clientY - origin.y)
      const ready = atTop(e) && distance.value >= threshold
      cancel()
      if (!open && !ready) return
      if (e.cancelable) e.preventDefault()
      if (open) return dx > 0 ? openDrawer() : row && actions(row)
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
