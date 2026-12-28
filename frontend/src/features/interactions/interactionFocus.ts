import { viewportBounds } from '../../shared/browser/viewport'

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
  if (option.top >= top - 1 && option.top + Math.min(option.height, bottom - top) <= bottom + 1) return true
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
    selected.focus({ preventScroll: true })
    return
  }
  const group =
    card?.querySelector<HTMLElement>('.option-list:not([tabindex="-1"]), .question input:not(:disabled)') ??
    null
  if (visible(group)) group.focus({ preventScroll: true })
  else if (fallback) root.querySelector<HTMLElement>('.interaction-close')?.focus({ preventScroll: true })
}
