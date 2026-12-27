import { computed, watch, type Ref } from 'vue'
import { lifecycleEligible } from '../../domain/lifecycle'
import { rowKey } from '../catalog'
import type { SessionManagementOptions } from './sessionActions'

export function useSessionEntry(options: SessionManagementOptions, lifecycleError: Ref<string>) {
  const {
    current,
    selected,
    control,
    archived,
    lifecycle,
    lifecycleCurrent,
    openLifecycleResult,
    sameSelection,
    refreshCommandControl,
    schedule,
  } = options
  const lifecycleBusy = lifecycle.busy
  // A passive catalogue can still list a running thread while the workbench
  // is verifying it again. That read-only result is not an invitation to resume.
  const sessionSyncing = computed(() => {
    const row = current.value
    const snapshot = control.value
    return (
      !archived.value &&
      row?.loaded === true &&
      snapshot?.thread.attached === false &&
      (snapshot.attachmentPending || row.thread.attached)
    )
  })
  // Either projection may arrive first. Only a fresh unloaded catalogue row
  // can offer manual recovery while the old control snapshot is retiring.
  const releaseNote = computed(() => {
    const row = current.value
    if (archived.value || !row || row.loaded === false) return ''
    const thread = row.thread.planReleasePending ? row.thread : control.value?.thread
    return thread?.planReleasePending ? thread.attachNote || '等待 Codex 卸载，随后请手动恢复会话。' : ''
  })
  const sessionEntry = computed(() => {
    const row = current.value
    if (!row || archived.value || releaseNote.value || sessionSyncing.value || !lifecycleCurrent(row))
      return null
    if (row.loaded === true && control.value?.thread.attached === false)
      return { row, action: 'attach' as const }
    if (row.loaded === false && lifecycleEligible(row.thread, 'resume', false))
      return { row, action: 'resume' as const }
    return null
  })
  const lifecyclePending = computed(() => (selected.value ? lifecycle.pendingFor(selected.value) : []))
  watch([selected, archived], () => {
    lifecycleError.value = ''
  })
  async function enterSession() {
    const entry = sessionEntry.value
    if (!entry || lifecycleBusy.value || lifecyclePending.value.length) return
    const { row, action } = entry
    lifecycleError.value = ''
    const current = () => sameSelection(row) && lifecycleCurrent(row)
    const eligible = () => {
      const latest = sessionEntry.value
      return !!latest && latest.action === action && rowKey(latest.row) === rowKey(row)
    }
    try {
      const result = await lifecycle.submit({ kind: 'resume', scope: row }, current, eligible)
      if (!current()) return
      if (result && action === 'attach') await refreshCommandControl(true)
      else if (result) openLifecycleResult(row, result, row.threadId)
    } catch (e) {
      if (sameSelection(row)) lifecycleError.value = (e as Error).message
    } finally {
      schedule()
    }
  }
  async function checkLifecycle() {
    const scope = selected.value
    if (!scope || lifecycleBusy.value) return
    lifecycleError.value = ''
    try {
      const results = await lifecycle.inspect(scope, () => sameSelection(scope) && lifecycleCurrent(scope))
      if (!sameSelection(scope) || !lifecycleCurrent(scope)) return
      const confirmed = results.find((item) => item.action === 'resume' && item.state === 'confirmed')
      if (confirmed) openLifecycleResult(scope, confirmed, scope.threadId)
      else schedule()
    } catch (e) {
      if (sameSelection(scope)) lifecycleError.value = (e as Error).message
    }
  }

  return { sessionEntry, sessionSyncing, releaseNote, lifecyclePending, enterSession, checkLifecycle }
}
