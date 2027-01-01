import { computed, reactive, ref, type Ref } from 'vue'
import { onlineManagedTarget, type EnvironmentSummary } from '../../domain/environment'
import {
  sessionRefKey,
  type EnvironmentScope,
  type EnvironmentVersions,
  type SessionRef,
} from '../../domain/scope'
import type { RequestScopeStatus } from '../../domain/interactionWindows'
import type { PendingIndexSnapshot, PendingIndexPort } from '../../ports/interactions'
import { ApiError } from '../../shared/requestFailure'
import { workspaceReadReason } from '../../shared/readFailure'
import { usePendingDiscovery } from './discovery'
import { createSharedSnapshotReads } from './snapshotReads'

const LIVE_PENDING_REFRESH_MS = 900
type PendingRead = {
  scope: EnvironmentScope
  sequence: number
  startedAt?: number
  generation: number
  authorization: number
  signal: AbortSignal
  index: PendingIndexSnapshot | null
  error: unknown
}
export type PendingIndexOptions = PendingIndexPort & {
  pending: Ref<PendingIndexSnapshot[]>
  environments: Readonly<Ref<EnvironmentSummary[]>>
  environmentLoaded: Readonly<Ref<boolean>>
  versions: Readonly<Ref<EnvironmentVersions | null>>
  isActive: () => boolean
  identityCurrent: (signal?: AbortSignal) => boolean
  writeReady: () => boolean
  expire: () => void
  denyTarget: (target: string) => void
}

