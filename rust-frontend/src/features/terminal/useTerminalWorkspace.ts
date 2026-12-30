import { computed, defineAsyncComponent, ref, shallowReactive, shallowRef, watch, type Ref } from 'vue'
import { onlineManagedTarget, type EnvironmentSummary } from '../../domain/environment'
import {
  currentScope,
  sessionRef,
  sessionRefKey as rowKey,
  type EnvironmentVersions,
  type SessionRef,
} from '../../domain/scope'
import type { TerminalSlot } from '../../domain/session'
import type { SessionRowRef as Row } from '../catalog'
import type { TerminalPort, TerminalHandshake } from '../../ports/terminal'
import { controlOnlyMessage, describeTerminals } from '../../domain/terminalStatus'
import { useTerminalReports } from '../../application/queries/useTerminalReports'

type TerminalAccess = { enabled: boolean; configRevision?: number; grantedEpoch?: string | null }

type Options = {
  sshTerminalEnabled: boolean
  transport: TerminalPort
  current: Readonly<Ref<Row | undefined>>
  inspection: Readonly<Ref<Row | undefined>>
  environments: Readonly<Ref<EnvironmentSummary[]>>
  versions: Ref<EnvironmentVersions | null>
  archived: Readonly<Ref<boolean>>
  workspaceModalOpen: Readonly<Ref<boolean>>
  device: () => string
  valid: (row: Row) => boolean
  showToast: (text: string) => void
}

/** The workbench owns the authorization signals. Terminal windows, pending
 * connections and observation lifetimes stay together in this controller. */
