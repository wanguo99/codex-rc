import { computed, reactive, ref, watch, type Ref } from 'vue'
import type InteractionDock from '../InteractionDock.vue'
import { type Appearance } from '../appearance'
import type { PendingIndexSnapshot, PendingSummary, WorkspaceReadPort } from '../adapters/ports'
import { ApiError, InteractionDenied } from '../api'
import { workspaceReadReason } from './readFailure'
import type { EnvironmentSummary } from '../domain/environment'
import type { EnvironmentScope, EnvironmentVersions, SessionRef } from '../domain/scope'
import { interactionKey } from '../domain/scope'
import type { Answer, Pending } from '../domain/session'
import type { CommandRecord } from '../domain/operation'
import { interactionIssue } from '../interactionWindows'
import type {
  PendingDraft,
  RequestScopeStatus,
  RequestSource,
  RequestWindowSnapshot,
} from '../interactionWindows'
import type { useCommands } from './commandStore'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'
import { createInteractionSnapshotReads, createSharedSnapshotReads } from './interactionSnapshotReads'

export type PendingRow = PendingSummary & EnvironmentScope & { revision: number; complete: boolean }
const LIVE_PENDING_REFRESH_MS = 900
type PendingRead = {
  scope: EnvironmentScope
  sequence: number
  generation: number
  authorization: number
  signal: AbortSignal
  index: PendingIndexSnapshot | null
  error: unknown
}
type Options = {
  pending: Ref<PendingIndexSnapshot[]>
  visibleRows: Readonly<Ref<Row[]>>
  appearance: Readonly<Ref<Appearance>>
  canNotify: (scope: SessionRef) => boolean
  archived: Readonly<Ref<boolean>>
  selected: Readonly<Ref<SessionRef | null>>
  environments: Readonly<Ref<EnvironmentSummary[]>>
  environmentLoaded: Readonly<Ref<boolean>>
  versions: Readonly<Ref<EnvironmentVersions | null>>
  label: (target: string) => string
  commands: Pick<ReturnType<typeof useCommands>, 'inspectInteractions' | 'respond'>
  readInteractions: WorkspaceReadPort['readInteractions']
  readPendingIndex: WorkspaceReadPort['readPendingIndex']
  isActive: () => boolean
  identityCurrent: (signal?: AbortSignal) => boolean
  writeReady: () => boolean
  expire: () => void
  forgetForbidden: (scope: SessionRef) => void
  denyTarget: (target: string) => void
  openSession: (scope: SessionRef) => void
  schedule: () => void
}

