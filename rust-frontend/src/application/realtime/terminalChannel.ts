import type { Ref } from 'vue'
import type { SessionRef } from '../../domain/scope'
import type { TerminalPort, TerminalHandshake } from '../../ports/terminal'

type Subject = {
  device: string
  scope: SessionRef & { pending: TerminalHandshake; transport: Pick<TerminalPort, 'connect'> }
  slotNumber: number
  instance?: string
}
type Renderer = {
  cols: number
  rows: number
  write(data: Uint8Array, done: () => void): void
}
export type TerminalUpdate =
  | {
      type: 'ready'
      user: string
      host: string
      port: number
      cwd?: string
      resumed?: boolean
      persistent?: boolean
      inspect?: boolean
      slot?: number
      instances?: Record<number, string>
      windows?: boolean
      directoryIssue?: string
    }
  | { type: 'inventory'; slots: unknown }
  | { type: 'ended'; confirmedAt?: number }
  | { type: 'status'; state: string; confirmedAt: number; slots?: unknown }
  | { type: 'idle' }
  | { type: 'error'; code: string }

/** Only the visible pane supplies input. A new connection never owns bytes,
 * write callbacks or pending messages from its predecessor. */
export function createTerminalChannel(
  props: Subject,
  term: Renderer,
  ready: Ref<boolean>,
  ending: Ref<boolean>,
  receive: (frame: TerminalUpdate) => void,
  fail: (code: string) => void,
) {
  const paneId = crypto.randomUUID()
  const { target, threadId, epoch } = props.scope
  const device = props.device
  const current = () =>
    props.device === device &&
    props.scope.target === target &&
    props.scope.epoch === epoch &&
    props.scope.threadId === threadId
  let socket: WebSocket | null = null
  function open(defaultDirectory: boolean) {
    if (socket) return
    if (!current()) return fail('changed')
    const ws = defaultDirectory ? props.scope.transport.connect(device) : props.scope.pending.take()
    socket = ws
    ws.binaryType = 'arraybuffer'
    let pending = 0
    function sendOpen() {
      if (ws !== socket) return
      if (!current()) return fail('changed')
      ws.send(
        JSON.stringify({
          type: 'open',
          pageId: paneId,
          slot: props.slotNumber,
          instance: props.instance,
          targetId: target,
          threadId,
          epoch,
          cols: term.cols,
          rows: term.rows,
          defaultDirectory,
        }),
      )
    }
    ws.onmessage = (event) => {
      if (socket !== ws) return
      if (!current()) return fail('changed')
      if (event.data instanceof ArrayBuffer) {
        if (ending.value) return
        if (!ready.value || pending + event.data.byteLength > 1048576) return fail('capacity')
        const bytes = new Uint8Array(event.data)
        pending += bytes.length
        term.write(bytes, () => {
          pending -= bytes.length
        })
        return
      }
      let message
      try {
        message = JSON.parse(event.data)
      } catch {
        return fail('frame')
      }
      // Missing SSH peer information is never a usable confirmation.
      if (message?.type === 'ready') {
        const { user, host, port, slot, instances } = message
        if (
          ready.value ||
          ending.value ||
          !user ||
          typeof user !== 'string' ||
          !host ||
          typeof host !== 'string' ||
          !Number.isInteger(port) ||
          port < 1 ||
          port > 65535
        )
          return fail('frame')
        if (props.instance && (props.slotNumber !== slot || instances?.[slot] !== props.instance))
          return fail('slot')
      }
      receive(message)
    }
    ws.onclose = () => {
      if (socket === ws) fail('closed')
    }
    if (ws.readyState === WebSocket.OPEN) sendOpen()
    else if (ws.readyState === WebSocket.CONNECTING) ws.onopen = sendOpen
    else fail('connection')
  }
  function active() {
    return socket?.readyState === WebSocket.OPEN && current() ? socket : null
  }
  function control(type: 'inspect' | 'end', instance?: string) {
    const ws = active()
    if (!ws) return false
    ws.send(JSON.stringify({ type, instance }))
    return true
  }
  function resize({ cols, rows }: { cols: number; rows: number }) {
    if (ready.value) active()?.send(JSON.stringify({ type: 'resize', cols, rows }))
  }
  function write(bytes: Uint8Array) {
    const ws = active()
    if (!ready.value || !ws) return false
    if (ws.bufferedAmount + bytes.length > 1048576) return fail('capacity')
    for (let i = 0; i < bytes.length; i += 32768) ws.send(bytes.slice(i, i + 32768))
    return true
  }
  function close() {
    const ws = socket
    socket = null
    ready.value = false
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'close' }))
    ws?.close()
  }
  return { open, control, write, resize, close, token: (): object | null => socket }
}
