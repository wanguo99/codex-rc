import { messageKey } from '../messageSearch'
import type { ReadingMark } from '../ports/reading'

/** The last exact offset belongs to this reader and this scroll position. */
export function createReadingAnchor(depth: () => number) {
  const blocks = 'p,li,pre,h1,h2,h3,blockquote'
  let aligned: ReadingMark | undefined
  function capture(view: HTMLElement): ReadingMark | null {
    const top = view.getBoundingClientRect().top
    for (const node of view.querySelectorAll<HTMLElement>('[data-message-key]')) {
      const rect = node.getBoundingClientRect()
      if (rect.bottom <= top || !node.dataset.messageKey) continue
      const [turn, item] = JSON.parse(node.dataset.messageKey)
      const parts = Array.from(node.querySelectorAll(blocks))
      const block = parts.findIndex((p) => p.getBoundingClientRect().bottom > top)
      const anchor = parts[block]?.getBoundingClientRect() ?? rect
      // Some browsers round scrollTop to whole pixels even for fractional
      // row heights. Reusing the original target keeps those fractions from
      // accumulating on each prepend while the user reads the same row.
      let offset = rect.top - top
      if (
        aligned &&
        aligned.turn === turn &&
        aligned.item === item &&
        aligned.width === view.clientWidth &&
        Math.abs(offset - aligned.offset) < 1
      )
        offset = aligned.offset
      return {
        turn,
        item,
        width: view.clientWidth,
        block,
        fraction: Math.min(1, Math.max(0, (top - anchor.top) / Math.max(1, anchor.height))),
        offset,
        pages: depth(),
      }
    }
    return null
  }
  function align(view: HTMLElement, mark?: ReadingMark | null) {
    if (!mark) return false
    const node = view.querySelector<HTMLElement>(
      '[data-message-key="' + CSS.escape(messageKey(mark.turn, mark.item)) + '"]',
    )
    if (!node) return false
    const top = view.getBoundingClientRect().top
    if (mark.width === view.clientWidth) {
      view.scrollTop += node.getBoundingClientRect().top - top - mark.offset
      aligned = mark
    } else {
      aligned = undefined
      const rect = (node.querySelectorAll(blocks)[mark.block] ?? node).getBoundingClientRect()
      view.scrollTop += rect.top - top + rect.height * mark.fraction
    }
    return true
  }
  return [
    capture,
    align,
    () => {
      aligned = undefined
    },
  ] as const
}
