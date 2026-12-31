import { computed, ref, watch, type Ref, type WatchSource } from 'vue'
import type { Section } from '../../domain/catalog'
import {
  batchItemSettled,
  lifecycleEligible,
  type LifecycleAction,
  type BatchLifecycleAction,
  type BatchReceipt,
  type LifecycleBatchResult,
} from '../../domain/lifecycle'
import type { Organization } from '../../domain/preferences'
import { scopeKey, type EnvironmentScope, type SessionRef } from '../../domain/scope'
import type { SessionFilterSelection } from '../catalog'
import { applyBatch, isLifecycleBatch, type BatchAction, MAX_BATCH } from '../../domain/sessionSelection'
import type { SessionActions } from './sessionActions'
import type { useScopedPreferences } from '../catalog'
import { rowKey, type SessionRowRef as Row } from '../catalog'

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
  archived: Readonly<Ref<boolean>>
  selectedEnvironment: Readonly<Ref<string>>
  query: Readonly<Ref<string>>
  filterSelection: Readonly<Ref<SessionFilterSelection>>
  lifecycle: Pick<SessionActions, 'busy' | 'pendingFor'> & {
    batches: Readonly<Ref<ReadonlyMap<string, BatchReceipt>>>
    submitBatch(
      rows: SessionRef[],
      action: BatchLifecycleAction,
      archived: boolean,
      current: () => boolean,
      eligible: (row: SessionRef) => boolean,
    ): Promise<LifecycleBatchResult[]>
  }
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
    archived,
    selectedEnvironment,
    query,
    filterSelection,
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
    return [...lifecycle.batches.value]
      .reverse()
      .flatMap(([key, { batch, results, checking, error, unverifiable }]) => {
        if (batch.action !== batchAction.value || !lifecycleScopeAvailable(batch)) return []
        const titles = new Map(
          refs.value
            .filter((row) => scopeKey(row) === scopeKey(batch))
            .map((row) => [row.threadId, row.thread.title]),
        )
        const outcome = batchOutcome.value
        if (outcome && scopeKey(outcome.scope) === scopeKey(batch))
          for (const item of outcome.items)
            if (item.batchId === batch.batchId) titles.set(item.threadId, item.title)
        const count = (state: LifecycleBatchResult['state']) =>
          results.filter((item) => item.state === state).length
        const waiting = results.filter((item) => !batchItemSettled(item)).length
        const reviewed = results.filter((item) => item.state === 'unknown' && item.reviewed).length
        return [
          {
            key,
            batchId: batch.batchId,
            checking,
            error,
            unverifiable,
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
    batchMode.value
      ? groups.value.flatMap((group) => group.rows).filter((row) => eligibleForBatch(row, batchAction.value))
      : [],
  )
  // Reuse one candidate index for every member during both authorizations.
  const visible = computed(() => new Set(batchCandidates.value.map(rowKey)))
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
    if (batchMode.value && !batchBusy.value && !lifecycleBusy.value)
      batch.value = new Set(selectableBatch.value.map(rowKey))
  }
  const cannotCommitBatch = computed(() => {
    const rows = batchRows.value
    const action = batchAction.value
    return (
      batchBusy.value ||
      lifecycleBusy.value ||
      !batchMode.value ||
      !rows.length ||
      rows.length !== batch.value.size ||
      rows.length > batchLimit.value ||
      rows.some((row) => scopeKey(row) !== scopeKey(rows[0]) || !visible.value.has(rowKey(row))) ||
      (!isLifecycleBatch(action) && !!prefs.busy.value[scopeKey(rows[0])])
    )
  })
  async function commitBatch() {
    const rows = batchRows.value
    const action = batchAction.value
    if (cannotCommitBatch.value) return
    if (isLifecycleBatch(action)) {
      const scope = rows[0]
      const wasArchived = archived.value
      const selection = filterSelection.value
      const originalQuery = query.value
      const current = () =>
        batchMode.value &&
        archived.value === wasArchived &&
        batchAction.value === action &&
        lifecycleScopeAvailable(scope) &&
        filterSelection.value === selection &&
        query.value === originalQuery
      batchBusy.value = true
      batchOutcome.value = null
      preferenceError.value = ''
      try {
        const results = await lifecycle.submitBatch(rows, action, wasArchived, current, (ref) => {
          // Changing a filter and restoring it clears selection even if the row is visible again.
          const key = rowKey(ref)
          return batch.value.size === rows.length && batch.value.has(key) && visible.value.has(key)
        })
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
  watch([batchCandidates, batchLimit], ([, limit]) => {
    if (batchBusy.value || !batch.value.size) return
    batch.value = new Set([...batch.value].filter((key) => visible.value.has(key)).slice(0, limit))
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
    for (const key of batch.value) if (!visible.value.has(key)) batch.value.delete(key)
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
