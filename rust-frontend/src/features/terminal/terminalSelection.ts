import type { Ref } from 'vue'
import type { Terminal } from '@xterm/xterm'

/** Keep native row selection independent of keyboard mode and the active socket. */
export function terminalSelection(
  term: Pick<Terminal, 'textarea' | 'buffer' | 'hasSelection' | 'getSelection'>,
  host: Readonly<Ref<HTMLElement | null>>,
  keyboard: Readonly<Ref<HTMLTextAreaElement | null>>,
  compact: Ref<boolean>,
  disabled: () => boolean,
) {
  // Keep native touch selection on the rendered rows. A visual wrap isn't a shell newline.
  function copyRows(event: ClipboardEvent) {
    const rows = host.value?.querySelector('.xterm-rows')
    const selection = window.getSelection()
    if (!compact.value || !rows || !event.clipboardData || !selection?.rangeCount || selection.isCollapsed)
      return
    const range = selection.getRangeAt(0)
    if (!rows.contains(range.startContainer) || !rows.contains(range.endContainer)) return
    const buffer = term.buffer.active
    const parts: string[] = []
    for (const [index, row] of Array.from(rows.children).entries()) {
      if (!range.intersectsNode(row)) continue
      const piece = range.cloneRange()
      if (!row.contains(range.startContainer)) piece.setStart(row, 0)
      if (!row.contains(range.endContainer)) piece.setEnd(row, row.childNodes.length)
      if (parts.length && !buffer.getLine(buffer.viewportY + index)?.isWrapped) parts.push('\n')
      parts.push(piece.toString())
    }
    if (!parts.length) return
    event.clipboardData.setData('text/plain', parts.join(''))
    event.preventDefault()
    event.stopPropagation()
  }
  // Give the OS first chance to show its selection handles and Copy menu.
  let holdTimer: number | undefined
  let held = false
  function cancelHold() {
    clearTimeout(holdTimer)
  }
  function startHold(event: TouchEvent) {
    held = false
    cancelHold()
    if (!compact.value || event.touches.length !== 1) return
    const { clientX: x, clientY: y } = event.touches[0]
    const row = (event.target as Element).closest('.xterm-rows > div')
    if (!row) return
    holdTimer = window.setTimeout(() => {
      held = true
      const selection = window.getSelection()
      if (!selection?.isCollapsed || disabled() || !compact.value || !row.isConnected) return
      const range = document.caretRangeFromPoint?.(x, y)
      if (!range || !row.contains(range.startContainer)) return
      selection.removeAllRanges()
      selection.addRange(range)
      selection.modify('move', 'backward', 'word')
      selection.modify('extend', 'forward', 'word')
    }, 650)
  }
  function preserveSelection(event: MouseEvent) {
    if (!compact.value) {
      // Expose the selection before the browser hit-tests the context menu.
      const field = term.textarea
      if (event.button === 2 && field?.offsetParent && term.hasSelection()) {
        const rect = field.offsetParent.getBoundingClientRect()
        Object.assign(field.style, {
          left: event.clientX - rect.left - 10 + 'px',
          top: event.clientY - rect.top - 10 + 'px',
          width: '20px',
          height: '20px',
          zIndex: '1000',
        })
        field.value = term.getSelection()
        field.focus({ preventScroll: true })
        field.select()
      }
      return
    }
    // A compatibility mouse event after touchend would collapse the new selection.
    if (held || document.activeElement === keyboard.value) event.preventDefault()
    event.stopPropagation()
  }
  return {
    cancelHold,
    listeners: {
      onTouchstartPassive: startHold,
      onTouchmovePassive: cancelHold,
      onTouchend: cancelHold,
      onTouchcancel: cancelHold,
      onMousedownCapture: preserveSelection,
      onCopyCapture: copyRows,
    },
  }
}
