import type { SessionRef } from '../../domain/scope'
import type { TerminalPort } from '../../ports/terminal'

function terminalSocket(device: string) {
  return new WebSocket(
    (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/api/v2/terminal',
    ['codex-rc-terminal-v1', 'device.' + device],
  )
}

/** One read-only request. Never switch an inspection to an interactive open. */
export function inspectTerminal(scope: SessionRef, device: string, signal: AbortSignal) {
  return new Promise<unknown>((resolve, reject) => {
    signal.throwIfAborted()
    const ws = terminalSocket(device)
    const timeout = window.setTimeout(() => finish(), 16000)
    let done = false
    const cancel = () => finish()
    function finish(rows?: unknown, code = 'probe') {
      if (done) return
      done = true
      signal.removeEventListener('abort', cancel)
      clearTimeout(timeout)
      ws.close()
      if (Array.isArray(rows)) resolve(rows)
      else reject(new Error(code))
    }
    signal.addEventListener('abort', cancel, { once: true })
    ws.onopen = () => {
      if (done) return
      const { target, threadId, epoch } = scope
      ws.send(
        JSON.stringify({ type: 'inspect', targetId: target, threadId, epoch, pageId: crypto.randomUUID() }),
      )
    }
    ws.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data)
        if (message.type === 'inventory') finish(message.slots)
        else finish(undefined, message.code)
      } catch {
        finish()
      }
    }
    ws.onclose = cancel
  })
}

// Only negotiate WSS while xterm loads. The mounted window alone can request a PTY.
export function prepareTerminal(device: string) {
  let pending: WebSocket | undefined = terminalSocket(device)
  function cancel() {
    clearTimeout(timer)
    pending?.close()
    pending = undefined
  }
  // Release an unused handshake before the server's 15s first-frame deadline.
  const timer = window.setTimeout(cancel, 10000)
  return {
    cancel,
    take() {
      clearTimeout(timer)
      const ws = pending ?? terminalSocket(device)
      pending = undefined
      return ws
    },
  }
}

export const terminalPort: TerminalPort = {
  prepare: prepareTerminal,
  inspect: inspectTerminal,
  connect: terminalSocket,
}
