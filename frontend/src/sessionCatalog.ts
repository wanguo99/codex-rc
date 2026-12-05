// A bounded, read-only directory of saved root sessions. Never resumes a thread.
import { computed, ref } from 'vue'
import { normalizeThread, type ThreadSummary, type WireThread } from './types'

type Page = { threads: WireThread[]; nextCursor: string | null }
type Request = <T>(path: string, body?: unknown, signal?: AbortSignal) => Promise<T>
const INITIAL_PAGES = 2 // 100 metadata rows per page; no transcripts.
const REFRESH_MS = 60_000
const MAX_REFRESH_PAGES = 20

export function useSessionCatalog(request: Request) {
  const rows = ref<ThreadSummary[]>([]),
    matches = ref<ThreadSummary[]>([]),
    cursor = ref<string | null>(null),
    searchCursor = ref<string | null>(null),
    loading = ref(false),
    searching = ref(false),
    error = ref(''),
    searchError = ref(''),
    query = ref('')
  const searchRows = computed(() => (query.value ? matches.value : []))
  const all = computed(() => [
    ...new Map([...searchRows.value, ...rows.value].map((t) => [t.id, t])).values(),
  ])
  const more = computed(() => Boolean(cursor.value || (query.value && searchCursor.value)))
  let generation = 0,
    searchGeneration = 0,
    pages = 0,
    checkedAt = 0,
    task: Promise<void> | null = null,
    mainAbort = new AbortController(),
    searchAbort = new AbortController()

  async function fetchPage(next: string | null, term: string, signal: AbortSignal): Promise<Page> {
    const params = new URLSearchParams({ kind: 'catalog' })
    if (next) params.set('cursor', next)
    if (term) params.set('search', term)
    return request<Page>('/api/v1/threads?' + params, undefined, signal)
  }
  function addPage(previous: ThreadSummary[], page: Page) {
    return [...new Map([...previous, ...page.threads.map(normalizeThread)].map((t) => [t.id, t])).values()]
  }
  async function readMain(reset: boolean) {
    if (task) return task
    if (!reset && !cursor.value) return
    const gen = generation
    loading.value = true
    checkedAt = Date.now()
    error.value = ''
    const run = async () => {
      try {
        let next = reset ? null : cursor.value
        let data = reset ? [] : rows.value
        let read = 0
        const count = reset ? Math.min(MAX_REFRESH_PAGES, Math.max(INITIAL_PAGES, pages)) : 1
        do {
          const page = await fetchPage(next, '', mainAbort.signal)
          if (gen !== generation) return
          data = addPage(data, page)
          if (page.nextCursor && page.nextCursor === next) throw new Error('会话目录分页未推进')
          next = page.nextCursor
          read++
        } while (next && read < count)
        rows.value = data
        cursor.value = next
        pages = reset ? read : pages + read
        checkedAt = Date.now()
      } catch (e) {
        if (gen === generation && (e as Error).name !== 'AbortError') error.value = (e as Error).message
      } finally {
        if (gen === generation) {
          loading.value = false
          task = null
        }
      }
    }
    task = run()
    return task
  }
  async function reload(invalidate = false) {
    const term = query.value
    if (invalidate) cancelReads()
    const gen = generation
    await readMain(true)
    if (gen === generation && term && term === query.value) await search(term, false, true)
  }

  function ensure() {
    if (!task && (!checkedAt || Date.now() - checkedAt >= REFRESH_MS)) {
      // Retry transient failures on the same interval, without erasing prior rows.
      void reload()
    }
  }
  async function search(term: string, append = false, retain = false) {
    term = term.trim()
    if (append && (searching.value || !searchCursor.value || term !== query.value)) return
    searchAbort.abort()
    searchAbort = new AbortController()
    const gen = ++searchGeneration
    const next = append ? searchCursor.value : null
    if (!append) {
      query.value = term
      if (!retain) matches.value = []
      searchCursor.value = null
    }
    searchError.value = ''
    searching.value = Boolean(term)
    if (!term) return
    try {
      const page = await fetchPage(next, term, searchAbort.signal)
      if (gen !== searchGeneration) return
      if (page.nextCursor && page.nextCursor === next) throw new Error('搜索分页未推进')
      matches.value = addPage(append ? matches.value : [], page)
      searchCursor.value = page.nextCursor
    } catch (e) {
      if (gen === searchGeneration && (e as Error).name !== 'AbortError')
        searchError.value = (e as Error).message
    } finally {
      if (gen === searchGeneration) searching.value = false
    }
  }
  function loadMore() {
    return query.value && searchCursor.value ? search(query.value, true) : readMain(false)
  }
  async function contains(id: string, signal: AbortSignal) {
    const page = await fetchPage(null, id, signal)
    return page.threads.some((row) => row.id === id)
  }
  function cancelReads() {
    generation++
    searchGeneration++
    mainAbort.abort()
    searchAbort.abort()
    mainAbort = new AbortController()
    searchAbort = new AbortController()
    loading.value = searching.value = false
    task = null
    checkedAt = 0
  }
  function remove(id: string) {
    // A lifecycle result must not be undone by a stale in-flight directory page.
    cancelReads()
    rows.value = rows.value.filter((t) => t.id !== id)
    matches.value = matches.value.filter((t) => t.id !== id)
  }
  function reset() {
    generation++
    searchGeneration++
    mainAbort.abort()
    searchAbort.abort()
    mainAbort = new AbortController()
    searchAbort = new AbortController()
    rows.value = []
    matches.value = []
    cursor.value = null
    searchCursor.value = null
    query.value = ''
    error.value = searchError.value = ''
    loading.value = searching.value = false
    pages = checkedAt = 0
    task = null
  }
  return {
    all,
    loading,
    searching,
    error,
    searchError,
    more,
    ensure,
    reload,
    loadMore,
    contains,
    search,
    remove,
    reset,
  }
}
