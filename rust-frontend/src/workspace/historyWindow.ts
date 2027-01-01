import { computed, ref, shallowRef, type ShallowRef } from 'vue'
import type { HistoryPage } from '../domain/session'
import { messageKey } from '../messageSearch'
import type { ReadingMark } from './readingPositions'
import { createTimelineBudget } from './timelineBudget'

/** Budget the selected transcript independently of the parked-view cache.
 * Only the existing reader writes scroll positions or starts a page read. */
export function useHistoryWindow(pages: ShallowRef<HistoryPage[]>) {
  const budget = createTimelineBudget()
  const extraPins = shallowRef<ReadonlySet<string>>(new Set())
  const historyLimited = ref(false)
  const trimmedGaps = computed(() => {
    const indices = new Set<number>()
    pages.value.forEach((page, index) => {
      if (index && budget.isTrimmed(page.nextCursor)) indices.add(index)
    })
    return indices
  })
  const trimmedTop = computed(() => budget.isTrimmed(pages.value[0]?.nextCursor ?? null))

  function fit(
    next: HistoryPage[],
    view: HTMLElement | null,
    anchor?: ReadingMark | null,
    requested?: HistoryPage,
  ) {
    if (!budget.overBudget(next)) {
      historyLimited.value = false
      return next
    }
    historyLimited.value = true
    if (!view?.clientHeight || document.visibilityState !== 'visible') return next
    // A range can span virtualized rows with no mounted message element.
    // Keep the entire selection intact until the user finishes copying.
    const selection = window.getSelection()
    if (selection && !selection.isCollapsed && selection.containsNode(view, true)) return next
    const pins = new Set(extraPins.value)
    if (anchor) pins.add(messageKey(anchor.turn, anchor.item))
    if (requested)
      for (const turn of requested.turns)
        for (const item of turn.items) pins.add(messageKey(turn.id, item.id))
    const bounds = view.getBoundingClientRect()
    const focused = document.activeElement?.closest('.turn')
    let visible = false
    for (const node of view.querySelectorAll<HTMLElement>('[data-message-key]')) {
      const rect = node.getBoundingClientRect()
      const inView = rect.bottom > bounds.top && rect.top < bounds.bottom
      visible ||= inView
      if ((inView || focused?.contains(node)) && node.dataset.messageKey) pins.add(node.dataset.messageKey)
    }
    // While the viewport is measuring placeholders, there is no safe anchor.
    if (!visible) return next
    const result = budget.trim(next, pins)
    historyLimited.value = budget.overBudget(result)
    return result
  }

  function clear() {
    budget.clear()
    extraPins.value = new Set()
    historyLimited.value = false
  }

  return {
    budget,
    extraPins,
    trimmedGaps,
    trimmedTop,
    historyLimited,
    fit,
    clear,
  }
}
