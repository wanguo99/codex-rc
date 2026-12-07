import { computed, reactive, ref, watch, type Ref } from 'vue'
import type InteractionDock from '../InteractionDock.vue'
import type { Appearance } from '../appearance'
import type { PendingIndexSnapshot, PendingSummary, WorkspaceReadPort } from '../adapters/ports'
import { ApiError } from '../api'
import type { EnvironmentSummary } from '../domain/environment'
import type { EnvironmentScope, EnvironmentVersions, SessionRef } from '../domain/scope'
import type { Answer, Pending } from '../domain/session'
import type { RequestScopeStatus, RequestSource, RequestWindowSnapshot } from '../interactionWindows'
import type { useCommands } from './commandStore'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'

export type PendingRow = PendingSummary & EnvironmentScope & { revision: number; complete: boolean }
type Options = {
  pending: Ref<PendingIndexSnapshot[]>
  visibleRows: Readonly<Ref<Row[]>>
  appearance: Readonly<Ref<Appearance>>
  archived: Readonly<Ref<boolean>>
  selected: Readonly<Ref<SessionRef | null>>
  environments: Readonly<Ref<EnvironmentSummary[]>>
  environmentLoaded: Readonly<Ref<boolean>>
  versions: Readonly<Ref<EnvironmentVersions | null>>
  environmentLabels: () => boolean
  label: (target: string) => string
  commands: Pick<ReturnType<typeof useCommands>, 'inspectInteractions' | 'respond'>
  readInteractions: WorkspaceReadPort['readInteractions']
  readPendingIndex: WorkspaceReadPort['readPendingIndex']
  isActive: () => boolean
  identityCurrent: (signal?: AbortSignal) => boolean
  writeReady: () => boolean
  expire: () => void
  forgetForbidden: (scope: SessionRef) => void
  openSession: (scope: SessionRef) => void
  schedule: () => void
}

