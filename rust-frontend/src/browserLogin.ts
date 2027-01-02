// Only an invalidation hint crosses tabs. The service authenticates every read.
const channelName = 'codex-rc.login'
export const replacedEvent = 'rc-login-replaced'
export function notifyLoginChange() {
  if (typeof BroadcastChannel !== 'undefined') {
    const channel = new BroadcastChannel(channelName)
    channel.postMessage('check')
    channel.close()
  } else {
    try {
      localStorage.setItem(channelName, crypto.randomUUID())
    } catch {
      /* Recheck on foreground. */
    }
  }
}
export function watchLoginChange(check: () => void, signal: AbortSignal) {
  if (typeof BroadcastChannel !== 'undefined') {
    const channel = new BroadcastChannel(channelName)
    channel.onmessage = check
    signal.addEventListener('abort', () => channel.close(), { once: true })
  } else
    window.addEventListener(
      'storage',
      (e) => {
        if (e.key === channelName) check()
      },
      { signal },
    )
}
export function rememberDevice(device: string | null) {
  if (device && history.state?.rcDevice === device) return
  const state = { ...history.state }
  if (device) state.rcDevice = device
  else delete state.rcDevice
  history.replaceState(state, '')
}
export function detectReplacement(device: string | undefined) {
  if (device && history.state?.rcDevice && history.state.rcDevice !== device) {
    window.dispatchEvent(new Event(replacedEvent))
    throw new Error('登录身份已变化。')
  }
  rememberDevice(device ?? null)
}
