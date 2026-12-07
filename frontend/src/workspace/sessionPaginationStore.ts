import { computed, onScopeDispose, ref, type Ref } from 'vue'
import type { WorkspaceAdapter } from '../adapters/ports'
import { ApiError } from '../api'
import {
  mergeCatalogPage,
  type CatalogPage,
  type CatalogQuery,
  type EnvironmentCatalogResult,
} from '../domain/environment'
import { scopeKey, type EnvironmentScope } from '../domain/scope'
import type { Filter } from '../domain/catalog'

type Options = {
  catalog: Ref<EnvironmentCatalogResult[]>
  catalogQuery: Readonly<Ref<CatalogQuery>>
  filter: Readonly<Ref<Filter>>
  targetFilter: Readonly<Ref<string>>
  list: Readonly<Ref<HTMLElement | null>>
  readCatalogPage: WorkspaceAdapter['readCatalogPage']
  currentRowScope: (scope: EnvironmentScope) => boolean
  identityCurrent: (signal?: AbortSignal) => boolean
  refreshInProgress: () => boolean
  denyTarget: (target: string) => void
  report: (error: unknown) => void
}

/** Cursor and depth state for the current verified catalog. The workspace owns authorization and refresh. */
export function useSessionPagination(options: Options) {
  const {
    catalog,
    catalogQuery,
    filter,
    targetFilter,
    list,
    readCatalogPage,
    currentRowScope,
    identityCurrent,
    refreshInProgress,
    denyTarget,
    report,
  } = options
  const pageCounts = new Map<string, number>()
  const paginationReads = new Map<string, AbortController>()
  const paginating = ref(new Set<string>())
  let previousListTop = 0
  const pageable = computed(() =>
    filter.value === 'loaded'
      ? []
      : catalog.value.flatMap((r) =>
          r.kind === 'ready' &&
          r.page.nextCursor &&
          (!targetFilter.value || targetFilter.value === r.page.target)
            ? [r.page]
            : [],
        ),
  )
  async function loadMore(page: CatalogPage) {
    if (refreshInProgress() || !page.nextCursor || paginationReads.has(page.target) || !identityCurrent())
      return
    const key = scopeKey(page)
    const cursor = page.nextCursor
    const requested = catalogQuery.value
    const ctl = new AbortController()
    paginationReads.set(page.target, ctl)
    paginating.value.add(page.target)
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)])
    const current = () =>
      identityCurrent(signal) &&
      requested.search === catalogQuery.value.search &&
      requested.archived === catalogQuery.value.archived &&
      currentRowScope(page)
    try {
      const next = await readCatalogPage(page, requested, cursor, signal)
      if (!current()) return
      const existing = catalog.value.find(
        (item) => item.kind === 'ready' && scopeKey(item.page) === key && item.page.nextCursor === cursor,
      )
      if (!existing || existing.kind !== 'ready' || next.target !== page.target || next.epoch !== page.epoch)
        return
      if (next.nextCursor === cursor) throw new Error('会话分页未推进。')
      catalog.value = catalog.value.map((item) =>
        item === existing
          ? {
              kind: 'ready',
              page: mergeCatalogPage(existing.page, next),
            }
          : item,
      )
      pageCounts.set(key, (pageCounts.get(key) ?? 1) + 1)
    } catch (e) {
      if (!current()) return
      if (e instanceof ApiError && [403, 404].includes(e.status)) {
        denyTarget(page.target)
      } else report(e)
    } finally {
      if (paginationReads.get(page.target) === ctl) {
        paginationReads.delete(page.target)
        paginating.value.delete(page.target)
      }
    }
  }
  function scrollSessionList() {
    const el = list.value
    if (!el) return
    const down = el.scrollTop > previousListTop
    previousListTop = el.scrollTop
    if (!down || refreshInProgress() || el.scrollHeight - el.scrollTop - el.clientHeight > 120) return
    const next = pageable.value.find((item) => !paginationReads.has(item.target))
    if (next) void loadMore(next)
  }
  function cancelPagination() {
    for (const ctl of paginationReads.values()) ctl.abort()
    paginationReads.clear()
    paginating.value.clear()
  }

  onScopeDispose(cancelPagination)
  const requestedDepth = (scope: EnvironmentScope) => pageCounts.get(scopeKey(scope)) ?? 1
  const clearDepths = () => pageCounts.clear()
  function commitDepths(completed: ReadonlyMap<string, number>, live: ReadonlySet<string>) {
    clearDepths()
    for (const [key, depth] of completed) if (live.has(key)) pageCounts.set(key, depth)
  }
  return {
    pageable,
    paginating,
    loadMore,
    scrollSessionList,
    cancelPagination,
    requestedDepth,
    clearDepths,
    commitDepths,
  }
}
