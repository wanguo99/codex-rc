import { onBeforeUnmount } from 'vue'
import type { RecoveryPort } from '../../ports/recovery'

// A deployment can keep the product version unchanged. Compare Vite's entry
// fingerprint after transport recovery, never on each workbench event.
export function useAssetRefresh(
  blocked: () => boolean,
  port: Pick<RecoveryPort, 'readEntry' | 'hasPendingWrites'>,
) {
  const entry = document.querySelector<HTMLScriptElement>('script[type="module"][src]')?.getAttribute('src')
  let timer: number | undefined
  let probe: AbortController | undefined

  function cancel() {
    clearTimeout(timer)
    probe?.abort()
    probe = undefined
  }
  let disposed = false
  onBeforeUnmount(() => {
    disposed = true
    cancel()
  })

  function reloadWhenIdle() {
    if (disposed) return
    if (
      document.hidden ||
      blocked() ||
      port.hasPendingWrites() ||
      document.querySelector('dialog[open],[role="dialog"],:focus:is(input,textarea,[contenteditable])')
    ) {
      timer = window.setTimeout(reloadWhenIdle, 2000)
      return
    }
    location.reload()
  }

  return async () => {
    if (disposed || !entry?.startsWith('/assets/index-')) return
    cancel()
    const current = (probe = new AbortController())
    timer = window.setTimeout(() => current.abort(), 8000)
    try {
      const next = await port.readEntry(current.signal)
      if (probe !== current || current.signal.aborted) return
      clearTimeout(timer)
      if (next && next !== entry) timer = window.setTimeout(reloadWhenIdle, 2500)
    } catch {
      if (probe === current) clearTimeout(timer)
      // A failed public shell check must not disrupt a healthy workspace.
    }
  }
}
