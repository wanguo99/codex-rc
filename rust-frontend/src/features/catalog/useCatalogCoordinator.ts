import { reactive, type Ref } from 'vue'
import { mergeActiveCatalog, type CatalogPage } from '../../domain/environment'
import {
  scopeKey,
  type EnvironmentScope,
  type EnvironmentVersions,
  type IdentityContext,
  type SessionRef,
} from '../../domain/scope'
import { runCatalogRefresh, continueCatalog, waitForInitialPending } from './catalogRefresh'
import { loadedState, resultTarget, type useSessionCatalog, type SessionRowRef } from './sessionCatalogStore'
import { pageTimeout, useSessionPagination, type PaginationOptions } from './sessionPaginationStore'
import type { CatalogSource } from '../../ports/catalog'
import type { PendingIndexSnapshot } from '../../ports/interactions'

type Access = {
  allowed: Set<string>
  manageable: Set<string>
  scopeValid(scope: EnvironmentScope): boolean
}
type PendingRead = { index: PendingIndexSnapshot | null; error: unknown }
type Options<P extends PendingRead> = Omit<
  PaginationOptions,
  'catalog' | 'currentRowScope' | 'readCatalogPage'
> & {
  projection: ReturnType<typeof useSessionCatalog>
  source: CatalogSource
  pending: Readonly<Ref<PendingIndexSnapshot[]>>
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
  // A successful continuation replaces its page object. Retire just that
  // cursor's alert, without clearing another target's failure or login notice.
  const pageErrors = reactive(new WeakMap<CatalogPage, string>())
  const pagination = useSessionPagination({
    ...options,
    catalog,
    currentRowScope,
    report(cause, page) {
      if (classify(cause) === 'expired') options.report(cause, page)
      else pageErrors.set(page, (cause as Error).message)
    },
    readCatalogPage: (scope, query, cursor, signal) => source.readCatalogPage(scope, query, cursor, signal),
  })
  const { requestedDepth, completedDepth } = pagination
  const isDeniedOrExpired = (cause: unknown) => {
    const kind = classify(cause)
    return kind === 'denied' || kind === 'expired'
  }
  // A single refresh owns multiple independently authorized targets. Retire
  // only reads which could contain the denied row, including any locator.
  const activeReads = new Map<string, (checkAccess: boolean) => void>()
  const changedAccounts = new Set<string>()
  function cancelDirectory(scope: EnvironmentScope, resetDepth = false, checkAccess = false) {
    if (!checkAccess) changedAccounts.delete(scope.target)
    activeReads.get(scope.target)?.(checkAccess)
    pagination.cancelPage(scope, resetDepth)
  }
  function recheckAccount({ target }: EnvironmentScope) {
    if (activeReads.has(target)) changedAccounts.add(target)
    else schedule()
  }
  async function readCatalog(
    { allowed, manageable, scopeValid }: Access,
    priority: string | undefined,
    refreshSignal: AbortSignal,
    currentWorkspace: () => boolean,
  ) {
    const interrupted = new Set<string>()
    const requested = options.catalogQuery.value
    const completedDepths = new Map<string, number>()
    const failures = new Map<string, string[]>()
    // Own the cancellation scopes for this attempt. The two existing
    // recovery checks stay with readTarget's live and history publications.
    async function guardTarget(target: string) {
      // A recheck supersedes only this target's errors, even when two
      // environments share a display label.
      const pageFailures: string[] = []
      failures.set(target, pageFailures)
      const targetCtl = new AbortController()
      const selection = new AbortController()
      const currentAccess = () => currentWorkspace() && !targetCtl.signal.aborted
      const currentRefresh = () => currentAccess() && !selection.signal.aborted
      activeReads.set(target, (checkAccess) => {
        if (targetCtl.signal.aborted) return
        interrupted.add(target)
        selection.abort()
        if (!checkAccess) targetCtl.abort()
      })
      const signal = AbortSignal.any([refreshSignal, targetCtl.signal, AbortSignal.timeout(12000)])
      const selectionSignal = AbortSignal.any([signal, selection.signal])
      const known = versions.value?.[target]
      let indexScope = known ? { target, epoch: known.epoch } : null
      // A newer WSS epoch may already own the drafts and pending positions
      // when a directory denial arrives, including during identity recovery.
      function denyTarget() {
        if (indexScope && !scopeValid(indexScope)) return
        targetCtl.abort()
        allowed.delete(target)
        clearDeniedTarget(target, manageable)
        loading.value = false
      }
      function stopAfterFailure(error: unknown) {
        if (!currentAccess()) return true
        const kind = classify(error)
        if (kind === 'expired') throw error
        if (kind !== 'denied') return !currentRefresh()
        denyTarget()
        return true
      }
      // Known epochs allow pending state and first page to be fetched in
      // parallel. Both endpoints independently authorize the current owner.
      let indexRead = indexScope ? readIndex(indexScope, signal) : null
      let page: CatalogPage | null = null
      let activePage: CatalogPage | null = null
      let lastProjection: CatalogPage | null = null
      let retainedHistory = false
      let earlySelection: string | null = null
      let depth = 1
      let continuationError: string | undefined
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
      await readTarget()
      // A row may be refused while the target's independently authorized
      // GETs are still in flight. Keep their failures, never their old rows.
      if (selection.signal.aborted && currentAccess() && indexRead) {
        const read = await indexRead
        if (currentIndexRead(read, true) && indexScope && scopeValid(indexScope)) stopAfterFailure(read.error)
      }
      async function readTarget() {
        let history: Promise<CatalogPage> | undefined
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
            // Only on first load. An index item can prompt one further
            // authorized read, never supply a row or grant access itself.
            let early = selectionSignal
            if (activity?.index && !activePage.rows.length && !currentRowScope(activePage)) {
              if (!activity.index.items.length) {
                history = source.readTargetCatalog(target, requested, signal)
                early = await waitForInitialPending(activePage, options.pending, history, selectionSignal)
              }
              if (
                !early.aborted &&
                currentRefresh() &&
                scopeValid(activePage) &&
                currentIndexRead(activity, false)
              ) {
                const read = source.readActiveCatalog(target, early)
                const next = await (history ? Promise.race([read, history.then(() => null)]) : read)
                if (!currentRefresh() || !scopeValid(activePage)) return
                if (next && !early.aborted) {
                  if (next.epoch !== activePage.epoch || !currentIndexRead(activity, false)) {
                    schedule()
                    return
                  }
                  activePage = next
                }
              }
            }
            if (activity?.index && (activePage.rows.length || currentRowScope(activePage))) {
              // Recovery can finish after logout or a target epoch change. A
              // rejected check must stop the history request as well as the paint.
              if (
                !(await props.revalidateRecovery(props.identity, refreshSignal)) ||
                !currentRefresh() ||
                !scopeValid(activePage)
              )
                return
              if (!early.aborted) {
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
                const old = catalog.value.find(
                  (item) => item.kind === 'ready' && resultTarget(item) === target,
                )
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
                earlySelection = await options.onActive(activePage, selectionSignal)
                if (!currentRefresh() || !scopeValid(activePage)) return
              }
            }
          } catch (error) {
            if (stopAfterFailure(error)) return
            activePage = null
          }
        }
        try {
          page = await (history ?? source.readTargetCatalog(target, requested, signal))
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
              async (scope, cursor) => {
                const deadline = pagination.continuationDeadline(scope, depth + 1)
                const active = deadline ? AbortSignal.any([signal, deadline]) : signal
                try {
                  active.throwIfAborted()
                  const result = await source.readCatalogPage(scope, requested, cursor, active)
                  active.throwIfAborted()
                  return result
                } catch (error) {
                  if (deadline && currentRefresh() && !isDeniedOrExpired(error)) {
                    continuationError = deadline.aborted ? pageTimeout : options.reason(error)
                  }
                  throw error
                }
              },
              (next) => {
                page = next
                depth++
              },
              () => currentRefresh() && !!page && scopeValid(page),
            )
          } catch (error) {
            if (isDeniedOrExpired(error)) throw error
            if (!continuationError) failedHistory(error)
          }
        } catch (error) {
          if (refreshSignal.aborted || stopAfterFailure(error)) return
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
        if (!(await props.revalidateRecovery(props.identity, refreshSignal)) || !currentRefresh()) return
        if (classify(result?.error) === 'denied') return denyTarget()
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
        // A background refresh of the same cursor is not a successful retry.
        const previous = pagination.previousPage(page)
        const warning = continuationError ?? (previous && pageErrors.get(previous))
        if (warning && page.nextCursor) pageErrors.set(page, warning)
        replaceCatalog(target, { kind: 'ready', page })
        completedDepths.set(scopeKey(page), depth)
        loading.value = false
        await options.onReady(page, selectionSignal, earlySelection, currentRefresh, reportHistory)
      }
    }
    try {
      await runCatalogRefresh(allowed, priority, currentWorkspace, guardTarget)
      // Preferences and history may complete in either order. Read the
      // affected targets once under the new binding, within this refresh.
      if (changedAccounts.size && currentWorkspace()) {
        const targets = new Set(changedAccounts)
        changedAccounts.clear()
        for (const target of targets) interrupted.delete(target)
        await runCatalogRefresh(targets, priority, currentWorkspace, guardTarget)
        if (changedAccounts.size) schedule()
      }
    } finally {
      changedAccounts.clear()
      activeReads.clear()
    }
    // Keep the denial notice until the scheduled, fresh read confirms access.
    if (!currentWorkspace() || interrupted.size) return

    return { completedDepths, pageFailures: [...failures.values()].flat() }
  }
  return { ...pagination, pageErrors, readCatalog, cancelDirectory, recheckAccount }
}
