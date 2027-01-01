import { computed, onScopeDispose, ref, type Ref } from 'vue'
import type { CatalogSource, CatalogFailure } from '../../ports/catalog'
import {
  mergeCatalogPage,
  type CatalogPage,
  type CatalogQuery,
  type EnvironmentCatalogResult,
} from '../../domain/environment'
import { scopeKey, type EnvironmentScope } from '../../domain/scope'
import type { Filter } from '../../domain/catalog'

export const pageTimeout = '会话加载超时，请重试'

export type PaginationOptions = {
  catalog: Ref<EnvironmentCatalogResult[]>
  catalogQuery: Readonly<Ref<CatalogQuery>>
  filter: Readonly<Ref<Filter>>
  targetFilter: Readonly<Ref<string>>
  list: Readonly<Ref<HTMLElement | null>>
  readCatalogPage: CatalogSource['readCatalogPage']
  classify: CatalogFailure
  currentRowScope: (scope: EnvironmentScope) => boolean
  identityCurrent: (signal?: AbortSignal) => boolean
  refreshInProgress: () => boolean
  denyTarget: (target: string) => void
  report: (error: unknown, page: CatalogPage) => void
}

/** Cursor and depth state for the current verified catalog. The workspace owns authorization and refresh. */
export function useSessionPagination(options: PaginationOptions) {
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
  type RequestedPage = {
    scope: EnvironmentScope
    query: CatalogQuery
    depth: number
    cursor: string
    controller: AbortController
    deadline: AbortSignal
  }
  const paginationReads = new Map<string, RequestedPage>()
  // Only preserve an explicit next-page request interrupted by our own catalog refresh.
  // No automatic retry after denied, invalid or failed reads.
  const interruptedDepths = new Map<string, RequestedPage>()
  const queuedDuringRefresh = new Map<string, RequestedPage>()
  const paginating = ref(new Set<string>())
  const refreshAffordances = ref<CatalogPage[]>([])
  let previousListTop = 0
  // Focus, scroll anchoring and a successful retry can all move the list.
  // A downward gesture allows a single continuation, including touch inertia.
  let scrolling = false
  let touch: Touch | undefined
  function listGesture(event: Event | TouchEvent | KeyboardEvent | WheelEvent | PointerEvent) {
    if ('touches' in event) {
      const point = event.touches.length === 1 ? event.touches[0] : undefined
      if (event.type === 'touchstart') touch = point
      else if (event.type === 'touchcancel' || !point || point.identifier !== touch?.identifier)
        touch = undefined
      scrolling =
        !!touch && !!point && touch.clientY - point.clientY > Math.abs(touch.clientX - point.clientX)
    } else if ('key' in event)
      scrolling =
        ['ArrowDown', 'PageDown', 'End'].includes(event.key) ||
        (event.key === ' ' && event.target === list.value && !event.shiftKey)
    else if ('deltaY' in event) scrolling = event.deltaY > 0 && !event.ctrlKey
    else scrolling = 'pointerType' in event && event.pointerType === 'mouse' && event.button === 0
  }
  function clearGesture() {
    scrolling = false
    touch = undefined
  }
  const pageable = computed(() => {
    if (filter.value === 'loaded') return []
    const pages = catalog.value.flatMap((r) =>
      r.kind === 'ready' && r.page.nextCursor && (!targetFilter.value || targetFilter.value === r.page.target)
        ? [r.page]
        : [],
    )
    // Active-first projection temporarily has no native history cursor.
    // Keep the old continuation *button* until refresh ends, without placing
    // stale cursor data into the authoritative catalog or issuing a stale read.
    return [
      ...pages,
      ...refreshAffordances.value.filter(
        (page) =>
          (!targetFilter.value || targetFilter.value === page.target) &&
          currentRowScope(page) &&
          !pages.some((item) => scopeKey(item) === scopeKey(page)),
      ),
    ]
  })
  // Refresh can spend the entire user deadline on the first page, before a
  // continuation even has a transport. Retire only this exact intent.
  function expire(request: RequestedPage) {
    const { scope, cursor } = request
    const key = scopeKey(scope)
    if (queuedDuringRefresh.get(key) === request) queuedDuringRefresh.delete(key)
    else if (interruptedDepths.get(key) === request) interruptedDepths.delete(key)
    else if (paginationReads.get(scope.target) === request) paginationReads.delete(scope.target)
    else return
    paginating.value.delete(scope.target)
    if (!visibleRequest(request)) return
    const page = pageable.value.find((item) => scopeKey(item) === key && item.nextCursor === cursor)
    if (page) report(new Error(pageTimeout), page)
  }
  async function loadMore(page: CatalogPage, queued?: RequestedPage) {
    clearGesture()
    if (!page.nextCursor || paginationReads.has(page.target) || !identityCurrent()) return
    if (refreshInProgress() && paginating.value.has(page.target)) return
    const key = scopeKey(page)
    const cursor = page.nextCursor
    const requested = catalogQuery.value
    const request = queued ?? {
      scope: { target: page.target, epoch: page.epoch },
      query: requested,
      depth: (pageCounts.get(key) ?? 1) + 1,
      cursor,
      controller: new AbortController(),
      deadline: AbortSignal.timeout(12000),
    }
    if (!visibleRequest(request) || request.deadline.aborted) return
    if (queued) request.cursor = cursor
    else request.deadline.addEventListener('abort', () => expire(request), { once: true })
    // A click dispatched just before the disabled button is rendered must not
    // disappear. Only accept the currently displayed, exact cursor.
    if (refreshInProgress()) {
      if (pageable.value.some((item) => scopeKey(item) === key && item.nextCursor === cursor)) {
        queuedDuringRefresh.set(key, request)
        paginating.value.add(page.target)
      }
      return
    }
    const { controller: ctl, deadline } = request
    queuedDuringRefresh.delete(key)
    paginationReads.set(page.target, request)
    paginating.value.add(page.target)
    const signal = AbortSignal.any([ctl.signal, deadline])
    const current = () =>
      paginationReads.get(page.target) === request &&
      !ctl.signal.aborted &&
      identityCurrent(ctl.signal) &&
      requested.search === catalogQuery.value.search &&
      requested.archived === catalogQuery.value.archived &&
      currentRowScope(page)
    try {
      const next = await readCatalogPage(page, requested, cursor, signal)
      if (!current() || !visibleRequest(request)) return
      signal.throwIfAborted()
      const existing = catalog.value.find(
        (item) => item.kind === 'ready' && scopeKey(item.page) === key && item.page.nextCursor === cursor,
      )
      if (!existing || existing.kind !== 'ready' || next.target !== page.target || next.epoch !== page.epoch)
        return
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
      const kind = options.classify(e)
      if (kind === 'denied') denyTarget(page.target)
      else if (kind === 'expired') report(e, page)
      else if (visibleRequest(request)) report(signal.aborted ? new Error(pageTimeout) : e, page)
    } finally {
      if (paginationReads.get(page.target) === request) {
        paginationReads.delete(page.target)
        paginating.value.delete(page.target)
      }
    }
  }
  function scrollSessionList(errors: WeakMap<CatalogPage, string>) {
    const el = list.value
    if (!el) return
    const down = el.scrollTop > previousListTop
    previousListTop = el.scrollTop
    if (!scrolling || !down || refreshInProgress() || el.scrollHeight - el.scrollTop - el.clientHeight > 120)
      return
    const next = pageable.value.find((item) => !paginationReads.has(item.target) && !errors.has(item))
    if (next) void loadMore(next)
  }
  function cancelReads() {
    for (const read of paginationReads.values()) read.controller.abort()
    paginationReads.clear()
    paginating.value.clear()
  }
  function visibleRequest(request: RequestedPage) {
    return (
      filter.value !== 'loaded' &&
      (!targetFilter.value || targetFilter.value === request.scope.target) &&
      request.query.search === catalogQuery.value.search &&
      request.query.archived === catalogQuery.value.archived &&
      identityCurrent() &&
      currentRowScope(request.scope)
    )
  }
  function pausePaginationForRefresh() {
    refreshAffordances.value = [...pageable.value]
    interruptedDepths.clear()
    for (const read of paginationReads.values()) {
      if (visibleRequest(read)) interruptedDepths.set(scopeKey(read.scope), read)
    }
    cancelReads()
    for (const request of interruptedDepths.values()) paginating.value.add(request.scope.target)
  }
  function finishPaginationRefresh(resumeQueued = false) {
    const queued = [...queuedDuringRefresh.values()]
    queuedDuringRefresh.clear()
    interruptedDepths.clear()
    refreshAffordances.value = []
    for (const target of paginating.value) if (!paginationReads.has(target)) paginating.value.delete(target)
    if (!resumeQueued) return
    for (const request of queued) {
      if (!visibleRequest(request) || (pageCounts.get(scopeKey(request.scope)) ?? 1) >= request.depth)
        continue
      const page = pageable.value.find((item) => scopeKey(item) === scopeKey(request.scope))
      if (page) void loadMore(page, request)
    }
  }
  function cancelPage(scope: EnvironmentScope, resetDepth = false) {
    const key = scopeKey(scope)
    if (resetDepth) pageCounts.delete(key)
    const read = paginationReads.get(scope.target)
    if (read && scopeKey(read.scope) === key) {
      read.controller.abort()
      paginationReads.delete(scope.target)
    }
    interruptedDepths.delete(key)
    queuedDuringRefresh.delete(key)
    refreshAffordances.value = refreshAffordances.value.filter((page) => scopeKey(page) !== key)
    if (!paginationReads.has(scope.target)) paginating.value.delete(scope.target)
  }
  function cancelPagination() {
    cancelReads()
    finishPaginationRefresh()
  }

  onScopeDispose(cancelPagination)
  const completedDepth = (scope: EnvironmentScope) => pageCounts.get(scopeKey(scope)) ?? 1
  function requestedDepth(scope: EnvironmentScope) {
    const completed = completedDepth(scope)
    // A new click during the refresh is not part of its snapshot. Let that
    // refresh finish first; otherwise a slow continuation holds refreshScope
    // open and a newer revision cannot interrupt the explicit read.
    const intent = interruptedDepths.get(scopeKey(scope))
    return intent && visibleRequest(intent) ? Math.max(completed, intent.depth) : completed
  }
  function clearDepths() {
    clearGesture()
    pageCounts.clear()
    finishPaginationRefresh()
  }
  function commitDepths(completed: ReadonlyMap<string, number>, live: ReadonlySet<string>) {
    pageCounts.clear()
    interruptedDepths.clear()
    for (const [key, depth] of completed) if (live.has(key)) pageCounts.set(key, depth)
  }
  return {
    pageable,
    paginating,
    loadMore,
    listGesture,
    scrollSessionList,
    cancelPage,
    cancelPagination,
    pausePaginationForRefresh,
    finishPaginationRefresh,
    previousPage(page: CatalogPage) {
      return refreshAffordances.value.find(
        (item) => scopeKey(item) === scopeKey(page) && item.nextCursor === page.nextCursor,
      )
    },
    // A poll may rebuild the first page, but it cannot renew the user's deadline.
    continuationDeadline(scope: EnvironmentScope, depth: number) {
      const read = interruptedDepths.get(scopeKey(scope))
      if (read && read.depth === depth && visibleRequest(read)) return read.deadline
    },
    completedDepth,
    requestedDepth,
    clearDepths,
    commitDepths,
  }
}
