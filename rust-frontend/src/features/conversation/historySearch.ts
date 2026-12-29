import { computed, onBeforeUnmount, ref } from 'vue'
import { messageKey, type MessageMatch } from '../../messageSearch'
import type { HistorySearchPage, ItemContentPage } from '../../domain/session'
type Match = HistorySearchPage['matches'][number]
export type HistorySearchOptions = {
  threadId: string
  initialQuery: string
  returnTo?: HTMLElement | null
  connected: boolean
  findLoaded: (query: string) => MessageMatch[]
  searchPage: (query: string, cursor: string | null, signal: AbortSignal) => Promise<HistorySearchPage>
  readItem: (turnId: string, itemId: string, offset: number, signal: AbortSignal) => Promise<ItemContentPage>
}

export function useHistorySearch(props: HistorySearchOptions) {
  const query = ref(props.initialQuery),
    searched = ref(''),
    matches = ref<Match[]>([]),
    scanned = ref(0),
    partial = ref(0),
    cursor = ref<string | null>(null),
    busy = ref(false),
    error = ref(''),
    complete = ref(false)
  const preview = ref<{ target: Match; text: string; next: number | null } | null>(null)
  // History can match text beyond the loaded preview. Scan the chat once for the executed query.
  const loaded = computed(() => new Set(props.findLoaded(searched.value).map((match) => match.key)))
  const canLocate = (item: Match) => loaded.value.has(messageKey(item.turnId, item.itemId))
  let controller: AbortController | null = null,
    previewController: AbortController | null = null
  function closePreview() {
    previewController?.abort()
    preview.value = null
  }
  function stop() {
    controller?.abort()
    controller = null
    busy.value = false
  }
  onBeforeUnmount(() => {
    stop()
    previewController?.abort()
  })
  async function search(continueSearch = false) {
    if (busy.value || !props.connected || !query.value.trim()) return
    if (!continueSearch) {
      searched.value = query.value.trim()
      matches.value = []
      scanned.value = 0
      partial.value = 0
      cursor.value = null
      complete.value = false
      closePreview()
    }
    if (continueSearch && (!cursor.value || query.value.trim() !== searched.value)) return
    const current = new AbortController()
    controller = current
    busy.value = true
    error.value = ''
    try {
      const requestedCursor = cursor.value
      const page = await props.searchPage(searched.value, requestedCursor, current.signal)
      if (current.signal.aborted) return
      if (requestedCursor && page.nextCursor === requestedCursor) throw new Error('历史搜索分页未推进。')
      const seen = new Set(matches.value.map((m) => messageKey(m.turnId, m.itemId)))
      for (const item of page.matches) {
        const key = messageKey(item.turnId, item.itemId)
        if (!seen.has(key)) {
          seen.add(key)
          matches.value.push(item)
        }
      }
      scanned.value += page.scanned
      partial.value += page.partialCount
      cursor.value = page.nextCursor ?? null
      complete.value = !cursor.value
      if (page.limitReached) error.value = '已达本次 100 页扫描上限；结果不代表全部历史。'
      if (matches.value.length >= 200) {
        error.value = '结果已达 200 条上限，请缩小搜索词。'
        matches.value = matches.value.slice(0, 200)
        complete.value = true
        cursor.value = null
      }
    } catch (e) {
      if (!current.signal.aborted) error.value = (e as Error).message
    } finally {
      if (controller === current) {
        controller = null
        busy.value = false
      }
    }
  }
  async function read(match: Match, more = false) {
    previewController?.abort()
    const current = new AbortController()
    previewController = current
    const offset =
      more && preview.value?.target.itemId === match.itemId && preview.value.target.turnId === match.turnId
        ? (preview.value.next ?? 0)
        : 0
    try {
      const data = await props.readItem(match.turnId, match.itemId, offset, current.signal)
      if (current.signal.aborted) return
      preview.value = {
        target: match,
        text: (offset ? (preview.value?.text ?? '') : '') + data.text,
        next: data.nextOffset,
      }
    } catch (e) {
      if (!current.signal.aborted) error.value = (e as Error).message
    }
  }
  return {
    query,
    searched,
    matches,
    scanned,
    partial,
    cursor,
    busy,
    error,
    complete,
    preview,
    canLocate,
    closePreview,
    stop,
    search,
    read,
  }
}
