import { onBeforeUnmount, shallowReactive, shallowRef, watch, type Ref } from 'vue'
import { currentScope, sessionKey, type EnvironmentVersions, type SessionRef } from '../domain/scope'
import type { TerminalSlot } from '../domain/session'
import { inspectTerminal } from './terminalSocket'

export const terminalLabels = {
  active: '运行中',
  idle: '前台空闲',
  unknown: '状态未知',
  ended: '已结束',
}

export function readTerminalSlots(value: unknown): TerminalSlot[] | null {
  if (
    !Array.isArray(value) ||
    value.length > 4 ||
    value.some(
      (row) =>
        !row ||
        !Number.isInteger(row.slot) ||
        row.slot < 1 ||
        row.slot > 4 ||
        typeof row.instance !== 'string' ||
        !/^[a-f0-9]{32}$/.test(row.instance) ||
        typeof row.state !== 'string' ||
        !Object.hasOwn(terminalLabels, row.state) ||
        !Number.isSafeInteger(row.confirmedAt) ||
        row.confirmedAt < 1 ||
        row.confirmedAt > 8640000000000000,
    ) ||
    new Set(value.map((row) => row.slot)).size !== value.length
  )
    return null
  return value as TerminalSlot[]
}

export function mergeTerminals(previous: TerminalSlot[], incoming: TerminalSlot[]) {
  const slots = new Map(previous.map((row) => [row.slot, row]))
  for (const row of incoming) {
    const last = slots.get(row.slot)
    if (last && last.confirmedAt > row.confirmedAt) continue
    if (last?.instance === row.instance && last.state === 'ended') continue
    if (last && last.instance !== row.instance && last.confirmedAt === row.confirmedAt) continue
    slots.set(row.slot, row)
  }
  return [...slots.values()].sort((a, b) => a.slot - b.slot)
}

export function terminalTime(ms: number) {
  const when = new Date(ms)
  const pair = (n: number) => String(n).padStart(2, '0')
  const day =
    when.toDateString() === new Date().toDateString() ? '' : when.getMonth() + 1 + '/' + when.getDate() + ' '
  return day + pair(when.getHours()) + ':' + pair(when.getMinutes())
}

export function describeTerminals(slots: TerminalSlot[], local?: string) {
  if (!slots.length) return ''
  const live = slots.filter((s) => s.state !== 'ended')
  const selected = live.length ? live : slots
  const state = selected.some((s) => s.state === 'active')
    ? 'active'
    : selected.some((s) => s.state === 'unknown')
      ? 'unknown'
      : selected[0].state
  const times = selected.filter((s) => s.state === state).map((s) => s.confirmedAt)
  const time = live.length ? Math.min(...times) : Math.max(...times)
  const count = live.length ? ' ×' + live.length : ''
  const label = live.length && local === '状态未知' ? local : terminalLabels[state]
  return '终端' + count + ' · ' + label + ' · 上次确认 ' + terminalTime(time)
}

type ReportRow = SessionRef & { thread: { terminalSlots?: TerminalSlot[] | null } }
type Report = { scope: SessionRef; slots: TerminalSlot[]; failedAt?: number }

// A live pane may be newer than an in-flight page. Keep only scoped metadata in memory.
export function useTerminalReports(versions: Ref<EnvironmentVersions | null>) {
  const observations = shallowReactive(new Map<string, Report>())
  const key = (s: SessionRef) => sessionKey(s.target, s.epoch, s.threadId)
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
    const { target, epoch, threadId } = scope
    const id = key(scope)
    const slots = mergeTerminals(observations.get(id)?.slots ?? [], rows)
    observations.delete(id)
    observations.set(id, { scope: { target, epoch, threadId }, slots, failedAt })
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
      const rows = readTerminalSlots(await inspectTerminal(scope, device, controller.signal))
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
  function forgetTarget(target: string) {
    if (pending.value?.scope.target === target) cancel()
    for (const [id, record] of observations) if (record.scope.target === target) observations.delete(id)
  }
  return { remember, read, failed, forget, forgetTarget, refresh, pending }
}
