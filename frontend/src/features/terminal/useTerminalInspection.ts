import { ref, type Ref } from 'vue'
import type { SessionRef } from '../../domain/scope'
import type { TerminalSlot } from '../../domain/session'
import { readTerminalSlots, terminalLabels } from '../../domain/terminalStatus'
import type { TerminalPort } from '../../ports/terminal'

type Subject = {
  scope: SessionRef & { transport: Pick<TerminalPort, 'inspect'> }
  slotNumber: number
  device: string
  instance?: string
  blocked: boolean
}
type Options = {
  ready: Ref<boolean>
  inspectable: Ref<boolean>
  hidden: Ref<boolean>
  ending: Ref<boolean>
  active(): WebSocket | null
  fail(code: 'slot'): void
  disconnect(): void
  emit: {
    (event: 'inventory', rows: TerminalSlot[]): void
    (event: 'status', label: string): void
  }
}

/** Observe the visible pane. The detached path has no capability to open a PTY. */
export function useTerminalInspection(
  props: Subject,
  { ready, inspectable, hidden, ending, active, fail, disconnect, emit }: Options,
) {
  const inspecting = ref(false)
  const inspectionError = ref('')
  let inspector: AbortController | undefined
  let inspectTimer: number | undefined
  function stopInspection() {
    clearTimeout(inspectTimer)
    inspector?.abort()
    inspector = undefined
    inspecting.value = false
  }
  function receiveInspection(value: unknown) {
    stopInspection()
    const rows = readTerminalSlots(value)
    if (!rows) {
      inspectionError.value = '状态未知，已保留上次记录。'
      return
    }
    inspectionError.value = ''
    emit('inventory', rows)
    const current = rows.find((s) => s.slot === props.slotNumber)
    if (current && props.instance) {
      if (ready.value && (current.instance !== props.instance || current.state === 'ended')) fail('slot')
      emit('status', terminalLabels[current.state])
    }
  }
  async function refreshTerminals() {
    if (hidden.value || props.blocked || inspecting.value || ending.value) return
    inspecting.value = true
    inspectionError.value = ''
    const socket = active()
    if (ready.value && inspectable.value && socket?.readyState === WebSocket.OPEN) {
      inspectTimer = window.setTimeout(() => receiveInspection(null), 16000)
      socket.send(JSON.stringify({ type: 'inspect' }))
      return
    }
    // A displaced or disconnected pane may inspect its slot without opening a PTY.
    const controller = (inspector = new AbortController())
    try {
      const rows = await props.scope.transport.inspect(props.scope, props.device, controller.signal)
      if (!controller.signal.aborted) receiveInspection(rows)
    } catch (err) {
      if (controller.signal.aborted) return
      if (err instanceof Error && err.message === 'changed') return disconnect()
      receiveInspection(null)
    }
  }
  return { inspecting, inspectionError, stopInspection, receiveInspection, refreshTerminals }
}
