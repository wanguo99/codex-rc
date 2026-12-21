export const controlOnlyMessage = '此连接仅支持 Codex，无法打开 SSH 终端。'

export function terminalSocket(device: string) {
  return new WebSocket(
    (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/api/v2/terminal',
    ['codex-rc-terminal-v1', 'device.' + device],
  )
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