/** Pending projection and request presentation; user confirmation remains in the existing components. */
export function useSessionInteractions(options: Options) {
  const {
    pending,
    visibleRows,
    appearance,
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
  const visiblePending = computed(() =>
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
  const pendingOutsideList = computed(() => {
    const visible = new Set(visibleRows.value.map(rowKey))
    return visiblePending.value.filter((item) => !visible.has(rowKey(item)))
  })
  const interactionDock = ref<InstanceType<typeof InteractionDock> | null>(null)
  const pendingDeniedTargets = ref(new Set<string>())
  const inlinePresented = reactive(new Set<string>())
  const inlineTarget = ref<HTMLElement | null>(null)

  const pendingIdentity = (row: PendingRow, request: string) =>
    JSON.stringify([row.target, row.epoch, row.threadId, request])
  const dockInteractions = computed(() => appearance.value.autoInteractionPopup)
  watch(dockInteractions, () => inlinePresented.clear())
  const activeInteraction = computed(() => {
    if (dockInteractions.value || archived.value || !selected.value) return undefined
    return visiblePending.value.find(
      (row) =>
        rowKey(row) === rowKey(selected.value!) &&
        row.pendingKeys.some((key) => !inlinePresented.has(pendingIdentity(row, key))),
    )
  })
  function pendingSource(row: PendingRow): RequestSource {
    return {
      scope: { target: row.target, epoch: row.epoch, threadId: row.threadId },
      title: row.title,
      environment: options.environmentLabels() ? label(row.target) : undefined,
      keys: row.pendingKeys,
      revision: row.revision,
      uncertain: row.pendingUncertain,
    }
  }
  const pendingSources = computed(() => visiblePending.value.map(pendingSource))
  function chooseInteraction(row: PendingRow, event?: MouseEvent) {
    if (dockInteractions.value)
      interactionDock.value?.open(pendingSource(row), event?.currentTarget as HTMLElement | null)
    else {
      for (const key of row.pendingKeys) inlinePresented.delete(pendingIdentity(row, key))
      void openSession(row)
    }
  }
  function closeInlineInteraction() {
    const row = activeInteraction.value
    if (row) for (const key of row.pendingKeys) inlinePresented.add(pendingIdentity(row, key))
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
  async function readInteraction(
    scope: SessionRef,
    signal: AbortSignal,
    current: () => boolean,
  ): Promise<RequestWindowSnapshot> {
    const view = await readInteractions(scope, signal)
    const unsettled = await commands.inspectInteractions(scope, view.operations, signal, current)
    return {
      ...view,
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
    const result = await commands.respond(scope, request, answer, current)
    // A small, scoped pending-index read can confirm disappearance before
    // the next full catalog/detail refresh. It still checks the local identity,
    // epoch, completeness and the native revision in refreshChangedPending.
    void refreshChangedPending(scope)
    return result
  }
  function interactionDenied(scope: SessionRef, error: ApiError) {
    if (error.status === 401) expire()
    else forgetForbidden(scope)
  }
  watch(visiblePending, (rows) => {
    const live = new Set(rows.flatMap((row) => row.pendingKeys.map((key) => pendingIdentity(row, key))))
    for (const key of inlinePresented) if (!live.has(key)) inlinePresented.delete(key)
  })
  const pendingReads = new Map<string, AbortController>()
  async function refreshChangedPending(scope: EnvironmentScope) {
    if (pendingReads.has(scope.target) || pendingReads.size >= 3) return
    const ctl = new AbortController()
    pendingReads.set(scope.target, ctl)
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)])
    try {
      const index = await readPendingIndex(scope, signal)
      if (!identityCurrent(signal)) return
      const version = versions.value?.[scope.target]
      if (!version || version.epoch !== scope.epoch || version.revision > index.revision || !index.complete)
        return
      if (pendingDeniedTargets.value.has(scope.target) || !interactionConnected(scope)) return
      const existing = pending.value.find((item) => item.target === scope.target)
      if (existing && existing.epoch === scope.epoch && existing.revision > index.revision) return
      pending.value = [...pending.value.filter((item) => item.target !== scope.target), index]
    } catch (error) {
      if (!isActive() || signal.aborted) return
      if (error instanceof ApiError && error.status === 401) expire()
      else if (
        error instanceof ApiError &&
        [403, 404].includes(error.status) &&
        versions.value?.[scope.target]?.epoch === scope.epoch
      ) {
        pendingDeniedTargets.value.add(scope.target)
        pending.value = pending.value.filter((item) => item.target !== scope.target)
      }
    } finally {
      pendingReads.delete(scope.target)
    }
  }
  function publishIndex(
    target: string,
    epoch: string | undefined,
    snapshot: PendingIndexSnapshot | null | undefined,
  ) {
    pendingDeniedTargets.value.delete(target)
    const previous = pending.value.find((item) => item.target === target && item.epoch === epoch)
    const version = versions.value?.[target]
    const index = snapshot
    const accepted =
      index?.complete &&
      previous?.complete &&
      previous.revision > index.revision &&
      (!version || previous.revision >= version.revision)
        ? previous
        : index?.complete && (!version || index.revision >= version.revision)
          ? index
          : previous
            ? { ...previous, complete: false }
            : null
    pending.value = [
      ...pending.value.filter((item) => item.target !== target),
      ...(accepted ? [accepted] : []),
    ]
  }

  function denyPendingTarget(target: string) {
    pendingDeniedTargets.value.add(target)
    pending.value = pending.value.filter((item) => item.target !== target)
  }
  function cancelPendingReads() {
    for (const ctl of pendingReads.values()) ctl.abort()
  }
  function clearInteractionPresentation() {
    interactionDock.value?.clear()
    inlinePresented.clear()
  }
  return {
    visiblePending,
    pendingOutsideList,
    interactionDock,
    inlineTarget,
    dockInteractions,
    activeInteraction,
    pendingSources,
    chooseInteraction,
    closeInlineInteraction,
    interactionConnected,
    interactionStatus,
    readInteraction,
    respondInteraction,
    interactionDenied,
    refreshChangedPending,
    publishIndex,
    denyPendingTarget,
    cancelPendingReads,
    clearInteractionPresentation,
  }
}
