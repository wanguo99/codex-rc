import { onBeforeUnmount } from 'vue'

// A deployment can keep the product version unchanged. Compare Vite's entry
// fingerprint after transport recovery, never on each workbench event.
export function useAssetRefresh(blocked: () => boolean) {
  const entry = document.querySelector<HTMLScriptElement>('script[type="module"][src]')?.getAttribute('src')
  let timer: number | undefined
  let probe: AbortController | undefined

  function cancel() {
    clearTimeout(timer)
    probe?.abort()
    probe = undefined
  }
  onBeforeUnmount(cancel)

  function reloadWhenIdle() {
    if (
      document.hidden ||
      blocked() ||
      document.querySelector('dialog[open],[role="dialog"],:focus:is(input,textarea,[contenteditable])')
    ) {
      timer = window.setTimeout(reloadWhenIdle, 2000)
      return
    }
    location.reload()
  }

  return async () => {
    if (!entry?.startsWith('/assets/index-')) return
    cancel()
    const current = (probe = new AbortController())
    timer = window.setTimeout(() => current.abort(), 8000)
    try {
      const response = await fetch(location.pathname, {
        cache: 'no-store',
        credentials: 'omit',
        referrerPolicy: 'no-referrer',
        redirect: 'error',
        signal: current.signal,
      })
      if (!response.ok || !response.headers.get('content-type')?.includes('text/html')) return
      const html = await response.text()
      const next = html.match(/<script[^>]*type="module"[^>]*src="(\/assets\/index-[\w-]+\.js)"/)?.[1]
      if (probe === current && next && next !== entry && html.includes('data-codex-startup')) {
        clearTimeout(timer)
        timer = window.setTimeout(reloadWhenIdle, 2500)
      }
    } catch {
      // A failed public shell check must not disrupt a healthy workspace.
    }
  }
}
