/** Dismiss only when the pointer gesture starts and ends on the backdrop. */
export function backdropDismiss(close: () => void) {
  let pressed: number | null = null
  let released = false

  return {
    pointerdownCapture(event: PointerEvent) {
      pressed =
        event.isPrimary && event.button === 0 && event.target === event.currentTarget ? event.pointerId : null
      released = false
    },
    pointerupCapture(event: PointerEvent) {
      released = event.pointerId === pressed && event.target === event.currentTarget
      pressed = null
    },
    pointercancelCapture() {
      pressed = null
      released = false
    },
    click(event: MouseEvent) {
      const dismiss = released && event.target === event.currentTarget
      released = false
      if (dismiss) close()
    },
  }
}