/** Merge catalog and event reads without treating an incomplete index as resolution. */
export function usePendingIndex(
  options: PendingIndexOptions,
  invalidateDetails: (target?: string, keepResponses?: boolean) => void,
) {
  const {
    pending,
    environments,
    environmentLoaded,
    versions,
    readPendingIndex,
    isActive,
    identityCurrent,
    writeReady,
    expire,
  } = options
  const pendingDeniedTargets = ref(new Set<string>())
  function interactionConnected(row: EnvironmentScope) {
    return (
      !!onlineManagedTarget(environments.value, row) &&
      (!versions.value || versions.value[row.target]?.epoch === row.epoch)
    )
  }
  function interactionStatus(scope: SessionRef): RequestScopeStatus {
    const env = environments.value.find(({ target }) => target === scope.target)
    const version = versions.value?.[scope.target]
    if (
      !isActive() ||
      (environmentLoaded.value && !env?.manageable) ||
      pendingDeniedTargets.value.has(scope.target) ||
      (version && version.epoch !== scope.epoch)
    )
      return 'gone'
    const index = pending.value.find(({ target, epoch }) => target === scope.target && epoch === scope.epoch)
    if (!interactionConnected(scope) || !writeReady() || !index?.complete) return 'waiting'
    return index.items.some(({ threadId }) => threadId === scope.threadId) ? 'ready' : 'done'
  }
  const pendingReads = new Map<string, { scope: EnvironmentScope; controller: AbortController }>()
  // A catalog refresh and a live invalidation can overlap. Never let a late
  // failure disable a newer verified snapshot, or a late success undo a hold.
  let readSequence = 0
  const retired = new Map<string, number>()
  const checks = reactive(
    new Map<string, { epoch: string; sequence: number; failures: number; notice: string }>(),
  )
  const pendingNotice = computed(() =>
    environments.value
      .flatMap(({ target, label }) => {
        const check = checks.get(target)
        return check?.notice && interactionConnected({ target, epoch: check.epoch })
          ? [label + ' · 待处理列表未更新（' + check.notice + '）']
          : []
      })
      .join(' · '),
  )
  const queuedPending = new Map<string, EnvironmentScope>()
  let pendingTimer: number | undefined
  let pendingFrame: number | undefined
  let nextPendingRead = 0
  const pendingAuthorization = new Map<string, number>()
  let pendingGeneration = 0

  const discovery = usePendingDiscovery(
    pending,
    (scope) =>
      !pendingDeniedTargets.value.has(scope.target) &&
      !!versions.value &&
      isActive() &&
      writeReady() &&
      interactionConnected(scope),
  )
  function previewRevision(scope: SessionRef) {
    const hint = discovery.preview(scope)
    return hint
      ? JSON.stringify([
          pendingGeneration,
          pendingAuthorization.get(scope.target),
          retired.get(scope.target),
          hint.pendingKeys,
        ])
      : null
  }

  function detailRevision(scope: SessionRef) {
    if (interactionStatus(scope) !== 'ready') return null
    const index = pending.value.find(({ target, epoch }) => target === scope.target && epoch === scope.epoch)
    const row = index?.items.find(({ threadId }) => threadId === scope.threadId)
    return row
      ? JSON.stringify([
          pendingGeneration,
          pendingAuthorization.get(scope.target) ?? 0,
          row.pendingKeys,
          row.pendingUncertain,
          discovery.hints.value.get(sessionRefKey(scope))?.pendingKeys,
        ])
      : null
  }
  // Mark only a previously complete snapshot put on hold locally. The
  // adapter's incomplete rows have no verified badge or submission authority.
  const retained = Symbol()
  function hold(index: PendingIndexSnapshot) {
    return index.complete ? { ...index, complete: false, [retained]: true } : index
  }
  function canShowBadges(index: PendingIndexSnapshot) {
    return index.complete || retained in index
  }
  function recordCheck(read: PendingRead, retrying = false) {
    const { scope, sequence, signal, error } = read
    if (!currentRead(read, true) || (signal.aborted && signal.reason?.name !== 'TimeoutError')) return
    const previous = checks.get(scope.target)
    if (previous && previous.sequence > sequence) return
    const prior = previous?.epoch === scope.epoch ? previous : null
    const failures = retrying || error ? (prior?.failures ?? 0) + 1 : 0
    let notice = ''
    if (failures) {
      discovery.forget(scope.target)
      // A failed read does not resolve any request. Preserve its red dot and
      // draft but close the submission gate until a complete index arrives.
      const last = pending.value.findIndex(
        (item) => item.target === scope.target && item.epoch === scope.epoch,
      )
      if (last >= 0) pending.value[last] = hold(pending.value[last])
      if (retrying) notice = prior?.notice ?? ''
      else if (failures >= 2) notice = workspaceReadReason(error)
    }
    checks.set(scope.target, { epoch: scope.epoch, sequence, failures, notice })
  }
  function newRead(scope: EnvironmentScope, signal: AbortSignal, sequence = 0): PendingRead {
    return {
      scope,
      signal,
      sequence,
      startedAt: versions.value?.[scope.target]?.revision,
      generation: pendingGeneration,
      authorization: pendingAuthorization.get(scope.target) ?? 0,
      index: null,
      error: null,
    }
  }
  // The periodic catalog refresh and the live invalidation can request the
  // same index. Share its retries, but let a new control revision read now.
  const indices = createSharedSnapshotReads<EnvironmentScope, PendingRead>(
    ({ target, epoch }) =>
      JSON.stringify([target, epoch, versions.value?.[target]?.revision, retired.get(target)]),
    (scope) =>
      interactionConnected(scope)
        ? JSON.stringify([pendingGeneration, pendingAuthorization.get(scope.target)])
        : null,
    fetchIndex,
    6000,
  )
  async function readIndex(scope: EnvironmentScope, signal: AbortSignal): Promise<PendingRead> {
    const context = newRead(scope, signal)
    try {
      const result = await indices.read(scope, signal, () => identityCurrent(signal))
      return { ...result, signal }
    } catch (error) {
      return { ...context, error }
    }
  }
  async function fetchIndex(scope: EnvironmentScope, signal: AbortSignal): Promise<PendingRead> {
    const read = newRead(scope, signal, ++readSequence)
    try {
      read.index = await readPendingIndex(scope, signal, () => recordCheck(read, true))
    } catch (error) {
      read.error = error
    }
    recordCheck(read)
    return read
  }
  function currentRead(read: PendingRead, allowExpired = false) {
    const { scope, error } = read
    return (
      read.sequence > 0 &&
      (read.sequence > (retired.get(scope.target) ?? 0) ||
        (error instanceof ApiError && [401, 403, 404].includes(error.status))) &&
      read.generation === pendingGeneration &&
      read.authorization === (pendingAuthorization.get(scope.target) ?? 0) &&
      identityCurrent(allowExpired ? undefined : read.signal) &&
      interactionConnected(scope)
    )
  }
  // Refresh the first invalidated target promptly and share a bounded read
  // rate across all targets during a burst of native control events.
  function pumpPendingReads() {
    if (
      globalThis.document?.visibilityState === 'hidden' ||
      pendingTimer !== undefined ||
      !queuedPending.size
    )
      return
    const delay = nextPendingRead - performance.now()
    if (delay > 0) {
      pendingTimer = window.setTimeout(() => {
        pendingTimer = undefined
        pumpPendingReads()
      }, delay)
      return
    }
    if (pendingReads.size >= 3) return
    for (const [target, scope] of queuedPending) {
      if (pendingReads.has(target)) continue
      queuedPending.delete(target)
      if (!identityCurrent() || !interactionConnected(scope)) continue
      const version = versions.value?.[target]
      if (
        version &&
        pending.value.some(
          (p) =>
            p.target === target && p.epoch === scope.epoch && p.complete && p.revision >= version.revision,
        )
      )
        continue
      nextPendingRead = performance.now() + LIVE_PENDING_REFRESH_MS
      void refreshChangedPending(scope)
      pumpPendingReads()
      return
    }
  }
  function queuePendingRefresh(scope: EnvironmentScope, timing: 'now' | 'frame' = 'now') {
    queuedPending.set(scope.target, scope)
    if (timing === 'now' || typeof requestAnimationFrame !== 'function') return pumpPendingReads()
    // During navigation the old page can still receive live events before
    // pagehide. Coalesce those hints until the next paint. The pump checks
    // the latest versions and grants. Explicit responses still run now.
    pendingFrame ??= requestAnimationFrame(() => {
      pendingFrame = undefined
      pumpPendingReads()
    })
  }
  async function refreshChangedPending(scope: EnvironmentScope) {
    if (pendingReads.has(scope.target) || pendingReads.size >= 3) return
    const ctl = new AbortController()
    pendingReads.set(scope.target, { scope, controller: ctl })
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)])
    try {
      const result = await readIndex(scope, signal)
      if (!currentRead(result)) return
      const { error } = result
      if (error instanceof ApiError && error.status === 401) expire()
      else if (
        error instanceof ApiError &&
        [403, 404].includes(error.status) &&
        versions.value?.[scope.target]?.epoch === scope.epoch
      ) {
        options.denyTarget(scope.target)
      } else publishIndex(result, false)
    } finally {
      if (pendingReads.get(scope.target)?.controller === ctl) pendingReads.delete(scope.target)
      pumpPendingReads()
    }
  }
  function publishIndex(read: PendingRead | null, full = true) {
    if (!read || !currentRead(read, full && !read.index)) return
    const { target, epoch } = read.scope
    if ((checks.get(target)?.sequence ?? 0) > read.sequence) return
    const { index } = read
    const version = versions.value?.[target]
    if (
      (!full && (!version || pendingDeniedTargets.value.has(target))) ||
      (version && version.epoch !== epoch)
    )
      return
    if (index && (index.target !== target || index.epoch !== epoch)) return
    const previous = pending.value.find((item) => item.target === target && item.epoch === epoch)
    let accepted: PendingIndexSnapshot | undefined
    if (index?.complete) {
      // A late history page can reuse the complete index already published
      // with the live list. A newer event does not make that read a failure
      // or cancel a queued answer. Submission still checks the live request.
      if (version && index.revision < version.revision) {
        if (!pendingDeniedTargets.value.has(target)) {
          discovery.observe(index, read.startedAt)
          if (full) queuePendingRefresh(read.scope)
        }
        return
      }
      discovery.forget(target)
      if (full) pendingDeniedTargets.value.delete(target)
      accepted = previous && previous.revision > index.revision ? previous : index
    } else {
      discovery.forget(target)
      if (!previous?.complete || (!full && (!index || index.revision < previous.revision))) return
      accepted = hold(previous)
    }
    if (accepted === previous) return
    pending.value = [...pending.value.filter((item) => item.target !== target), accepted]
  }

  // A session refusal cannot establish target access. Do not commit or share
  // an older success, but still handle a refusal from the in-flight index.
  function retireIndexReads(target: string) {
    discovery.forget(target)
    retired.set(target, readSequence)
    queuedPending.delete(target)
  }
  function cancelPendingFrame() {
    if (pendingFrame !== undefined) cancelAnimationFrame(pendingFrame)
    pendingFrame = undefined
  }
  function cancelIndexReads(target: string) {
    discovery.forget(target)
    indices.invalidate(target)
    pendingReads.get(target)?.controller.abort()
    pendingReads.delete(target)
    queuedPending.delete(target)
    if (!queuedPending.size) cancelPendingFrame()
  }
  function invalidatePendingTarget(target: string) {
    cancelIndexReads(target)
    retired.delete(target)
    checks.delete(target)
    pendingAuthorization.set(target, (pendingAuthorization.get(target) ?? 0) + 1)
    invalidateDetails(target)
  }
  function denyPendingTarget(target: string) {
    invalidatePendingTarget(target)
    pendingDeniedTargets.value.add(target)
    pending.value = pending.value.filter((item) => item.target !== target)
  }
  function cancelPendingReads(keepResponses = false) {
    discovery.clear()
    pendingGeneration++
    indices.invalidate()
    checks.clear()
    retired.clear()
    pendingAuthorization.clear()
    for (const { controller } of pendingReads.values()) controller.abort()
    pendingReads.clear()
    queuedPending.clear()
    cancelPendingFrame()
    clearTimeout(pendingTimer)
    pendingTimer = undefined
    nextPendingRead = 0
    invalidateDetails(undefined, keepResponses)
  }
  function applyPendingVersions(next: EnvironmentVersions, previous: EnvironmentVersions | null) {
    for (const [target, version] of Object.entries(previous ?? {}))
      if (next[target]?.epoch !== version.epoch) invalidatePendingTarget(target)
    for (const [target, { scope, controller }] of pendingReads) {
      if (next[target]?.epoch !== scope.epoch) {
        indices.invalidate(target)
        controller.abort()
        pendingReads.delete(target)
      }
    }
    pending.value = pending.value.filter((index) => next[index.target]?.epoch === index.epoch)
  }
  function disconnectPending(keepResponses = false) {
    cancelPendingReads(keepResponses)
    pending.value = pending.value.map(hold)
  }

  return {
    pendingNotice,
    canShowBadges,
    interactionConnected,
    interactionStatus,
    detailRevision,
    discovery,
    previewRevision,
    refreshChangedPending,
    queuePendingRefresh,
    readIndex,
    currentIndexRead: currentRead,
    publishIndex,
    retireIndexReads,
    cancelIndexReads,
    denyPendingTarget,
    cancelPendingReads,
    applyPendingVersions,
    disconnectPending,
  }
}
