import { ref, watch } from 'vue'
import type { ActivityPage, Item } from '../../domain/session'

export type ActivityPages = {
  connected: boolean
  loadPage(cursor: string | null, signal: AbortSignal): Promise<ActivityPage>
}

export function useActivityPages(source: ActivityPages) {
  const loaded = ref(false)
  const loading = ref(false)
  const error = ref('')
  const items = ref<Item[]>([])
  const cursor = ref<string | null>(null)
  const visited = new Set<string>()
  let controller: AbortController | null = null
  let retryEarlier = false
  function cancel() {
    controller?.abort()
    controller = null
    loading.value = false
  }
  async function load(earlier = false) {
    if (loading.value || !source.connected || (earlier && !cursor.value)) return
    loading.value = true
    const current = (controller = new AbortController())
    error.value = ''
    try {
      const previous = earlier ? cursor.value : null
      const page = await source.loadPage(previous, current.signal)
      if (current.signal.aborted) return
      if (!previous) visited.clear()
      if (previous && page.nextCursor && (page.nextCursor === previous || visited.has(page.nextCursor)))
        throw new Error('执行记录分页游标未推进。')
      if (previous) visited.add(previous)
      const ordered = earlier ? [...page.items, ...items.value] : page.items
      items.value = [...new Map(ordered.map((item) => [item.id, item])).values()]
      cursor.value = page.nextCursor
      loaded.value = true
    } catch (e) {
      if (!current.signal.aborted) {
        // A failed reconnect was a head read, even if a retained page has a cursor.
        retryEarlier = earlier
        error.value = (e as Error).message
      }
    } finally {
      if (controller === current) {
        controller = null
        loading.value = false
      }
    }
  }

  watch(
    () => source.connected,
    (connected, _previous, cleanup) => {
      if (connected) void load()
      cleanup(cancel)
    },
    { immediate: true },
  )
  return { loaded, loading, error, items, cursor, load, retry: () => load(retryEarlier) }
}
