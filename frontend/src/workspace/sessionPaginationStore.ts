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
  type RequestedPage = { scope: EnvironmentScope; query: CatalogQuery; depth: number; deadline: AbortSignal }
  const paginationReads = new Map<string, RequestedPage & { controller: AbortController }>()
  // Only preserve an explicit next-page request interrupted by our own catalog refresh.
  // No automatic retry after denied, invalid or failed reads.
  const interruptedDepths = new Map<string, RequestedPage>()
  const queuedDuringRefresh = new Map<string, RequestedPage>()
  const failures = ref(new Map<string, { cursor: string; message: string }>())
  function pageError(page: CatalogPage) {
    const issue = failures.value.get(scopeKey(page))
    return issue?.cursor === page.nextCursor ? issue?.message : undefined
  }
  const paginating = ref(new Set<string>())
  const refreshAffordances = ref<CatalogPage[]>([])
  let previousListTop = 0
  // A page insertion, button focus or scroll anchoring can also fire scroll.
  // Consume one user gesture per continuation, including a manual retry.
  let scrolling = false
  let touch: Touch | undefined
  function listGesture(event: Event | TouchEvent | KeyboardEvent | WheelEvent) {
    if ('touches' in event) {
      const point = event.touches[0]
      // A horizontal swipe never scrolls the list or emits scrollend. Keep
      // an upward swipe armed through touchend for its inertial scroll.
      if (event.type === 'touchmove')
        scrolling = !!touch && touch.clientY - point.clientY > Math.abs(touch.clientX - point.clientX)
      else {
        scrolling = false
        touch = event.touches.length === 1 ? point : undefined
      }
    } else if ('key' in event)
      scrolling =
        ['ArrowDown', 'PageDown', 'End'].includes(event.key) ||
        (event.key === ' ' && event.target === list.value && !event.shiftKey)
    else if ('deltaY' in event) scrolling = event.deltaY > 0
    else scrolling = event.type !== 'scrollend'
  }
  const matchesTarget = (scope: EnvironmentScope) =>
    !targetFilter.value || targetFilter.value === scope.target
  const pageable = computed(() => {
    if (filter.value === 'loaded') return []
    const pages = catalog.value.flatMap((r) =>
      r.kind === 'ready' && r.page.nextCursor && matchesTarget(r.page) ? [r.page] : [],
    )
    // Active-first projection temporarily has no native history cursor.
    // Keep the old continuation *button* until refresh ends, without placing
    // stale cursor data into the authoritative catalog or issuing a stale read.
    return [
      ...pages,
      ...refreshAffordances.value.filter(
        (page) =>
          matchesTarget(page) &&
          currentRowScope(page) &&
          !pages.some((item) => scopeKey(item) === scopeKey(page)),
      ),
    ]
  })
  function pageFailure(intent: RequestedPage, cursor: string, error: unknown) {
    const message = intent.deadline.aborted
      ? '会话加载超时，请重试'
      : error instanceof ApiError && error.status === 503
        ? error.message
        : ''
    if (message) failures.value.set(scopeKey(intent.scope), { cursor, message })
    return !!message
  }
  // A revision refresh may take over an explicit continuation. Only that
  // page inherits the original deadline. Earlier pages are passive reads.
  async function readContinuation(
    page: CatalogPage,
    query: CatalogQuery,
    cursor: string,
    parent: AbortSignal,
    depth: number,
  ) {
    const key = scopeKey(page)
    const intent = interruptedDepths.get(key)
    if (intent?.depth !== depth) return readCatalogPage(page, query, cursor, parent)
    const signal = AbortSignal.any([parent, intent.deadline])
    try {
      signal.throwIfAborted()
      const next = await readCatalogPage(page, query, cursor, signal)
      signal.throwIfAborted()
      if (!visibleRequest(intent)) return
      failures.value.delete(key)
      return next
    } catch (e) {
      if (parent.aborted || !visibleRequest(intent)) return
      if (!pageFailure(intent, cursor, e)) throw e
    }
  }
  async function loadMore(page: CatalogPage, deadline = AbortSignal.timeout(12000)) {
    scrolling = false
    touch = undefined
    if (!page.nextCursor || paginationReads.has(page.target) || !identityCurrent()) return
    const key = scopeKey(page)
    const cursor = page.nextCursor
    const requested = catalogQuery.value
    const request: RequestedPage = {
      scope: { target: page.target, epoch: page.epoch },
      query: requested,
      depth: completedDepth(page) + 1,
      deadline,
    }
    if (!visibleRequest(request)) return
    // A click dispatched just before the disabled button is rendered must not
    // disappear. Only accept the currently displayed, exact cursor.
    if (refreshInProgress()) {
      if (pageable.value.some((item) => scopeKey(item) === key && item.nextCursor === cursor)) {
        queuedDuringRefresh.set(key, request)
        paginating.value.add(page.target)
      }
      return
    }
    const ctl = new AbortController()
    paginationReads.set(page.target, { ...request, controller: ctl })
    paginating.value.add(page.target)
    try {
      const signal = AbortSignal.any([ctl.signal, deadline])
      signal.throwIfAborted()
      const next = await readCatalogPage(page, requested, cursor, signal)
      signal.throwIfAborted()
      if (!visibleRequest(request)) return
      const existing = catalog.value.find(
        (item) => item.kind === 'ready' && scopeKey(item.page) === key && item.page.nextCursor === cursor,
      )
      if (existing?.kind !== 'ready' || scopeKey(next) !== key) return
      if (next.nextCursor === cursor) throw new Error('会话分页未推进。')
      catalog.value = catalog.value.map((item) =>
        item === existing
          ? {
              kind: 'ready',
              page: mergeCatalogPage(existing.page, next),
            }
          : item,
      )
      failures.value.delete(key)
      pageCounts.set(key, request.depth)
    } catch (e) {
      if (ctl.signal.aborted || !visibleRequest(request)) return
      if (e instanceof ApiError && [403, 404].includes(e.status)) {
        failures.value.delete(key)
        denyTarget(page.target)
      } else if (!pageFailure(request, cursor, e)) report(e)
    } finally {
      if (paginationReads.get(page.target)?.controller === ctl) {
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
    if (!scrolling || !down || refreshInProgress() || el.scrollHeight - el.scrollTop - el.clientHeight > 120)
      return
    const next = pageable.value.find((item) => !paginationReads.has(item.target) && !pageError(item))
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
      matchesTarget(request.scope) &&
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
      if (!visibleRequest(request) || completedDepth(request.scope) >= request.depth) continue
      const page = pageable.value.find((item) => scopeKey(item) === scopeKey(request.scope))
      if (page) void loadMore(page, request.deadline)
    }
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
    scrolling = false
    failures.value.clear()
    pageCounts.clear()
    finishPaginationRefresh()
  }
  function commitDepths(completed: ReadonlyMap<string, number>, live: ReadonlySet<string>) {
    pageCounts.clear()
    interruptedDepths.clear()
    for (const key of failures.value.keys()) if (!live.has(key)) failures.value.delete(key)
    for (const [key, depth] of completed) if (live.has(key)) pageCounts.set(key, depth)
  }
  return {
    pageable,
    pageError,
    paginating,
    loadMore,
    readContinuation,
    listGesture,
    scrollSessionList,
    cancelPagination,
    pausePaginationForRefresh,
    finishPaginationRefresh,
    completedDepth,
    requestedDepth,
    clearDepths,
    commitDepths,
  }
}
