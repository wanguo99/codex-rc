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
