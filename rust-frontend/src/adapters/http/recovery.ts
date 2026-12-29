import type { RecoveryPort } from '../../ports/recovery'
import {
  hasPendingWrites,
  confirmReadConnection,
  READ_CONNECTION_LOST,
  READ_CONNECTION_RESTORED,
} from './client'

export const recoveryPort: RecoveryPort = {
  hasPendingWrites,
  confirmReadConnection,
  observeReads(signal, lost, restored) {
    window.addEventListener(READ_CONNECTION_LOST, lost, { signal })
    window.addEventListener(READ_CONNECTION_RESTORED, restored, { signal })
  },
  async readEntry(signal) {
    const response = await fetch(location.pathname, {
      cache: 'no-store',
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
      redirect: 'error',
      signal,
    })
    if (!response.ok || !response.headers.get('content-type')?.includes('text/html')) return
    const html = await response.text()
    if (!html.includes('data-codex-startup')) return
    return html.match(/<script[^>]*type="module"[^>]*src="(\/assets\/index-[\w-]+\.js)"/)?.[1]
  },
}
