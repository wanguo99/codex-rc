import { computed, ref, watch, type Ref, type WatchSource } from 'vue'
import type { Section, ViewMode } from '../domain/catalog'
import {
  batchItemSettled,
  lifecycleEligible,
  type LifecycleAction,
  type LifecycleBatchResult,
} from '../domain/lifecycle'
import type { Organization } from '../domain/preferences'
import { scopeKey, type EnvironmentScope, type SessionRef } from '../domain/scope'
import type { SessionFilterSelection } from '../sessionFilters'
import { applyBatch, isLifecycleBatch, type BatchAction, MAX_BATCH } from '../sessionSelection'
import type { useLifecycle } from './lifecycleStore'
import type { useScopedPreferences } from './preferencesStore'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'

export const lifecycleBatchLabels = { archive: '归档', unarchive: '恢复归档', delete: '永久删除' } as const
export const batchResultLabels = {
  confirmed: '已确认',
  rejected: '已拒绝',
  unknown: '结果未知',
  skipped: '已跳过',
  pending: '尚未开始',
  submitting: '提交中',
  awaiting_confirmation: '等待确认',
} as const

type Options = {
  refs: Readonly<Ref<Row[]>>
  groups: Readonly<Ref<Section<Row>[]>>
  view: Readonly<Ref<ViewMode>>
  archived: Readonly<Ref<boolean>>
  selectedEnvironment: Readonly<Ref<string>>
  query: Readonly<Ref<string>>
  filterSelection: Readonly<Ref<SessionFilterSelection>>
  isCollapsed: (group: Section<Row>) => boolean
  lifecycle: Pick<
    ReturnType<typeof useLifecycle>,
    'busy' | 'pendingFor' | 'submitBatch' | 'checkBatch' | 'batches'
  >
  prefs: Pick<ReturnType<typeof useScopedPreferences>, 'editable' | 'busy'>
  canDelete: () => boolean
  canManage: () => boolean
  lifecycleBatchLimit: () => number
  lifecycleScopeAvailable: (scope: EnvironmentScope) => boolean
  changePreference: (scope: SessionRef, apply: (data: Organization) => void) => Promise<boolean>
  applyLifecycleResult: (scope: SessionRef, action: LifecycleAction) => void
  preferenceError: Ref<string>
  schedule: () => void
  resetOn: WatchSource[]
  closeQuickActions: () => void
}

