import type { SessionRef } from '../../domain/scope'
import { terminalSocket } from './socket'

/** One read-only request. Never switch an inspection to an interactive open. */
export function inspectTerminal(
  scope: SessionRef,
  device: string,
  signal: AbortSignal,
  current: () => boolean,
) {
  return new Promise<unknown>((resolve, reject) => {
    signal.throwIfAborted()
    if (!current()) return resolve(null)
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
      if (!current()) return finish()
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
