// Run the unmodified workbench. Hold only real fixture traffic in this
// disposable tab, and synthesize one update signal without changing RC.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'
import { setTimeout as delay } from 'node:timers/promises'

let stage = 'startup'

function gates({ transcript, scope }) {
  const watch = (window.fixture = {
    streams: 0,
    reads: 0,
    responses: 0,
    snapshots: 0,
    holdRead: false,
    blocked: false,
    cancelled: false,
    mismatch: false,
  })
  const fetch = window.fetch.bind(window)
  window.fetch = async (resource, init) => {
    const response = await fetch(resource, init)
    if (new URL(response.url).pathname !== transcript) return response
    watch.reads++
    if (response.status !== 200) watch.mismatch = true
    if (watch.holdRead) {
      watch.holdRead = false
      watch.blocked = true
      // Hold the real response before consumption. Require a true abort from
      // the application's read controller before allowing the old read to end.
      await new Promise((_, reject) =>
        init.signal.addEventListener(
          'abort',
          () => {
            watch.cancelled = true
            reject(init.signal.reason)
          },
          { once: true },
        ),
      )
    }
    watch.responses++
    return response
  }
  window.WebSocket = class extends WebSocket {
    constructor(...args) {
      super(...args)
      watch.socket = this
      const generation = ++watch.streams
      this.addEventListener('message', (event) => {
        const frame = JSON.parse(event.data)
        if (frame.type === 'targets.changed' && generation === 2 && !watch.released) {
          event.stopImmediatePropagation()
          watch.map = event.data
          if (frame.targets[scope.target]?.epoch !== scope.epoch) watch.mismatch = true
        }
        if (frame.type === 'transcript.live') {
          if (
            frame.targetId !== scope.target ||
            frame.threadId !== scope.threadId ||
            frame.epoch !== scope.epoch
          )
            watch.mismatch = true
          if (generation === 1) {
            event.stopImmediatePropagation()
            watch.missing = true
          } else if (frame.reset) watch.snapshots++
        }
      })
    }
  }
}

async function exercise(browser, { url, password, scope }) {
  const origin = new URL(url)
  assert.equal(origin.origin, url)
  assert.equal(origin.protocol, 'https:')
  assert.equal(origin.hostname, '127.0.0.1')
  assert.ok(Number(origin.port) > 1023 && origin.port !== '7002')
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const target = '/api/v2/targets/' + encodeURIComponent(scope.target)
  const thread = target + '/threads/' + encodeURIComponent(scope.threadId)
  const transcript = thread + '/transcript'
  let blocked = false
  let logins = 0
  let requests = 0
  await context.route('**/*', (route) => {
    const req = route.request()
    const dest = new URL(req.url())
    if (dest.origin === url) {
      if (req.method() === 'GET') {
        if (dest.pathname.endsWith('/transcript')) {
          if (dest.pathname !== transcript || dest.searchParams.get('archived') !== 'false') blocked = true
          requests++
        }
        return route.continue()
      }
      if (req.method() === 'PATCH' && [thread + '/reading', target + '/preferences'].includes(dest.pathname))
        return route.continue()
      if (req.method() === 'POST' && dest.pathname === '/api/v2/auth/login' && ++logins === 1)
        return route.continue()
    }
    blocked = true
    return route.abort()
  })
  await context.routeWebSocket(
    (dest) => dest.href !== 'wss://' + origin.host + '/api/v2/events',
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  const page = await context.newPage()
  page.setDefaultTimeout(14000)
  await page.addInitScript(gates, { transcript, scope })
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  stage = 'selection'
  await page.locator('.thread-row').filter({ hasText: 'Live fixture' }).first().click()
  stage = 'initial missing snapshot'
  await page.waitForFunction(() => window.fixture.missing && window.fixture.responses === 1)
  await page.getByText('Fixture reply', { exact: true }).first().waitFor()
  stage = 'hidden interval'
  await page.evaluate(() => {
    // Deliver both lifecycle events. A hidden targets.changed can otherwise
    // put the workspace into foreground verification without the wakeup ping.
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await delay(11000)
  assert.equal(requests, 1)
  stage = 'visible history poll'
  await page.evaluate(() => {
    window.fixture.holdRead = true
    delete document.visibilityState
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await page.waitForFunction(() => window.fixture.blocked)
  assert.equal(requests, 2)
  stage = 'synthetic update cancels in-flight read'
  await page.evaluate(() => {
    const data = JSON.stringify({ type: 'service.updating', schemaVersion: 2 })
    window.fixture.socket.dispatchEvent(new MessageEvent('message', { data }))
  })
  await page.waitForFunction(() => window.fixture.cancelled, null, { timeout: 2000 })
  stage = 'replacement map required'
  await page.waitForFunction(() => !!window.fixture.map)
  await delay(350)
  assert.equal(requests, 2)
  stage = 'same epoch refill'
  await page.evaluate(() => {
    const watch = window.fixture
    watch.released = true
    watch.socket.dispatchEvent(new MessageEvent('message', { data: watch.map }))
  })
  await page.waitForFunction(() => window.fixture.responses === 2 && window.fixture.snapshots > 0, null, {
    timeout: 5500,
  })
  stage = 'settled live interval'
  await delay(11000)
  assert.equal(requests, 3)
  assert.ok(!blocked && logins === 1)
  assert.ok(await page.evaluate(() => !window.fixture.mismatch && window.fixture.streams === 2))
  await context.close()
}

async function run() {
  const input = await json(process.stdin)
  const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    await exercise(browser, input)
  } finally {
    await browser.close()
  }
}
run().catch(() => {
  process.stdout.write(stage)
  process.exitCode = 1
})
