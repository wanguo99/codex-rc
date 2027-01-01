// Passive listener for the repository's pinned Playwright. Keep the original driver's
// stdin/stdout protocol, routes and assertions intact, including the synthetic create 404.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { createConnection } from 'node:net'

const { chromium } = createRequire(new URL('../frontend/tests/browser-receipts.mjs', import.meta.url))(
  'playwright',
)
const writes = new Set(['appearance', 'session-order', 'settings', 'goal', 'messages', 'responses'])
const events = process.env.RC_PROBE_ORIGIN.replace('https:', 'wss:') + '/api/v2/events'
const connected = new Set()
let sequence = 0

// The driver owns browser creation. The Playwright context hook only subscribes
// to response events, without replacing launch, fetch or any browser methods.
chromium._instrumentation.addListener({
  runAfterCreateBrowserContext(context) {
    context.on('page', (page) => {
      page.on('websocket', (socket) => {
        if (socket.url() !== events) return
        socket.once('framereceived', ({ payload }) => {
          if (JSON.parse(payload).type === 'targets.changed') connected.add(context)
        })
      })
    })
    context.on('response', async (response) => {
      const method = response.request().method()
      const { origin, pathname } = new URL(response.url())
      if (method === 'GET' || !writes.has(pathname.split('/').at(-1))) return
      assert.equal(origin, process.env.RC_PROBE_ORIGIN)
      assert.notEqual(response.headers()['x-rc-stub'], 'true')
      const index = sequence++
      const body = await response.text()
      // No cookies, request headers, drafts or credentials leave the browser process.
      createConnection(process.env.RC_PROBE_SINK).end(
        JSON.stringify([index, method, pathname, response.status(), body]),
      )
    })
  },
})

process.on('exit', (code) => {
  if (code === 0) assert.equal(connected.size, 2, 'two authenticated workbench streams')
})
