import { viewportBounds } from '../../shared/browser/viewport'

// Apply only on decision buttons. A final IME key may still carry 229
// after isComposing cleared. Leave ordinary text input to the editor.
export function guardDecisionKey(event: KeyboardEvent) {
  if (
    (event.key === 'Enter' || event.key === ' ') &&
    (event.repeat || event.isComposing || event.keyCode === 229)
  )
    event.preventDefault()
}

export function focusControl(control: HTMLElement | null | undefined) {
  control?.focus({ preventScroll: true })
}

export function restoreControl(origin: HTMLElement | null | undefined, fallback?: HTMLElement | null) {
  focusControl(
    origin?.isConnected && origin.getClientRects().length && !origin.closest('[inert]') ? origin : fallback,
  )
}

// A tall option fits if its top and the portion the panel can hold are visible.
export function optionInBounds(option: DOMRect, top: number, bottom: number) {
  return (
    bottom > top && option.top >= top - 1 && option.top + Math.min(option.height, bottom - top) <= bottom + 1
  )
}

// Keep the decision inside its own scrolling area. Scrolling the page can
// move the composer or the transcript behind the interaction.
export function revealInteractionOption(button: HTMLElement) {
  const panel = button.closest<HTMLElement>('.dialog-body, .inline-interaction')
  if (!panel || !button.getClientRects().length) return false
  const content = button.closest<HTMLElement>('.inline-interaction-body')
  const viewport = content && content.scrollHeight > content.clientHeight ? content : panel
  const bounds = viewport.getBoundingClientRect()
  const option = button.getBoundingClientRect()
  const visual = viewportBounds()
  const top = Math.max(bounds.top, visual.top)
  const bottom = Math.min(bounds.bottom, visual.top + visual.height)
  if (bottom <= top) return false
  if (optionInBounds(option, top, bottom)) return true
  if (option.top < top || option.height > bottom - top) viewport.scrollTop += option.top - top
  else viewport.scrollTop += option.bottom - bottom
  // If an option was scrolled away manually, reveal it before accepting a keyboard confirmation.
  return false
}

/** Focus an already selected, enabled action without submitting or selecting a new decision. */
export function focusPendingAction(root: HTMLElement | null, fallback = true) {
  if (!root) return
  const visible = (el: HTMLElement | null): el is HTMLElement => !!el?.getClientRects().length
  const card = [...root.querySelectorAll<HTMLElement>('.request-card:not(.submitted)')].find(visible)
  const selected =
    card?.querySelector<HTMLElement>('.option-list button.option.chosen:not(:disabled)') ?? null
  if (visible(selected)) {
    focusControl(selected)
    return
  }
  const group =
    card?.querySelector<HTMLElement>('.option-list:not([tabindex="-1"]), .question input:not(:disabled)') ??
    null
  if (visible(group)) focusControl(group)
  else if (fallback) focusControl(root.querySelector<HTMLElement>('.interaction-close'))
}

// Retry a blocked presentation only until the front approval is reachable.
// Never trap focus after the user tabs away or chooses a different action.
export function focusApproval(button: HTMLButtonElement) {
  let observer: MutationObserver | undefined
  let frame = 0
  function stop() {
    observer?.disconnect()
    document.removeEventListener('visibilitychange', retry)
    cancelAnimationFrame(frame)
  }
  function retry() {
    stop()
    frame = requestAnimationFrame(focus)
  }
  function focus() {
    if (!button.isConnected || button.disabled) return
    if (document.hidden) {
      document.addEventListener('visibilitychange', retry)
      return
    }
    const blocker = button.closest('[inert]')
    if (blocker) {
      observer = new MutationObserver(retry)
      observer.observe(blocker, { attributeFilter: ['inert'] })
      return
    }
    const active = document.activeElement
    if (active?.closest('.interaction-banner-buttons, .interaction-close')) return
    if (
      active?.matches(':read-write, [role="textbox"]') &&
      !(
        active instanceof HTMLTextAreaElement &&
        active.matches('.composer-editor textarea:not([data-composing])') &&
        !active.value
      )
    )
      return
    focusControl(button)
  }
  focus()
  return stop
}
