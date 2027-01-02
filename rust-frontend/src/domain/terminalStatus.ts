import type { TerminalSlot } from './session'

export const controlOnlyMessage = '此连接仅支持 Codex，无法打开 SSH 终端。'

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
  // Only slot metadata belongs in the in-memory inventory. Do not retain
  // arbitrary extension fields from the wire, even on a valid record.
  return value.map(({ slot, instance, state, confirmedAt }: TerminalSlot) => ({
    slot,
    instance,
    state,
    confirmedAt,
  }))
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
  // Keep ended instances for out-of-order reads, but never count them as live terminals.
  const live = slots.filter((s) => s.state !== 'ended')
  if (!live.length) return ''
  const state = live.some((s) => s.state === 'active')
    ? 'active'
    : live.some((s) => s.state === 'unknown')
      ? 'unknown'
      : 'idle'
  const time = Math.min(...live.filter((s) => s.state === state).map((s) => s.confirmedAt))
  const label = local === '状态未知' ? local : terminalLabels[state]
  return '终端 ×' + live.length + ' · ' + label + ' · 上次确认 ' + terminalTime(time)
}
