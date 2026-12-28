import { computed, onScopeDispose, reactive, ref, watch, type Ref } from 'vue'
import type { CatalogFailure } from '../../ports/catalog'
import type { HistorySearchPage } from '../../domain/session'
import type { SessionRef } from '../../domain/scope'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'

type Scan = { cursor: string | null; excerpt?: string; partial: boolean }
export type SearchSource = {
  read(
    row: SessionRef,
    query: { text: string; cursor: string | null; archived: boolean; keywords: true },
    signal: AbortSignal,
  ): Promise<HistorySearchPage>
  classify: CatalogFailure
  current: (row: Row, signal: AbortSignal) => boolean
  expired: () => void
  forbidden: (row: Row) => void
}

const normalize = (value: string) => value.normalize('NFKC').toLowerCase()
export function useSessionSearch(
  rows: Readonly<Ref<Row[]>>,
  query: Ref<string>,
  archived: Readonly<Ref<boolean>>,
  source: SearchSource,
) {
  const terms = computed(() => normalize(query.value).split(/\s+/).filter(Boolean))
  const scans = reactive(new Map<string, Scan>())
  const busy = ref(false)
  let controller: AbortController | undefined
  function reset() {
    controller?.abort()
    controller = undefined
    scans.clear()
    busy.value = false
  }
  onScopeDispose(reset)
  const keys = computed(() => new Set(rows.value.map(rowKey)))
  watch(keys, (current) => {
    for (const key of scans.keys()) if (!current.has(key)) scans.delete(key)
  })
  const matches = computed(() => {
    const result = new Set<string>()
    if (terms.value.length)
      for (const row of rows.value) {
        const { thread, label, threadId } = row
        const fields = [thread.title, thread.cwd, label, threadId, thread.lastMessage?.preview ?? '']
        if (
          row.indexedHit ||
          fields.some((field) => {
            const value = normalize(field)
            return terms.value.every((term) => value.includes(term))
          })
        )
          result.add(rowKey(row))
      }
    return result
  })
  const results = computed(() =>
    !query.value
      ? rows.value
      : rows.value.filter((row) => matches.value.has(rowKey(row)) || scans.get(rowKey(row))?.excerpt),
  )
  const pending = computed(() =>
    rows.value
      .filter((row) => {
        const scan = scans.get(rowKey(row))
        return !scan || (!scan.excerpt && !!scan.cursor)
      })
      .sort((a, b) => Number(scans.has(rowKey(a))) - Number(scans.has(rowKey(b)))),
  )
  const status = computed(() => {
    if (busy.value) return '正在搜索历史消息…'
    if (!scans.size) return ''
    const partial = [...scans.values()].some((s) => s.partial)
    return '已查 ' + scans.size + ' 个会话' + (partial ? ' · 部分内容未能检查' : '')
  })
  async function scan() {
    if (!query.value || busy.value) return
    const batch = pending.value.slice(0, 6)
    busy.value = true
    const ctl = (controller = new AbortController())
    try {
      for (const row of batch) {
        const key = rowKey(row)
        if (ctl.signal.aborted || !source.current(row, ctl.signal)) break
        if (!keys.value.has(key)) continue
        const previous = scans.get(key)
        try {
          const page = await source.read(
            row,
            { text: query.value, cursor: previous?.cursor ?? null, archived: archived.value, keywords: true },
            ctl.signal,
          )
          if (!ctl.signal.aborted && source.current(row, ctl.signal) && keys.value.has(key))
            scans.set(key, {
              cursor: page.nextCursor ?? null,
              excerpt: page.matches[0]?.excerpt,
              partial: !!previous?.partial || !!page.partialCount || !!page.limitReached,
            })
        } catch (e) {
          if (ctl.signal.aborted || !source.current(row, ctl.signal)) break
          const failure = source.classify(e)
          if (failure === 'expired') {
            source.expired()
            break
          }
          if (failure === 'denied') source.forbidden(row)
          if (keys.value.has(key)) scans.set(key, { cursor: null, partial: true })
        }
      }
    } finally {
      if (controller === ctl) busy.value = false
    }
  }
  return { results, scans, busy, hasMore: computed(() => pending.value.length > 0), scan, status, reset }
}