/** Pending projection and request presentation; user confirmation remains in the existing components. */
export function useSessionInteractions(options: Options) {
  const {
    pending,
    visibleRows,
    appearance,
    canNotify,
    archived,
    selected,
    environments,
    environmentLoaded,
    versions,
    label,
    commands,
    readInteractions,
    readPendingIndex,
    isActive,
    identityCurrent,
    writeReady,
    expire,
    forgetForbidden,
    openSession,
    schedule,
  } = options
  const allPending = computed(() =>
    pending.value.flatMap((index) =>
      index.items.map((item) => ({
        ...item,
        target: index.target,
        epoch: index.epoch,
        revision: index.revision,
        complete: index.complete,
      })),
    ),
  )
  // Keep native requests, response locks and answer drafts alive while silencing their presentation.
  const visiblePending = computed(() => allPending.value.filter(canNotify))
  const pendingOutsideList = computed(() => {
    const visible = new Set(visibleRows.value.map(rowKey))
    return visiblePending.value.filter((item) => !visible.has(rowKey(item)))
  })
  const interactionDock = ref<InstanceType<typeof InteractionDock> | null>(null)
  const pendingDeniedTargets = ref(new Set<string>())
  const inlinePresented = reactive(new Set<string>())
  const inlineTarget = ref<HTMLElement | null>(null)

  const globalPopup = (scope: SessionRef) => canNotify(scope) && appearance.value.autoInteractionPopup
  const dockInteractions = computed(() => !!selected.value && globalPopup(selected.value))
  watch(
    () => appearance.value.autoInteractionPopup,
    () => inlinePresented.clear(),
  )
  const activeInteraction = computed(() => {
    if (dockInteractions.value || archived.value || !selected.value) return undefined
    const row = visiblePending.value.find((row) => rowKey(row) === rowKey(selected.value!))
    if (!row) return undefined
    const hiddenKeys = row.pendingKeys.filter((key) => {
      const id = interactionKey(row, key)
      return inlinePresented.has(id) || interactionDock.value?.isDelivering(id)
    })
    if (hiddenKeys.length < row.pendingKeys.length) return { ...row, hiddenKeys }
  })
  function pendingSource(row: PendingRow): RequestSource {
    return {
      scope: { target: row.target, epoch: row.epoch, threadId: row.threadId },
      title: row.title,
      environment: label(row.target),
      keys: row.pendingKeys,
      revision: row.revision,
      uncertain: row.pendingUncertain,
    }
  }
  // The dock also tracks revisions for answers queued before a session was muted.
  const pendingSources = computed(() => allPending.value.map(pendingSource))
  function chooseInteraction(row: PendingRow, event?: MouseEvent) {
    if (!canNotify(row)) return
    for (const key of row.pendingKeys) drafts.get(interactionKey(row, key))?.draft.dismissed?.clear()
    if (globalPopup(row))
      interactionDock.value?.open(pendingSource(row), event?.currentTarget as HTMLElement | null)
    else {
      for (const key of row.pendingKeys) inlinePresented.delete(interactionKey(row, key))
      void openSession(row)
    }
  }
  function closeInlineInteraction(key?: string) {
    const row = activeInteraction.value
    if (!row) return
    if (key) {
      inlinePresented.add(interactionKey(row, key))
      return
    }
    for (const id of row.pendingKeys) inlinePresented.add(interactionKey(row, id))
    schedule()
  }
  function interactionConnected(row: EnvironmentScope) {
    return (
      environments.value.some(
        (env) => env.target === row.target && env.manageable && env.connection === 'online',
      ) &&
      (!versions.value || versions.value[row.target]?.epoch === row.epoch)
    )
  }
  const indexFor = ({ target, epoch }: EnvironmentScope) =>
    pending.value.find((item) => item.target === target && item.epoch === epoch)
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
    const index = indexFor(scope)
    if (!interactionConnected(scope) || !writeReady() || !index?.complete) return 'waiting'
    return index.items.some(({ threadId }) => threadId === scope.threadId) ? 'ready' : 'done'
  }
  // Keep one in-memory answer per authorized request across the dock and the
  // inline panel. A new version can only offer non-secret free text for explicit
  // reuse when the question itself is unchanged. Never carry over a selection.
  const drafts = new Map<string, { scope: SessionRef; request: Pending; draft: PendingDraft }>()
  function requestDraft(scope: SessionRef, request: Pending) {
    const key = interactionKey(scope, request.key)
    const previous = drafts.get(key)
    const response = responses.get(key)
    // The pending index can coalesce a dismissal and an edit to the same native
    // question ID. The old receipt covers only the version the user saw.
    if (
      response?.state === 'confirmed' &&
      response.dismissVersion &&
      request.dismissVersion &&
      response.dismissVersion !== request.dismissVersion
    )
      responses.delete(key)
    if (
      previous &&
      previous.request.contextVersion === request.contextVersion &&
      (request.contextVersion || previous.request.dismissVersion === request.dismissVersion)
    ) {
      previous.request = request
      return previous.draft
    }
    const draft = reactive<PendingDraft>({
      values: Object.create(null),
      candidates: Object.create(null),
      changed: !!previous,
    })
    if (previous) {
      const allowReuse =
        previous.request.method === request.method &&
        !interactionIssue(previous.request) &&
        !interactionIssue(request)
      for (const q of allowReuse ? (request.questions ?? []) : []) {
        const old = previous.request.questions?.find((item) => item.id === q.id)
        const value = previous.draft.values[q.id]
        if (
          value &&
          !q.isSecret &&
          (q.isOther || !q.options?.length) &&
          !q.options?.some((option) => option.label === value) &&
          JSON.stringify(old) === JSON.stringify(q)
        ) {
          const reusable = (draft.reusable ??= Object.create(null))
          reusable[q.id] = value
        }
      }
      if (!response?.dismissVersion && response?.state !== 'submitting') responses.delete(key)
    }
    drafts.set(key, { scope, request, draft })
    return draft
  }
  async function verifyInteraction(
    scope: SessionRef,
    signal: AbortSignal,
    current: () => boolean,
  ): Promise<RequestWindowSnapshot> {
    const view = await readInteractions(scope, signal)
    if (!current()) throw new Error('待处理请求已变化，请重新核对。')
    const unsettled = await commands.inspectInteractions(scope, view.operations, signal, current)
    if (!current()) throw new Error('待处理请求已变化，请重新核对。')
    return {
      ...view,
      drafts: view.pendingUncertain
        ? undefined
        : new Map(view.pending.map((item) => [item.key, requestDraft(scope, item)])),
      permitted: view.attached && view.permitted,
      complete: !view.pendingUncertain,
      blocked: unsettled || view.pendingUncertain,
    }
  }
  async function respondInteraction(
    scope: SessionRef,
    request: Pending,
    answer: Answer,
    current: () => boolean,
  ) {
    const key = interactionKey(scope, request.key)
    if (interactionStatus(scope) !== 'ready' || responses.has(key)) throw new Error('请先核对当前操作。')
    const state = reactive<ResponseState>({
      scope,
      request: request.key,
      state: 'submitting',
      dismissVersion: answer.dismiss ? request.dismissVersion : undefined,
    })
    responses.set(key, state)
    try {
      const version = answer.dismiss ? 'dismissVersion' : 'contextVersion'
      const stillCurrent = () =>
        current() &&
        interactionStatus(scope) === 'ready' &&
        drafts.get(key)?.request[version] === request[version]
      const draft = drafts.get(key)?.draft
      if (draft) delete draft.receiptNotice
      const result = await commands.respond(scope, request, answer, stillCurrent, (id) => {
        if (responses.get(key) === state) {
          state.operationId = id
          state.state = 'unknown'
        }
      })
      if (responses.get(key) === state) {
        state.operationId = result.id
        state.state = result.state
      }
      void refreshChangedPending(scope)
      return result
    } catch (error) {
      if (responses.get(key) === state && state.state === 'submitting') {
        responses.delete(key)
        if (error instanceof InteractionDenied && current()) interactionDenied(scope, error)
      }
      throw error
    }
  }
  function interactionDenied(scope: SessionRef, error: ApiError) {
    if (error.status === 401) expire()
    else forgetForbidden(scope)
  }
  watch(allPending, (rows) => {
    const live = new Set(rows.flatMap((row) => row.pendingKeys.map((key) => interactionKey(row, key))))
    for (const key of inlinePresented) if (!live.has(key)) inlinePresented.delete(key)
  })
  const pendingReads = new Map<string, { scope: EnvironmentScope; controller: AbortController }>()
  // A catalog refresh and a live invalidation can overlap. Never let a late
  // failure disable a newer verified snapshot, or a late success undo a hold.
  let readSequence = 0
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
  let nextPendingRead = 0
  const pendingAuthorization = new Map<string, number>()
  let pendingGeneration = 0
  type ResponseState = {
    scope: SessionRef
    request: string
    operationId?: string
    dismissVersion?: Pending['dismissVersion']
    state: Awaited<ReturnType<typeof commands.respond>>['state']
  }
  const responses = reactive(new Map<string, ResponseState>())
  // Only a terminal receipt for this exact submission can release its lock.
  function resolveInteraction(result: CommandRecord, subject: SessionRef) {
    for (const [key, state] of responses) {
      if (state.operationId !== result.id || rowKey(state.scope) !== rowKey(subject)) continue
      if (result.state === 'confirmed') state.state = 'confirmed'
      else if (result.state === 'rejected' || (result.state === 'unknown' && result.reviewed)) {
        responses.delete(key)
        const draft = drafts.get(key)?.draft
        if (draft)
          draft.receiptNotice =
            result.state === 'rejected' ? '交互请求未执行，请重新核对。' : '已人工核对，原操作结果仍未知。'
      }
      queuePendingRefresh(state.scope)
    }
  }
  const responseState = (scope: SessionRef, key: string) => responses.get(interactionKey(scope, key))?.state
  const snapshots = createInteractionSnapshotReads((scope) => {
    if (interactionStatus(scope) !== 'ready') return null
    const index = indexFor(scope)
    const row = index?.items.find(({ threadId }) => threadId === scope.threadId)
    return row
      ? JSON.stringify([
          pendingGeneration,
          pendingAuthorization.get(scope.target) ?? 0,
          row.pendingKeys,
          row.pendingUncertain,
        ])
      : null
  }, verifyInteraction)
  watch(pending, () => {
    function retained(scope: SessionRef, key: string, keepMissing: boolean) {
      const index = indexFor(scope)
      if (!index) return keepMissing
      return (
        !index.complete ||
        index.items.some((item) => item.threadId === scope.threadId && item.pendingKeys.includes(key))
      )
    }
    // Only a complete index can settle a response lock. Drafts can also
    // be discarded when their target disappears.
    for (const [key, { scope, request }] of drafts)
      if (!retained(scope, request.key, false)) drafts.delete(key)
    for (const [key, { scope, request }] of responses)
      if (!retained(scope, request, true)) responses.delete(key)
  })

  function recordCheck(read: PendingRead, retrying = false) {
    const { scope, sequence, signal, error } = read
    if (!currentRead(read, true) || (signal.aborted && signal.reason?.name !== 'TimeoutError')) return
    const previous = checks.get(scope.target)
    if (previous && previous.sequence > sequence) return
    const prior = previous?.epoch === scope.epoch ? previous : null
    const failures = retrying || error ? (prior?.failures ?? 0) + 1 : 0
    let notice = ''
    if (failures) {
      // A failed read does not resolve any request. Preserve its red dot and
      // draft but close the submission gate until a complete index arrives.
      const last = indexFor(scope)
      if (last) last.complete = false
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
      generation: pendingGeneration,
      authorization: pendingAuthorization.get(scope.target) ?? 0,
      index: null,
      error: null,
    }
  }
  // The periodic catalog refresh and the live invalidation can request the
  // same index. Share its retries, but let a new control revision read now.
  const indices = createSharedSnapshotReads<EnvironmentScope, PendingRead>(
    ({ target, epoch }) => JSON.stringify([target, epoch, versions.value?.[target]?.revision]),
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
    const { scope } = read
    return (
      read.sequence > 0 &&
      read.generation === pendingGeneration &&
      read.authorization === (pendingAuthorization.get(scope.target) ?? 0) &&
      identityCurrent(allowExpired ? undefined : read.signal) &&
      interactionConnected(scope)
    )
  }
  // A navigation can interrupt foreground reads before pagehide. Leave WSS
  // invalidations queued until this document has verified its connection.
  watch(writeReady, pumpPendingReads)
  // Refresh the first invalidated target promptly and share a bounded read
  // rate across all targets during a burst of native control events.
  function pumpPendingReads() {
    if (
      !writeReady() ||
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
      const current = indexFor(scope)
      if (version && current?.complete && current.revision >= version.revision) continue
      nextPendingRead = performance.now() + LIVE_PENDING_REFRESH_MS
      void refreshChangedPending(scope)
      pumpPendingReads()
      return
    }
  }
  function queuePendingRefresh(scope: EnvironmentScope) {
    queuedPending.set(scope.target, scope)
    pumpPendingReads()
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
    const previous = indexFor(read.scope)
    let accepted: PendingIndexSnapshot | undefined
    if (index?.complete) {
      // A late history page can reuse the complete index already published
      // with the live list. A newer event does not make that read a failure
      // or cancel a queued answer. Submission still checks the live request.
      if (version && index.revision < version.revision) {
        if (full && !pendingDeniedTargets.value.has(target)) queuePendingRefresh(read.scope)
        return
      }
      if (full) pendingDeniedTargets.value.delete(target)
      accepted = previous && previous.revision > index.revision ? previous : index
    } else if (previous?.complete && (full || (index && index.revision >= previous.revision))) {
      accepted = { ...previous, complete: false }
    } else {
      return
    }
    if (accepted === previous) return
    pending.value = [...pending.value.filter((item) => item.target !== target), accepted]
  }

  function invalidatePendingTarget(target: string) {
    indices.invalidate(target)
    checks.delete(target)
    pendingAuthorization.set(target, (pendingAuthorization.get(target) ?? 0) + 1)
    pendingReads.get(target)?.controller.abort()
    pendingReads.delete(target)
    queuedPending.delete(target)
    snapshots.invalidate(target)
    for (const [key, { scope }] of drafts) if (scope.target === target) drafts.delete(key)
    for (const [key, { scope }] of responses) if (scope.target === target) responses.delete(key)
  }
  function denyPendingTarget(target: string) {
    invalidatePendingTarget(target)
    pendingDeniedTargets.value.add(target)
    pending.value = pending.value.filter((item) => item.target !== target)
  }
  function cancelPendingReads(keepResponses = false) {
    pendingGeneration++
    indices.invalidate()
    checks.clear()
    pendingAuthorization.clear()
    for (const { controller } of pendingReads.values()) controller.abort()
    pendingReads.clear()
    queuedPending.clear()
    clearTimeout(pendingTimer)
    pendingTimer = undefined
    nextPendingRead = 0
    snapshots.invalidate()
    if (!keepResponses) responses.clear()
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
    pending.value = pending.value.map((index) => ({ ...index, complete: false }))
  }
  function clearInteractionPresentation() {
    drafts.clear()
    interactionDock.value?.clear()
    inlinePresented.clear()
  }
  return {
    hasAnswerDraft: () =>
      [...drafts.values()].some(({ draft }) => Object.keys(draft.values).length || draft.reusable),
    visiblePending,
    pendingNotice,
    pendingOutsideList,
    interactionDock,
    inlineTarget,
    globalPopup,
    dockInteractions,
    activeInteraction,
    pendingSources,
    chooseInteraction,
    closeInlineInteraction,
    interactionConnected,
    interactionStatus,
    readInteraction: snapshots.read,
    respondInteraction,
    resolveInteraction,
    responseState,
    interactionDenied,
    refreshChangedPending,
    queuePendingRefresh,
    readIndex,
    currentIndexRead: currentRead,
    publishIndex,
    denyPendingTarget,
    cancelPendingReads,
    applyPendingVersions,
    disconnectPending,
    clearInteractionPresentation,
  }
}