/** Batch UI state; the authorized lifecycle and preference ports still own all writes. */
export function useSessionBatch(options: Options) {
  const {
    refs,
    groups,
    view,
    archived,
    selectedEnvironment,
    query,
    filterSelection,
    isCollapsed,
    lifecycle,
    prefs,
    lifecycleScopeAvailable,
    changePreference,
    applyLifecycleResult,
    preferenceError,
    schedule,
  } = options
  const lifecycleBusy = lifecycle.busy
  const batchMode = ref(false)
  const batch = ref(new Set<string>())
  const batchAction = ref<BatchAction>('pin')
  const batchBusy = ref(false)
  const batchOutcome = ref<{
    scope: EnvironmentScope
    items: (LifecycleBatchResult & { title: string })[]
  } | null>(null)
  const batchPanels = computed(() => {
    if (!batchMode.value || !isLifecycleBatch(batchAction.value)) return []
    return [...lifecycle.batches.value.values()].reverse().flatMap(({ batch, results, checking, error }) => {
      if (batch.action !== batchAction.value || !lifecycleScopeAvailable(batch)) return []
      const titles = new Map(
        refs.value
          .filter((row) => scopeKey(row) === scopeKey(batch))
          .map((row) => [row.threadId, row.thread.title]),
      )
      for (const item of batchOutcome.value?.items ?? [])
        if (item.batchId === batch.batchId) titles.set(item.threadId, item.title)
      const count = (state: LifecycleBatchResult['state']) =>
        results.filter((item) => item.state === state).length
      const waiting = results.filter((item) => !batchItemSettled(item)).length
      const reviewed = results.filter((item) => item.state === 'unknown' && item.reviewed).length
      return [
        {
          batchId: batch.batchId,
          checking,
          error,
          waiting,
          reviewed,
          confirmed: count('confirmed'),
          rejected: count('rejected'),
          skipped: count('skipped'),
          items: results.map((item) => ({ ...item, title: titles.get(item.threadId) ?? item.threadId })),
        },
      ]
    })
  })
  function toggleBatch(row: Row) {
    if (batchDisabled(row)) return
    if (batch.value.has(rowKey(row))) batch.value.delete(rowKey(row))
    else batch.value.add(rowKey(row))
  }
  const batchRows = computed(() => refs.value.filter((row) => batch.value.has(rowKey(row))))
  const batchLimit = computed(() =>
    isLifecycleBatch(batchAction.value) ? options.lifecycleBatchLimit() : MAX_BATCH,
  )
  function eligibleForBatch(row: Row, action: BatchAction) {
    if (!isLifecycleBatch(action)) return prefs.editable(row)
    const permitted = action === 'delete' ? options.canDelete() : options.canManage()
    return (
      permitted &&
      lifecycleScopeAvailable(row) &&
      !lifecycle.pendingFor(row).length &&
      lifecycleEligible(row.thread, action, archived.value)
    )
  }
  function batchDisabled(row: Row) {
    return (
      batchBusy.value ||
      lifecycleBusy.value ||
      !eligibleForBatch(row, batchAction.value) ||
      (!!batchRows.value.length && scopeKey(batchRows.value[0]) !== scopeKey(row)) ||
      (!batch.value.has(rowKey(row)) && batch.value.size >= batchLimit.value)
    )
  }
  const batchCandidates = computed(() =>
    groups.value
      .flatMap((group) => (view.value === 'directory' && isCollapsed(group) ? [] : group.rows))
      .filter((row) => eligibleForBatch(row, batchAction.value)),
  )
  const batchTarget = computed(
    () => batchRows.value[0] ?? batchCandidates.value.find((row) => row.target === selectedEnvironment.value),
  )
  const selectableBatch = computed(() => {
    const target = batchTarget.value
    return target
      ? batchCandidates.value.filter((row) => scopeKey(row) === scopeKey(target)).slice(0, batchLimit.value)
      : []
  })
  function selectBatchRows() {
    if (!batchBusy.value) batch.value = new Set(selectableBatch.value.map(rowKey))
  }
  const cannotCommitBatch = computed(() => {
    const rows = batchRows.value
    const action = batchAction.value
    return (
      batchBusy.value ||
      lifecycleBusy.value ||
      !rows.length ||
      rows.some((row) => !eligibleForBatch(row, action)) ||
      (!isLifecycleBatch(action) && !!prefs.busy.value[scopeKey(rows[0])])
    )
  })
  async function commitBatch() {
    const rows = batchRows.value
    const action = batchAction.value
    if (!rows.length || rows.some((row) => scopeKey(row) !== scopeKey(rows[0]))) return
    if (isLifecycleBatch(action)) {
      if (batchBusy.value || lifecycleBusy.value) return
      const scope = rows[0]
      const wasArchived = archived.value
      const selection = filterSelection.value
      const originalQuery = query.value
      const current = () =>
        batchMode.value &&
        batchAction.value === action &&
        lifecycleScopeAvailable(scope) &&
        filterSelection.value === selection &&
        query.value === originalQuery
      batchBusy.value = true
      batchOutcome.value = null
      preferenceError.value = ''
      try {
        const results = await lifecycle.submitBatch(rows, action, wasArchived, current, (ref) =>
          batchCandidates.value.some((candidate) => rowKey(candidate) === rowKey(ref)),
        )
        if (!current()) return
        const subjects = new Map(rows.map((row) => [row.threadId, row]))
        const items = results.map((result) => ({
          ...result,
          title: subjects.get(result.threadId)!.thread.title,
        }))
        for (const result of results) {
          if (result.state === 'confirmed') applyLifecycleResult(subjects.get(result.threadId)!, action)
        }
        batchOutcome.value = { scope: { target: scope.target, epoch: scope.epoch }, items }
      } catch (error) {
        if (current()) preferenceError.value = (error as Error).message
      } finally {
        batchBusy.value = false
        batch.value.clear()
        schedule()
      }
      return
    }
    if (
      await changePreference(rows[0], (data) =>
        Object.assign(
          data,
          applyBatch(
            data,
            rows.map((row) => row.thread),
            action,
          ),
        ),
      )
    )
      batch.value.clear()
  }
  watch([batchCandidates, batchLimit], ([candidates, limit]) => {
    if (batchBusy.value) return
    const visible = new Set(candidates.map(rowKey))
    batch.value = new Set([...batch.value].filter((key) => visible.has(key)).slice(0, limit))
  })
  watch(options.resetOn, () => {
    batch.value.clear()
    batchOutcome.value = null
  })
  watch(batchMode, () => {
    options.closeQuickActions()
    batch.value.clear()
    batchOutcome.value = null
  })
  watch(batchAction, () => {
    batchOutcome.value = null
  })
  function changeArchiveMode(isArchived: boolean) {
    if (batchAction.value === 'archive' && isArchived) batchAction.value = 'unarchive'
    if (batchAction.value === 'unarchive' && !isArchived) batchAction.value = 'archive'
  }

  function pruneSelection() {
    for (const key of batch.value) if (!refs.value.some((row) => rowKey(row) === key)) batch.value.delete(key)
  }
  return {
    batchMode,
    batch,
    batchAction,
    batchBusy,
    batchOutcome,
    batchPanels,
    batchRows,
    batchTarget,
    selectableBatch,
    cannotCommitBatch,
    batchDisabled,
    toggleBatch,
    selectBatchRows,
    commitBatch,
    changeArchiveMode,
    pruneSelection,
  }
}
