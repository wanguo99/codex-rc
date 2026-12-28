import { ref } from 'vue'
import type { HistoryPage } from '../../domain/session'
import { mergePages } from '../../domain/liveTranscript'

export function useAgentHistory() {
  const history = ref<HistoryPage>()
  const seen = new Set<string>()
  function clear() {
    history.value = undefined
    seen.clear()
  }
  function accept(page: HistoryPage, cursor: string | null) {
    // Record only successful reads. A transient failure may retry the same
    // cursor, while any cycle, including a longer one, invalidates the list.
    if (!cursor) clear()
    else seen.add(cursor)
    if (page.nextCursor && seen.has(page.nextCursor)) throw new Error('历史分页未推进。')
    history.value = history.value ? { ...page, turns: mergePages(page.turns, history.value.turns) } : page
  }
  return { history, clear, accept }
}
