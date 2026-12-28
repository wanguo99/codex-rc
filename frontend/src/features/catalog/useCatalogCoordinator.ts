import type { Ref } from 'vue'
import { mergeActiveCatalog, type CatalogPage } from '../../domain/environment'
import {
  scopeKey,
  type EnvironmentScope,
  type EnvironmentVersions,
  type IdentityContext,
  type SessionRef,
} from '../../domain/scope'
import { runCatalogRefresh, continueCatalog } from './catalogRefresh'
import { loadedState, resultTarget, type useSessionCatalog, type SessionRowRef } from './sessionCatalogStore'
import { useSessionPagination, type PaginationOptions } from './sessionPaginationStore'
import type { CatalogSource } from '../../ports/catalog'

type Access = {
  allowed: Set<string>
  manageable: Set<string>
  scopeValid(scope: EnvironmentScope): boolean
}
type PendingRead = { index: unknown; error: unknown }
type Options<P extends PendingRead> = Omit<
  PaginationOptions,
  'catalog' | 'currentRowScope' | 'readCatalogPage'
> & {
  projection: ReturnType<typeof useSessionCatalog>
  source: CatalogSource
  versions: Readonly<Ref<EnvironmentVersions | null>>
  loading: Ref<boolean>
  current: Readonly<Ref<SessionRowRef | null | undefined>>
  label(target: string): string
  schedule(): void
  auth: {
    identity: IdentityContext
    revalidateRecovery(identity: IdentityContext, signal: AbortSignal): Promise<boolean>
  }
  reason(cause: unknown): string
  readIndex(scope: EnvironmentScope, signal: AbortSignal): Promise<P>
  currentIndexRead(read: NoInfer<P>, allowExpired: boolean): boolean
  publishIndex(read: NoInfer<P>): void
  forgetIndex(target: string): void
  clearDeniedTarget(target: string, manageable: Set<string>): void
  unavailable(target: string): void
  unloaded(prior: SessionRef): void
  onActive(page: CatalogPage, signal: AbortSignal): Promise<string | null>
  onReady(
    page: CatalogPage,
    signal: AbortSignal,
    earlySelection: string | null,
    currentRefresh: () => boolean,
    reportHistory: (error: unknown) => void,
  ): Promise<void>
}

