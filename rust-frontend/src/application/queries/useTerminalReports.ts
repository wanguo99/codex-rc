import { onBeforeUnmount, shallowReactive, shallowRef, watch, type Ref } from 'vue'
import {
  currentScope,
  sessionRef,
  sessionRefKey as key,
  type EnvironmentVersions,
  type SessionRef,
} from '../../domain/scope'
import type { TerminalSlot } from '../../domain/session'
import type { TerminalPort } from '../../ports/terminal'

import { describeTerminals, mergeTerminals, readTerminalSlots } from '../../domain/terminalStatus'

type ReportRow = SessionRef & { thread: { terminalSlots?: TerminalSlot[] | null } }
type Report = { scope: SessionRef; slots: TerminalSlot[]; failedAt?: number; summary?: string }

// A live pane may be newer than an in-flight page. Keep only scoped metadata in memory.
export function useTerminalReports(
  versions: Ref<EnvironmentVersions | null>,
  inspectTerminal: TerminalPort['inspect'],
) {
  const observations = shallowReactive(new Map<string, Report>())
  const pending = shallowRef<{ scope: SessionRef; controller: AbortController }>()
  function cancel() {
    pending.value?.controller.abort()
    pending.value = undefined
  }
  onBeforeUnmount(cancel)
  watch(versions, (all) => {
    if (pending.value && (!all || !currentScope(pending.value.scope, all))) cancel()
    if (!all) return
    for (const [id, record] of observations) if (!currentScope(record.scope, all)) observations.delete(id)
  })
  function remember(scope: SessionRef, rows: TerminalSlot[], failedAt?: number) {
    if (versions.value && !currentScope(scope, versions.value)) return
    const id = key(scope)
    const slots = mergeTerminals(observations.get(id)?.slots ?? [], rows)
    observations.delete(id)
    observations.set(id, { scope: sessionRef(scope), slots, failedAt })
    if (observations.size > 128) observations.delete(observations.keys().next().value!)
  }
  function read(row: ReportRow) {
    const cached = row.thread.terminalSlots
    const observed = observations.get(key(row))
    if (!cached?.length) return observed?.slots ?? []
    return mergeTerminals(readTerminalSlots(cached) ?? [], observed?.slots ?? [])
  }
  const latest = (row: ReportRow) => Math.max(0, ...read(row).map((s) => s.confirmedAt))
  function failed(row: ReportRow) {
    const at = observations.get(key(row))?.failedAt
    return at !== undefined && at === latest(row)
  }
  async function refresh(scope: ReportRow, device: string, valid: () => boolean) {
    if (!valid() || (pending.value && key(pending.value.scope) === key(scope))) return
    cancel()
    // Never cover a newer observation (possibly from a different device)
    // with a failure of this earlier request.
    const checkedAt = latest(scope)
    const controller = new AbortController()
    pending.value = { scope, controller }
    try {
      const rows = readTerminalSlots(await inspectTerminal(scope, device, controller.signal, valid))
      if (controller.signal.aborted || !valid()) return
      if (rows?.length) {
        remember(scope, rows)
        return true
      }
    } catch {
      if (controller.signal.aborted || !valid()) return
    } finally {
      if (pending.value?.controller === controller) cancel()
    }
    remember(scope, [], checkedAt)
    return false
  }
  function forget(scope: SessionRef) {
    if (pending.value && key(pending.value.scope) === key(scope)) cancel()
    observations.delete(key(scope))
  }
  function forgetTarget(target: string, retainSummary = false) {
    if (pending.value?.scope.target === target) cancel()
    for (const [id, record] of observations) {
      if (record.scope.target !== target) continue
      // A control-only transition can keep a confirmed label for this exact
      // session. Never keep instance IDs or turn a label back into slots.
      const summary =
        retainSummary && describeTerminals(record.slots, record.failedAt ? '状态未知' : undefined)
      if (summary) observations.set(id, { scope: record.scope, slots: [], summary })
      else observations.delete(id)
    }
  }
  const lastSummary = (scope: SessionRef) => observations.get(key(scope))?.summary
  return { remember, read, failed, forget, forgetTarget, refresh, pending, cancel, lastSummary }
}
