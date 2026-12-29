import { computed, defineAsyncComponent, ref, shallowReactive, watch, type Ref } from 'vue'
import type { EnvironmentSummary } from '../../domain/environment'
import {
  currentScope,
  sessionRefKey as rowKey,
  type EnvironmentVersions,
  type SessionRef,
} from '../../domain/scope'
import type { TerminalSlot } from '../../domain/session'
import type { SessionRowRef as Row } from '../catalog'
import type { TerminalPort, TerminalHandshake } from '../../ports/terminal'
import { controlOnlyMessage, describeTerminals } from '../../domain/terminalStatus'
import { useTerminalReports } from '../../application/queries/useTerminalReports'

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
  const restricted = computed(
    () => new Set(environments.value.filter((env) => env.terminalRestricted).map((env) => env.target)),
  )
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
    if (restricted.value.has(scope.target) || (versions.value && !currentScope(scope, versions.value))) return
    if (!label || label === '已结束') states.delete(rowKey(scope))
    else
      states.set(rowKey(scope), {
        scope: { target: scope.target, epoch: scope.epoch, threadId: scope.threadId },
        label,
      })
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
  function forgetTerminalTarget(target: string) {
    if (terminalWindow.value) terminalWindow.value.closeTarget(target)
    else if (terminal.value?.target === target) terminal.value = null
    for (const [key, item] of states) if (item.scope.target === target) states.delete(key)
    terminalReports.forgetTarget(target)
  }
  // The terminal grant can be withdrawn while Codex stays on the same
  // connection. Retire that target's panes and unopened handshake immediately.
  watch(
    restricted,
    (next, previous) => {
      for (const target of next) if (!previous.has(target)) forgetTerminalTarget(target)
    },
    { flush: 'sync' },
  )
  function terminalLabel(row: Row) {
    if (!sshTerminalEnabled || archived.value || restricted.value.has(row.target)) return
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
      environments.value.some((env) => env.target === row.target && !env.terminalRestricted)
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
    const env = environments.value.find((item) => item.target === row.target)
    if (!env?.manageable || env.connection !== 'online') return
    if (env.terminalRestricted) return showToast(controlOnlyMessage)
    if (
      terminal.value &&
      rowKey(terminal.value) === rowKey(row) &&
      (!terminalWindow.value || terminalWindow.value.hasScope(row))
    )
      return terminalWindow.value?.show()
    terminal.value = {
      target: row.target,
      threadId: row.threadId,
      epoch: row.epoch,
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
      if (!restricted.value.has(scope.target)) terminalReports.remember(scope, slots)
    },
  }
}