// Each target has an independent deadline. Publish an authorized live snapshot
// as soon as its pending index is verified, without waiting for peer histories.
export function useCatalogCoordinator<P extends PendingRead>(options: Options<P>) {
  const {
    source,
    auth: props,
    projection,
    versions,
    loading,
    current,
    label,
    schedule,
    readIndex,
    currentIndexRead,
    publishIndex,
    clearDeniedTarget,
    classify,
  } = options
  const { catalog, replaceCatalog, currentRowScope } = projection
  const pagination = useSessionPagination({
    ...options,
    catalog,
    currentRowScope,
    readCatalogPage: (scope, query, cursor, signal) => source.readCatalogPage(scope, query, cursor, signal),
  })
  const { requestedDepth, completedDepth } = pagination
  const isDeniedOrExpired = (cause: unknown) => {
    const kind = classify(cause)
    return kind === 'denied' || kind === 'expired'
  }
  async function readCatalog(
    { allowed, manageable, scopeValid }: Access,
    priority: string | undefined,
    refreshSignal: AbortSignal,
    currentRefresh: () => boolean,
  ) {
    const requested = options.catalogQuery.value
    const completedDepths = new Map<string, number>()
    const pageFailures: string[] = []
    const deniedTargets = new Set<string>()
    function denyTarget(target: string) {
      deniedTargets.add(target)
      clearDeniedTarget(target, manageable)
      loading.value = false
    }
    async function readTarget(target: string) {
      const targetCtl = new AbortController()
      const signal = AbortSignal.any([refreshSignal, targetCtl.signal, AbortSignal.timeout(12000)])
      const known = versions.value?.[target]
      let indexScope = known ? { target, epoch: known.epoch } : null
      // Known epochs allow pending state and first page to be fetched in
      // parallel. Both endpoints independently authorize the current owner.
      let indexRead = indexScope ? readIndex(indexScope, signal) : null
      let page: CatalogPage | null = null
      let activePage: CatalogPage | null = null
      let lastProjection: CatalogPage | null = null
      let retainedHistory = false
      let earlySelection: string | null = null
      let depth = 1
      function reportHistory(cause: unknown) {
        pageFailures.push(label(target) + ' · 历史目录暂不可用（' + options.reason(cause) + '）')
      }
      function failedHistory(cause: unknown) {
        reportHistory(cause)
        // Only a transient failure can reuse passive history from this authorized
        // epoch and query. New pages win, and the next read starts at page one.
        const transient = classify(cause) === 'transient'
        if (
          transient &&
          lastProjection &&
          (!page || (scopeKey(page) === scopeKey(lastProjection) && completedDepth(lastProjection) > depth))
        ) {
          page = page ? { ...mergeActiveCatalog(lastProjection, page), nextCursor: null } : lastProjection
          depth = completedDepth(lastProjection)
          retainedHistory = true
        }
      }
      // The loaded projection is independent of the native historical catalog.
      // Empty/search/archive views retain the authoritative native pagination.
      if (!requested.archived && !requested.search) {
        try {
          activePage = await source.readActiveCatalog(target, signal)
          if (!currentRefresh() || !scopeValid(activePage)) return
          if (!indexScope || indexScope.epoch !== activePage.epoch) {
            indexScope = { target, epoch: activePage.epoch }
            indexRead = readIndex(indexScope, signal)
          }
          const activity = await indexRead
          if (!currentRefresh() || !scopeValid(activePage)) return
          if (activity && !currentIndexRead(activity, !activity.index)) {
            schedule()
            return
          }
          if (isDeniedOrExpired(activity?.error)) throw activity?.error
          if (activity?.index && (activePage.rows.length || currentRowScope(activePage))) {
            // Recovery can finish after logout or a target epoch change. A
            // rejected check must stop the history request as well as the paint.
            if (
              !(await props.revalidateRecovery(props.identity, refreshSignal)) ||
              !currentRefresh() ||
              !scopeValid(activePage)
            )
              return
            publishIndex(activity)
            const prior = current.value
            if (
              prior?.loaded &&
              scopeKey(prior) === scopeKey(activePage) &&
              loadedState(activePage, prior.threadId) === false
            )
              options.unloaded(prior)
            // Retain only prior passive history for this still-authorized epoch
            // until the new bounded native page arrives; do not keep stale live state.
            const old = catalog.value.find((item) => item.kind === 'ready' && resultTarget(item) === target)
            const liveIds = new Set(activePage.loadedIds)
            const oldLive = old?.kind === 'ready' ? new Set(old.page.loadedIds) : null
            const passive =
              old?.kind === 'ready' && old.page.epoch === activePage.epoch
                ? old.page.rows.filter(
                    (row) => row.status === 'notLoaded' && !oldLive?.has(row.id) && !liveIds.has(row.id),
                  )
                : []
            lastProjection = { ...activePage, rows: [...activePage.rows, ...passive] }
            replaceCatalog(target, { kind: 'ready', page: lastProjection })
            loading.value = false
            earlySelection = await options.onActive(activePage, signal)
            if (!currentRefresh() || !scopeValid(activePage)) return
          }
        } catch (error) {
          if (!currentRefresh()) return
          if (classify(error) === 'expired') throw error
          if (classify(error) === 'denied') {
            denyTarget(target)
            targetCtl.abort()
            return
          }
          activePage = null
        }
      }
      try {
        page = await source.readTargetCatalog(target, requested, signal)
        if (!currentRefresh()) return
        if (!scopeValid(page)) {
          schedule()
          return
        }
        if (!indexScope || indexScope.epoch !== page.epoch) {
          indexScope = { target, epoch: page.epoch }
          indexRead = readIndex(indexScope, signal)
        }
        const count = requestedDepth(page)
        try {
          await continueCatalog(
            page,
            count,
            (scope, cursor) => source.readCatalogPage(scope, requested, cursor, signal),
            (next) => {
              page = next
              depth++
            },
            () => currentRefresh() && !!page && scopeValid(page),
          )
        } catch (error) {
          if (isDeniedOrExpired(error)) throw error
          failedHistory(error)
        }
      } catch (error) {
        if (refreshSignal.aborted || !currentRefresh()) return
        if (classify(error) === 'expired') throw error
        if (classify(error) === 'denied') {
          denyTarget(target)
          targetCtl.abort()
          return
        }
        if (activePage) failedHistory(error)
        page ??= activePage
      }
      if (activePage && page && activePage !== page && activePage.epoch === page.epoch)
        page = mergeActiveCatalog(activePage, page)
      const result = indexRead ? await indexRead : null
      if (!currentRefresh()) return
      // A history timeout can expire the shared deadline after the index was
      // verified. Keep the existing index and still check its authorization.
      if (result && !currentIndexRead(result, !result.index || retainedHistory)) {
        schedule()
        return
      }
      if (classify(result?.error) === 'expired') throw result?.error
      if (classify(result?.error) === 'denied') deniedTargets.add(target)
      if (!(await props.revalidateRecovery(props.identity, refreshSignal)) || !currentRefresh()) return
      if (deniedTargets.has(target)) {
        denyTarget(target)
        return
      }
      if (page && !scopeValid(page)) {
        schedule()
        return
      }
      if (indexScope && !scopeValid(indexScope)) {
        schedule()
        return
      }
      if (result) publishIndex(result)
      else options.forgetIndex(target)
      if (!page) {
        replaceCatalog(target, { kind: 'unavailable', target })
        if (!indexScope) options.unavailable(target)
        loading.value = false
        return
      }
      replaceCatalog(target, { kind: 'ready', page })
      completedDepths.set(scopeKey(page), depth)
      loading.value = false
      await options.onReady(page, signal, earlySelection, currentRefresh, reportHistory)
    }
    await runCatalogRefresh(allowed, priority, currentRefresh, readTarget)
    if (!currentRefresh()) return
    for (const target of deniedTargets) allowed.delete(target)

    return { completedDepths, pageFailures }
  }
  return { ...pagination, readCatalog }
}
