// Supplement the original ranks-reads checks. Release no identifiers, frame bodies or URLs.
import { writeFileSync } from 'node:fs'

export async function watch(page, original, args, control) {
  const messages = []
  const history = []
  const targets = []
  const replies = []
  const log = (kind, value) => history.push([kind, value])
  let writes = 0
  let release
  const held = new Promise((resolve) => { release = resolve })
  const pages = new Map()
  if (control) {
    // Compare a second history response arriving after the selected forced readback.
    // Keep the real service, payloads, deadlines and all existing checks.
    await page.route(/\/api\/v2\/targets\/[^/]+\/threads(?:\?|$)/, async (route) => {
      const q = route.request()
      if (q.method() !== 'GET') return route.fallback()
      const id = new URL(q.url()).pathname
      pages.set(id, (pages.get(id) ?? 0) + 1)
      if (pages.get(id) !== 2) return route.fallback()
      const response = await route.fetch({ maxRedirects: 0 })
      log('held', writes)
      await held
      log('release', writes)
      await route.fulfill({ response })
    })
  }
  await page.addInitScript(() => {
    const calls = window.__rankProbe = []
    const fetch = window.fetch
    window.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowDown' && event.isTrusted) calls.push(['key'])
    }, true)
    window.fetch = function (resource, options) {
      const url = new URL(resource instanceof Request ? resource.url : resource, location.href)
      if (url.origin === location.origin) {
        const method = options?.method ?? resource.method ?? 'GET'
        if (url.pathname === '/api/v2/session-order' && method === 'PATCH') calls.push(['write'])
        const id = url.pathname.match(/^\/api\/v2\/targets\/([^/]+)\/preferences$/)
        if (id && method === 'GET') {
          const locations = [...new Error().stack.matchAll(
            /\/assets\/(sessionPreferences|SessionWorkspace)-[A-Za-z0-9_-]+\.js:(\d+):(\d+)/g,
          )].map(([, file, line, column]) => [file, Number(line), Number(column)])
          calls.push(['read', decodeURIComponent(id[1]), locations])
        }
      }
      return fetch.apply(this, arguments)
    }
  })
  page.on('websocket', (socket) => socket.on('framereceived', ({ payload }) => {
    const value = JSON.parse(payload)
    messages.push(value.type === 'targets.changed' ? value.targets : null)
    log('message', messages.length)
  }))
  page.on('request', (q) => {
    if (q.method() === 'PATCH' && q.url().endsWith('/session-order')) log('write', ++writes)
    if (q.method() === 'GET' && q.url().endsWith('/preferences')) {
      const id = decodeURIComponent(new URL(q.url()).pathname.split('/').at(-2))
      replies.push({ id, q })
      log('read', replies.length)
    }
  })
  page.on('requestfinished', (q) => {
    if (q.method() === 'GET' && q.url().endsWith('/preferences')) {
      const n = replies.findIndex((item) => q === item.q) + 1
      log('finished', n)
      if (control && writes === (process.env.PLAYWRIGHT_BROWSER === 'chromium' ? 2 : 1)) release()
    }
  })
  const note = (beta, alpha) => targets.push(beta, alpha)
  try {
    await original(page, ...args, note)
  } finally {
    release()
    const calls = await page.evaluate((targets) =>
      window.__rankProbe.map(([kind, id, stack]) =>
        kind === 'read' ? [kind, targets.indexOf(id), stack] : [kind]), targets)
    const markers = messages.map((marker) =>
      marker && targets.map((id) => marker[id]?.preferencesRevision ?? null))
    const reads = await Promise.all(replies.map(async ({ id, q }) => {
      const response = await q.response()
      const revision = response?.ok() ? (await response.json()).revision : null
      return [targets.indexOf(id), revision]
    }))
    writeFileSync(process.env.RC_TRACE_PATH + '.origin',
      JSON.stringify({ control, calls, markers, history, reads }), { flag: 'wx', mode: 0o600 })
  }
}
