import { computed, onBeforeUnmount, ref, shallowReactive, watch } from 'vue'
import {
  currentScope,
  sessionRefKey as key,
  type EnvironmentVersions,
  type SessionRef,
} from '../../domain/scope'
import type { TerminalSlot } from '../../domain/session'
import type { ResumeEndpoint } from '../../domain/terminalResume'
import type TerminalPane from './TerminalPane.vue'
import type { TerminalPort, TerminalHandshake } from '../../ports/terminal'
import { mergeTerminals } from '../../domain/terminalStatus'

type Scope = SessionRef & {
  label: string
  pending: TerminalHandshake
  transport: TerminalPort
  slots: TerminalSlot[]
}
type Pane = {
  id: string
  scope: Scope
  slot: number
  instance?: string
  state: string
}
export type TerminalHost = {
  scope: Scope
  versions: EnvironmentVersions | null
  resumeId?: string
  readEndpoint: (signal: AbortSignal) => Promise<ResumeEndpoint>
  verifySensitive: (signal: AbortSignal) => Promise<boolean>
  device: string
  blocked: boolean
  preferenceError?: string
  terminalPasteEnter: boolean
}
export type TerminalEvents = {
  close: []
  status: [scope: SessionRef, state: string]
  inventory: [scope: SessionRef, rows: TerminalSlot[]]
}
/** One owner for each mounted pane, its slot and the last reported instance.
 * Observed inventory never opens a shell. Only a gesture may create another pane. */
export function useTerminalPanes(
  props: TerminalHost,
  emit: <K extends keyof TerminalEvents>(event: K, ...args: TerminalEvents[K]) => void,
) {
  const page = crypto.randomUUID()
  const panes = ref<Pane[]>([])
  const panels = new Map<string, InstanceType<typeof TerminalPane>>()
  const available = shallowReactive(new Map<string, Record<number, string>>())
  const reports = shallowReactive(new Map<string, TerminalSlot[]>())
  const group = computed(() => panes.value.filter((p) => key(p.scope) === key(props.scope)))
  const slots = computed(() => {
    const existing = Object.keys(available.get(key(props.scope)) ?? {}).map(Number)
    return [...new Set([...existing, ...group.value.map((p) => p.slot)])].sort()
  })
  const free = computed(() => [1, 2, 3, 4].find((n) => !slots.value.includes(n)))

  function show(slot?: number) {
    const existing = slot ? group.value.find((p) => p.slot === slot) : group.value.at(-1)
    if (!existing && panes.value.length >= 4) {
      props.scope.pending.cancel()
      window.alert('本页最多打开 4 个终端，请先断开不再使用的终端。')
      return
    }
    for (const panel of panels.values()) panel.hide()
    if (existing) {
      panes.value = [...panes.value.filter((p) => p !== existing), existing]
      panels.get(existing.id)?.show()
      return
    }
    // After a refresh, request the *same* instance. A reused slot must never
    // silently turn a reconnect into a new interactive session.
    const id = key(props.scope)
    const previous = reports.get(id)?.find((row) => row.state !== 'ended')
    const selected = slot ?? previous?.slot ?? 0
    const instance = available.get(id)?.[selected]
    panes.value.push({
      id: crypto.randomUUID(),
      scope: {
        ...props.scope,
        pending: slot ? props.scope.transport.prepare(props.device) : props.scope.pending,
      },
      slot: selected,
      instance: instance || undefined,
      state: '',
    })
  }
  function closeScope(scope: SessionRef) {
    for (const pane of panes.value) if (key(pane.scope) === key(scope)) remove(pane)
  }
  function closeTarget(target: string) {
    for (const pane of panes.value) if (pane.scope.target === target) remove(pane)
  }
  function hasScope(scope: SessionRef) {
    return panes.value.some((pane) => key(pane.scope) === key(scope))
  }
  watch(
    () => props.scope,
    (scope) => {
      if (group.value.length) scope.pending.cancel()
      else if (scope.slots.length && panes.value.length < 4) remember(scope, scope.slots)
      show()
    },
    { immediate: true },
  )
  function remember(scope: Scope, slots: TerminalSlot[]) {
    const id = key(scope)
    const rows = mergeTerminals(reports.get(id) ?? [], slots)
    reports.set(id, rows)
    available.set(
      id,
      Object.fromEntries(rows.filter((row) => row.state !== 'ended').map((row) => [row.slot, row.instance])),
    )
    emit('inventory', scope, rows)
  }
  function replace(pane: Pane, temporary = false) {
    if (props.blocked || key(pane.scope) !== key(props.scope)) return
    // Only an explicit action on a disconnected pane can accept the replacement.
    if (temporary) {
      const id = key(pane.scope)
      const sessions = { ...available.get(id) }
      delete sessions[pane.slot]
      available.set(id, sessions)
    }
    panes.value = panes.value.filter((candidate) => candidate !== pane)
    show(pane.slot)
  }
  function update(pane: Pane, state: string) {
    pane.state = state
    const statuses = panes.value.filter((p) => key(p.scope) === key(pane.scope)).map((p) => p.state)
    emit('status', pane.scope, statuses.includes('运行中') ? '运行中' : statuses.find(Boolean) || state)
  }
  function remove(pane: Pane, ended = false, confirmedAt?: number) {
    pane.scope.pending.cancel()
    panes.value = panes.value.filter((p) => p !== pane)
    const id = key(pane.scope)
    const sessions = { ...available.get(id) }
    if (ended && sessions[pane.slot] === pane.instance) delete sessions[pane.slot]
    if (ended && pane.instance && confirmedAt) {
      remember(pane.scope, [{ slot: pane.slot, instance: pane.instance, state: 'ended', confirmedAt }])
    }
    if (!hasScope(pane.scope)) {
      available.delete(id)
      reports.delete(id)
    } else available.set(id, sessions)
    update(pane, '')
    if (!panes.value.length) emit('close')
  }
  watch(
    () => props.versions,
    (versions) => {
      if (versions) for (const pane of panes.value) if (!currentScope(pane.scope, versions)) remove(pane)
    },
  )
  onBeforeUnmount(() => {
    for (const pane of panes.value) emit('status', pane.scope, '')
  })
  function bind(pane: Pane) {
    const {
      scope,
      resumeId,
      device,
      blocked,
      preferenceError,
      terminalPasteEnter,
      readEndpoint,
      verifySensitive,
    } = props
    const id = key(pane.scope)
    return {
      scope: pane.scope,
      slotNumber: pane.slot,
      instance: pane.instance,
      slots: reports.get(id) ?? [],
      page,
      resumeId: key(scope) === id && resumeId === pane.scope.threadId ? resumeId : undefined,
      readEndpoint,
      verifySensitive,
      device,
      blocked,
      preferenceError,
      terminalPasteEnter,
      onReady(slot?: number, sessions?: Record<number, string>) {
        pane.slot = slot || pane.slot || 1
        pane.instance = sessions?.[pane.slot]
        if (sessions) available.set(id, sessions)
        update(pane, sessions ? '状态未知' : '已连接')
      },
      onStatus: (state: string) => update(pane, state),
      onInventory: (rows: TerminalSlot[]) => remember(pane.scope, rows),
      onReplace: (temporary?: boolean) => replace(pane, temporary),
      onClose: (ended?: boolean, confirmedAt?: number) => remove(pane, ended, confirmedAt),
    }
  }
  return { panes, panels, slots, free, bind, controls: { show, closeScope, closeTarget, hasScope } }
}
