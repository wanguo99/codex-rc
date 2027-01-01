// Observe stock browser frames against an empty synthetic account. Keep credentials on stdin.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'
import { setTimeout as delay } from 'node:timers/promises'

let stage = 'startup'

async function exercise(browser, { url, password }) {
  const origin = new URL(url)
  assert.equal(origin.origin, url)
  assert.equal(origin.protocol, 'https:')
  assert.equal(origin.hostname, '127.0.0.1')
  assert.ok(Number(origin.port) > 1023 && origin.port !== '7002')
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const login = url + '/api/v2/auth/login'
  let blocked = false
  let writes = 0
  await context.route('**/*', (route) => {
    const req = route.request()
    if (new URL(req.url()).origin === url) {
      if (req.method() === 'GET') return route.continue()
      if (req.method() === 'POST' && req.url() === login && ++writes === 1) return route.continue()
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
  page.setDefaultTimeout(12000)
  let streams = 0
  let ready = false
  let probes = 0
  let answers = 0
  const reports = []
  page.on('websocket', (socket) => {
    streams++
    socket.on('framesent', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'workbench.visibility') {
        assert.deepEqual(Object.keys(frame).sort(), ['type', 'visible'])
        reports.push([frame.visible, performance.now()])
      }
      if (frame.type === 'workbench.ping') probes = frame.sequence
    })
    socket.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'targets.changed') ready = true
      if (frame.type === 'workbench.pong') answers = frame.sequence
    })
  })
  async function until(done, seconds = 8) {
    const deadline = performance.now() + seconds * 1000
    while (!done()) {
      assert.ok(performance.now() < deadline)
      await delay(40)
    }
  }
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  await until(() => ready && reports.length >= 1)
  stage = 'visible renewal'
  await until(() => reports.length >= 2, 28)
  assert.deepEqual(
    reports.map(([v]) => v),
    [true, true],
  )
  assert.ok(reports[1][1] - reports[0][1] >= 19000)
  stage = 'hidden page'
  // Only page lifecycle inputs are simulated. No network responses, native
  // events, clocks, timers or WebSocket implementation are substituted.
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await until(() => reports.length >= 3)
  await delay(21000)
  assert.deepEqual(
    reports.map(([v]) => v),
    [true, true, false],
  )
  stage = 'foreground probe'
  await page.evaluate(() => {
    delete document.visibilityState
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await until(() => reports.length >= 4 && probes > 0 && probes === answers)
  const before = probes
  stage = 'page cache'
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true })))
  await until(() => reports.length >= 5)
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })))
  await until(() => reports.length >= 6 && probes > before && probes === answers)
  assert.deepEqual(
    reports.map(([v]) => v),
    [true, true, false, true, false, true],
  )
  assert.ok(!blocked && streams === 1 && writes === 1)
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
