import { computed, reactive, ref, shallowRef, watch, type Ref } from 'vue'
import {
  usePendingIndex,
  useInteractionDetails,
  type PendingIndexOptions,
  type InteractionDetailOptions,
} from '../../application/interactions'
import {
  interactionKey,
  scopeKey,
  sessionRefKey as rowKey,
  type EnvironmentScope,
  type SessionRef,
} from '../../domain/scope'
import type { ThreadSummary } from '../../domain/session'
import type { RequestSource } from '../../domain/interactionWindows'
import type { PendingSummary } from '../../ports/interactions'
import type { ApiError } from '../../shared/requestFailure'

type Row = SessionRef & {
  muted?: boolean
  thread: Pick<ThreadSummary, 'needsAttention' | 'pendingKeys' | 'pendingUncertain'>
}
type Dock = {
  open(source: RequestSource, trigger?: HTMLElement | null): void
  isDelivering(id: string): boolean
  clear(): void
  dismissFront(): boolean
}
export type PendingRow = PendingSummary & EnvironmentScope & { revision: number; complete: boolean }
type Options = PendingIndexOptions &
  InteractionDetailOptions & {
    visibleRows: Readonly<Ref<readonly SessionRef[]>>
    appearance: Readonly<Ref<{ autoInteractionPopup: boolean }>>
    canNotify: (scope: SessionRef) => boolean
    archived: Readonly<Ref<boolean>>
    selected: Readonly<Ref<SessionRef | null>>
    label: (target: string) => string
    forgetForbidden: (scope: SessionRef) => void
    openSession: (scope: SessionRef) => void
    schedule: () => void
  }

/** A muted or hidden surface never owns the native request or its response lock. */
export function useSessionInteractions(options: Options) {
  const {
    pending,
    visibleRows,
    appearance,
    canNotify,
    archived,
    selected,
    versions,
    label,
    expire,
    forgetForbidden,
    openSession,
    schedule,
  } = options
  // Index invalidation also releases detail consumers scoped to the retired authorization.
  const index = usePendingIndex(options, (target, keep): void => invalidate(target, keep))
  const { invalidate, reopen, clearDrafts, ...requests } = useInteractionDetails(options, index)
  const { detailRevision, previewRevision, discovery, canShowBadges, ...indices } = index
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
  const interactionDock = shallowRef<Dock | null>(null)
  // A verified pending index can arrive before the next catalogue page.
  // Only project badges here. Keep command eligibility on the native snapshot.
  const badgeIndex = computed(() => {
    const index = new Map<string, { complete: boolean; ids: Set<string> }>()
    if (!archived.value)
      for (const item of pending.value) {
        const version = versions.value?.[item.target]
        if (version?.epoch === item.epoch && item.revision >= version.revision && canShowBadges(item))
          index.set(scopeKey(item), {
            complete: item.complete,
            ids: new Set(item.items.map((row) => row.threadId)),
          })
      }
    return index
  })
  function rowAttention(row: Row) {
    if (row.muted) return false
    // An unkeyed warning cannot be matched to a resolved request.
    const { needsAttention, pendingKeys, pendingUncertain } = row.thread
    if (needsAttention && (pendingUncertain || !pendingKeys?.length)) return true
    // Failed refreshes retain the last verified items. Only a complete
    // snapshot can clear a keyed warning from the catalog.
    const badge = badgeIndex.value.get(scopeKey(row))
    return badge?.ids.has(row.threadId) || (!badge?.complete && needsAttention)
  }
  function openRowInteraction(row: Row, event: MouseEvent) {
    const item = visiblePending.value.find((item) => rowKey(item) === rowKey(row))
    if (item) chooseInteraction(item, event)
  }
  const selectedPending = computed(() =>
    visiblePending.value.find((row) => selected.value && rowKey(row) === rowKey(selected.value)),
  )
  const inlinePresented = reactive(new Set<string>())
  const inlineTarget = ref<HTMLElement | null>(null)

  const globalPopup = (scope: SessionRef) => canNotify(scope) && appearance.value.autoInteractionPopup
  const dockInteractions = computed(() => !!selected.value && globalPopup(selected.value))
  watch(
    () => appearance.value.autoInteractionPopup,
    () => inlinePresented.clear(),
  )
  function presentationStatus(scope: SessionRef) {
    return discovery.preview(scope) ? 'preview' : index.interactionStatus(scope)
  }
  const activeInteraction = computed(() => {
    if (dockInteractions.value || archived.value || !selected.value) return undefined
    const scope = selected.value
    const hint = discovery.preview(scope)
    const row = hint && canNotify(scope) ? { ...hint, complete: false } : selectedPending.value
    if (!row) return undefined
    const hints = hint ? undefined : discovery.hints.value.get(rowKey(row))?.pendingKeys
    const keys = hints ? row.pendingKeys.concat(hints) : row.pendingKeys
    const hiddenKeys = keys.filter((key) => {
      const id = interactionKey(row, key)
      return inlinePresented.has(id) || interactionDock.value?.isDelivering(id)
    })
    if (hiddenKeys.length < keys.length) return { ...row, hiddenKeys, preview: !!hint, hints }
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
  // Keep the actual pending list, badge counters and submission keys unchanged.
  // On an existing card a hint can only request a new detail read.
  const presentationSources = computed(() => {
    if (!discovery.hints.value.size) return pendingSources.value
    const views = new Map(pendingSources.value.map((source) => [rowKey(source.scope), source]))
    for (const [key, hint] of discovery.hints.value) {
      const known = views.get(key)
      if (known?.keys.length) views.set(key, { ...known, hints: hint.pendingKeys })
      else views.set(key, pendingSource({ ...hint, complete: false }))
    }
    return [...views.values()]
  })
  function chooseInteraction(row: PendingRow, event?: MouseEvent) {
    if (!canNotify(row)) return
    reopen(row, row.pendingKeys)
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
    for (const id of row.pendingKeys.concat(row.hints ?? [])) inlinePresented.add(interactionKey(row, id))
    schedule()
  }
  function interactionDenied(scope: SessionRef, error: ApiError) {
    if (error.status === 401) expire()
    else forgetForbidden(scope)
  }
  watch(presentationSources, (sources) => {
    const live = new Set(
      sources.flatMap((source) =>
        [...source.keys, ...(source.hints ?? [])].map((key) => interactionKey(source.scope, key)),
      ),
    )
    for (const key of inlinePresented) if (!live.has(key)) inlinePresented.delete(key)
  })
  function clearInteractionPresentation() {
    clearDrafts()
    interactionDock.value?.clear()
    inlinePresented.clear()
  }
  return {
    rowAttention,
    openRowInteraction,
    selectedPending,
    visiblePending,
    pendingOutsideList,
    interactionDock,
    inlineTarget,
    globalPopup,
    dockInteractions,
    activeInteraction,
    pendingSources,
    presentationSources,
    presentationStatus,
    chooseInteraction,
    closeInlineInteraction,
    interactionDenied,
    clearInteractionPresentation,
    ...indices,
    ...requests,
  }
}
