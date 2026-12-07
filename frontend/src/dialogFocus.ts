import { nextTick, onBeforeUnmount, onMounted, useTemplateRef } from 'vue'

// Dialog keyboard behavior without changing the explicit approval decision.
export function useDialogFocus(refName = 'dialog', returnTo?: () => HTMLElement | null | undefined) {
  const dialog = useTemplateRef<HTMLElement>(refName)
  const previous =
    returnTo?.() ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null)
  const focusable = () =>
    Array.from(
      dialog.value?.querySelectorAll<HTMLElement>(
        'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex="0"]',
      ) ?? [],
    ).filter((el) => el.tabIndex >= 0 && el.getClientRects().length && !el.closest('[inert]'))
  function trap(event: KeyboardEvent) {
    if (event.key !== 'Tab') return
    const entries = focusable()
    if (!entries.length) {
      event.preventDefault()
      return
    }
    const first = entries[0],
      last = entries[entries.length - 1]
    if (
      event.shiftKey &&
      (document.activeElement === first || !dialog.value?.contains(document.activeElement))
    ) {
      event.preventDefault()
      last.focus()
    } else if (
      !event.shiftKey &&
      (document.activeElement === last || !dialog.value?.contains(document.activeElement))
    ) {
      event.preventDefault()
      first.focus()
    }
  }
  onMounted(
    () =>
      void nextTick(() => {
        if (dialog.value && !dialog.value.contains(document.activeElement))
          focusable()[0]?.focus({ preventScroll: true })
      }),
  )
  onBeforeUnmount(
    () =>
      void nextTick(() => {
        if (
          previous?.isConnected &&
          previous.getClientRects().length &&
          !previous.closest('[inert]') &&
          (!document.activeElement || document.activeElement === document.body)
        )
          previous.focus({ preventScroll: true })
      }),
  )
  return { dialog, trap }
}