export function useTerminalWorkspace(options: Options) {
  const { sshTerminalEnabled, transport } = options
  const { current, environments, versions, archived, workspaceModalOpen, showToast } = options
  const entry = computed(() => {
    const row = current.value
    return sshTerminalEnabled && row && !archived.value && row.loaded !== false ? row : undefined
  })
  const terminalReports = useTerminalReports(versions, transport.inspect)
  const access = shallowRef(new Map<string, TerminalAccess>())
  const enabled = (scope: SessionRef) => access.value.get(scope.target)?.enabled
  watch(() => options.inspection.value && rowKey(options.inspection.value), terminalReports.cancel)
  const SshTerminal = defineAsyncComponent({
    loader: () => import('./SshTerminal.vue'),
    onError(_, __, fail) {
      terminal.value = null
      showToast('终端加载失败，请刷新页面后重试。')
      fail()
    },
  })
  const terminal = ref<
    | (SessionRef & {
        label: string
        pending: TerminalHandshake
        transport: TerminalPort
        slots: TerminalSlot[]
      })
    | null
  >(null)
  watch(
    terminal,
    (scope, _, cleanup) => {
      if (!scope) return
      function cancelOpening() {
        if (!terminalWindow.value) terminal.value = null
      }
      window.addEventListener('pagehide', cancelOpening)
      cleanup(() => {
        window.removeEventListener('pagehide', cancelOpening)
        scope.pending.cancel()
      })
    },
    { flush: 'sync' },
  )
  const terminalWindow = ref<InstanceType<typeof SshTerminal> | null>(null)
  // Until a pane mounts, the handshake belongs only to the initiating selection.
  // Once mounted, other panes can remain open while browsing another chat.
  watch(entry, (row) => {
    const scope = terminal.value
    if (scope && !terminalWindow.value && (!row || rowKey(row) !== rowKey(scope))) terminal.value = null
  })
  const states = shallowReactive(new Map<string, { scope: SessionRef; label: string }>())
  function reportTerminal(scope: SessionRef, label: string) {
    if (!enabled(scope) || (versions.value && !currentScope(scope, versions.value))) return
    if (!label || label === '已结束') states.delete(rowKey(scope))
    else states.set(rowKey(scope), { scope: sessionRef(scope), label })
  }
  watch(versions, (next) => {
    if (next) for (const [key, item] of states) if (!currentScope(item.scope, next)) states.delete(key)
  })
  function forgetTerminal(scope: SessionRef) {
    if (terminalWindow.value) terminalWindow.value.closeScope(scope)
    else if (terminal.value && rowKey(terminal.value) === rowKey(scope)) terminal.value = null
    states.delete(rowKey(scope))
    terminalReports.forget(scope)
  }
  function forgetTerminalTarget(target: string, retainSummary = false) {
    if (terminalWindow.value) terminalWindow.value.closeTarget(target)
    else if (terminal.value?.target === target) terminal.value = null
    for (const [key, item] of states) if (item.scope.target === target) states.delete(key)
    terminalReports.forgetTarget(target, retainSummary)
  }
  // The terminal grant can be withdrawn while Codex stays on the same
  // connection. Retire that target's panes and unopened handshake immediately.
  watch(
    environments,
    (rows) => {
      const previous = access.value
      const next = new Map<string, TerminalAccess>()
      for (const { target, connection, manageable, terminalRestricted, configRevision } of rows) {
        if (!manageable || connection !== 'online') continue
        const before = previous.get(target)
        // Snapshot the epoch with the roster. A new live event can precede
        // the corresponding roster and must not extend an earlier grant.
        const prior = before?.configRevision === configRevision ? before?.grantedEpoch : undefined
        // null is an online grant seen before the first live snapshot.
        // Bind it when the epoch becomes known, even on the revoking read.
        const grantedEpoch =
          terminalRestricted && prior !== null ? prior : (versions.value?.[target]?.epoch ?? prior ?? null)
        next.set(target, { enabled: !terminalRestricted, configRevision, grantedEpoch })
      }
      access.value = next
      for (const [target, before] of previous) {
        const after = next.get(target)
        if (!after || before.configRevision !== after.configRevision) forgetTerminalTarget(target)
        else if (before.enabled !== after.enabled) forgetTerminalTarget(target, !after.enabled)
      }
    },
    { immediate: true, deep: true, flush: 'sync' },
  )
  function terminalLabel(row: Row) {
    const mode = access.value.get(row.target)
    if (!sshTerminalEnabled || archived.value || !mode) return
    if (!mode.enabled && (mode.grantedEpoch === null || mode.grantedEpoch === row.epoch)) {
      const text = terminalReports.lastSummary(row)
      return text ? { text, refreshable: true, busy: false } : undefined
    }
    const local = terminalReports.failed(row) ? '状态未知' : states.get(rowKey(row))?.label
    const slots = terminalReports.read(row)
    const summary = describeTerminals(slots, local)
    // A temporary PTY has no inventory entry, even after a previous tmux instance ended.
    if (!summary && (!local || (slots.length && local !== '已连接'))) return
    const pending = terminalReports.pending.value
    return {
      text: summary || '终端 · ' + local,
      refreshable: !!summary,
      busy: !!pending && rowKey(pending.scope) === rowKey(row),
    }
  }
  async function refreshTerminal() {
    const row = options.inspection.value
    if (!row || !terminalLabel(row)?.refreshable) return
    const valid = () =>
      sshTerminalEnabled &&
      !archived.value &&
      options.valid(row) &&
      !!options.inspection.value &&
      rowKey(options.inspection.value) === rowKey(row) &&
      !!enabled(row)
    const result = await terminalReports.refresh(row, options.device(), valid)
    // The menu can receive a fresher catalog for the same scope during inspection.
    const latest = options.inspection.value
    if (
      result === false &&
      latest &&
      valid() &&
      terminalReports.failed(latest) &&
      terminalLabel(latest)?.refreshable
    ) {
      showToast('终端状态未知，已保留上次记录。')
    }
  }
  function openTerminal() {
    const row = entry.value
    if (!row || workspaceModalOpen.value || !options.valid(row)) return
    const env = onlineManagedTarget(environments.value, row)
    if (!env) return
    if (env.terminalRestricted) return showToast(controlOnlyMessage)
    if (
      terminal.value &&
      rowKey(terminal.value) === rowKey(row) &&
      (!terminalWindow.value || terminalWindow.value.hasScope(row))
    )
      return terminalWindow.value?.show()
    terminal.value = {
      ...sessionRef(row),
      label: env.label || 'SSH 终端',
      slots: terminalReports.read(row),
      transport,
      pending: transport.prepare(options.device()),
    }
  }

  return {
    SshTerminal,
    terminalEntry: entry,
    terminal,
    terminalWindow,
    terminalLabel,
    refreshTerminal,
    openTerminal,
    forgetTerminal,
    forgetTerminalTarget,
    reportTerminal,
    rememberTerminal(scope: SessionRef, slots: TerminalSlot[]) {
      if (enabled(scope)) terminalReports.remember(scope, slots)
    },
  }
}
