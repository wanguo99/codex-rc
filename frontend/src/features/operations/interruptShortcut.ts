// Escape stops only the selected visible conversation, after other dialogs and
// the IME/history editor have had their chance to handle the key.
export function interruptShortcut(event: KeyboardEvent, chatSelector: string): boolean {
  if (
    event.key !== 'Escape' ||
    event.defaultPrevented ||
    event.repeat ||
    event.isComposing ||
    event.keyCode === 229 ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey
  )
    return false
  const target = event.target instanceof Element ? event.target : document.activeElement
  if (!target || target.closest('.interaction-dock-host, [role="menu"], select, .rail-drawer, .modal-scrim'))
    return false
  if (target.matches('input, textarea, [contenteditable="true"]') && !target.closest('.composer-input'))
    return false
  const visible = (element: Element) =>
    element.getClientRects().length > 0 && getComputedStyle(element).visibility !== 'hidden'
  if (
    [
      ...document.querySelectorAll<HTMLElement>('.modal-scrim, .rail-drawer, [role="dialog"], [role="menu"]'),
    ].some(visible)
  )
    return false
  const chat =
    target.closest(chatSelector) ?? (target === document.body ? document.querySelector(chatSelector) : null)
  return !!chat && visible(chat)
}
