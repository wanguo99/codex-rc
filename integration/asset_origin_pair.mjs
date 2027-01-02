// Load only the signed-out page. No console messages, URLs, request IDs or bodies are exported.
import { createHash } from 'node:crypto'
import { appendFileSync } from 'node:fs'
import { fixture, origin, pair } from './registry_fixture.mjs'
import { classify } from './asset_origin_classify.mjs'

const reasons = /net::(ERR_[A-Z0-9_]+)/
function reason(text) {
  return reasons.exec(text)?.[1] ?? 'other'
}
function location(url) {
  if (!url?.startsWith(origin + '/')) return ['other', null]
  const path = new URL(url).pathname
  if (path.startsWith('/assets/')) return ['asset', createHash('sha256').update(path).digest('hex')]
  if (path === '/favicon.ico') return ['favicon', null]
  if (path === '/api/v2/auth/session') return ['H027', null]
  if (path === '/api/v2/deployment') return ['H028', null]
  return [
    path === '/' ? 'page' : path.startsWith('/icons/') ? 'icon' : path.startsWith('/api/') ? 'api' : 'other',
    null,
  ]
}

async function sample(page, touch, mode, round) {
  const start = performance.now()
  const ms = () => Math.floor(performance.now() - start)
  const events = []
  const record = (what, url, ...fields) => events.push([ms(), what, ...location(url), ...fields])
  const cdp = await page.context().newCDPSession(page)
  const requests = new Map()
  let next = 0
  cdp.on('Network.requestWillBeSent', ({ requestId, request }) => {
    requests.set(requestId, [request.url, ++next])
  })
  cdp.on('Network.loadingFailed', ({ requestId, errorText, canceled }) => {
    const [url, n] = requests.get(requestId) ?? ['', 0]
    record('cdpFailed', url, n, reason(errorText), !!canceled)
  })
  cdp.on('Log.entryAdded', ({ entry }) => {
    if (entry.level !== 'error') return
    const [url, n] = requests.get(entry.networkRequestId) ?? [entry.url, 0]
    record('cdpError', url, n, reason(entry.text))
  })
  await cdp.send('Network.enable')
  await cdp.send('Log.enable')
  let writes = 0,
    assets = 0,
    ok = 0,
    completed = 0
  if (mode === 'direct') await page.context().unrouteAll({ behavior: 'wait' })
  page.on('request', (r) => {
    if (r.method() !== 'GET') writes++
    if (location(r.url())[0] === 'asset') assets++
  })
  page.on('requestfinished', (r) => {
    if (location(r.url())[0] === 'asset') completed++
  })
  page.on('requestfailed', (r) => record('failed', r.url(), reason(r.failure()?.errorText ?? '')))
  page.on('response', (r) => {
    const kind = location(r.url())[0]
    if (kind === 'asset' && r.status() === 200) ok++
    if (r.status() !== 200 || ['H027', 'H028', 'favicon'].includes(kind)) record('http', r.url(), r.status())
  })
  page.on('console', (m) => {
    if (m.type() === 'error') record('console', m.location().url, ...classify(m, origin), reason(m.text()))
  })
  page.on('pageerror', () => record('exception', ''))
  page.on('crash', () => record('crash', ''))
  page.on('websocket', () => record('socket', ''))
  page.on('framenavigated', (frame) => {
    if (frame === page.mainFrame()) record('document', frame.url())
  })
  let login = false,
    phase = 'load',
    aborted = 0
  try {
    await Promise.all([
      page.goto(origin),
      page.waitForResponse(origin + '/api/v2/auth/session'),
      page.waitForResponse(origin + '/api/v2/deployment'),
    ])
    phase = 'visible'
    await page.locator('#login-name').waitFor()
    login = await page.locator('#login-password').isVisible()
    phase = 'control'
    if (mode === 'control') {
      for (const code of ['favicon', 'aborted', 'connectionreset', 'internetdisconnected']) {
        const url = code === 'favicon' ? origin + '/favicon.ico' : origin + '/assets/boot.js?control=' + code
        if (code !== 'favicon')
          await page.route(
            url,
            (r) => {
              aborted++
              return r.abort(code)
            },
            { times: 1 },
          )
        record('control', url, code)
        await page.evaluate(async (u) => {
          try {
            await fetch(u)
          } catch (e) {
            if (!(e instanceof TypeError)) throw e
          }
        }, url)
      }
    }
    // Flush any pending protocol events before closing this context.
    await cdp.send('Runtime.evaluate', { expression: 'void 0' })
    phase = 'done'
  } finally {
    appendFileSync(
      '/r/asset.jsonl',
      JSON.stringify({ touch, mode, round, login, writes, assets, ok, completed, aborted, phase, events }) +
        '\n',
      { mode: 0o600 },
    )
  }
}

await pair(async () => {
  for (const [mode, count] of [
    ['fixture', 6],
    ['direct', 2],
    ['control', 1],
  ]) {
    for (let i = 1; i <= count; i++)
      for (const touch of [false, true]) {
        await fixture(touch, (page) => sample(page, touch, mode, i))
      }
  }
})
