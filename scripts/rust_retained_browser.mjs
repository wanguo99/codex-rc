// Stock Chromium on the private Rust listener. Only the pre-restart public shell can be overlaid.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { networkInterfaces } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'

const lines = createInterface({ input: process.stdin })
const input = lines[Symbol.asyncIterator]()
const { url, pin, password, directory, overlay, previous, current, lazy, currentLazy, revision } = JSON.parse(
  (await input.next()).value,
)
const { origin, port, host } = new URL(url)
assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
assert.ok(origin === url && Number(port) > 1023 && !['7002', '8001'].includes(port))
assert.ok(
  Object.values(networkInterfaces())
    .flat()
    .every((link) => link.internal),
)
assert.equal(directory, join(process.env.TMPDIR, 'before'))
assert.match(pin, /^[\w+/]{43}=$/)
const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const browser = await chromium.launch({
  args: [
    '--no-proxy-server',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
    '--ignore-certificate-errors-spki-list=' + pin,
  ],
})
const context = await browser.newContext({ serviceWorkers: 'allow', reducedMotion: 'reduce' })
context.setDefaultTimeout(12000)
const events = 'wss://' + host + '/api/v2/events'
const appearance = url + '/api/v2/appearance'
const hash = (bytes) => createHash('sha256').update(bytes).digest('hex')
const button = (root, name) => root.getByRole('button', { name, exact: true })
const menu = (page) => page.getByRole('dialog', { name: '系统设置', exact: true })
const theme = (page) => menu(page).getByLabel('主题', { exact: true })
const assets = Object.keys(lazy)
const allAssets = { ...lazy, ...currentLazy }
const requests = []
const network = []
const writes = []
let switched = false
let blocked = false
let stage = 'private browser'

async function checkpoint(step) {
  process.stdout.write(step + '\n')
  assert.equal((await input.next()).value, 'ready')
}

async function route(r) {
  const req = r.request()
  const target = new URL(req.url())
  if (target.origin === origin) {
    if (req.method() === 'GET') {
      const path = target.pathname
      const name = ['/', '/login'].includes(path) ? 'index.html' : path.slice(1)
      if (!switched && overlay.includes(name)) return r.fulfill({ path: join(directory, name) })
      return r.continue()
    }
    if (
      req.method() === 'POST' &&
      target.href === url + '/api/v2/auth/login' &&
      !switched &&
      !writes.length
    ) {
      writes.push('login')
      return r.continue()
    }
    if (req.method() === 'PUT' && target.href === appearance && switched && writes.length < 3) {
      writes.push('appearance')
      return r.continue()
    }
  }
  blocked = true
  return r.abort()
}

async function until(ready) {
  const deadline = performance.now() + 12000
  while (!(await ready())) {
    assert.ok(performance.now() < deadline, 'Browser observation timed out')
    await delay(15)
  }
}

async function snapshot(page) {
  const ws = await page.waitForEvent('websocket', (socket) => socket.url() === events)
  ws.on('socketerror', (error) =>
    console.error('WebSocket', String(error).match(/(?:ERR_[A-Z_]+|[45]\d\d)/)?.[0] ?? 'failed'),
  )
  const frame = await ws.waitForEvent(
    'framereceived',
    ({ payload }) => JSON.parse(payload).type === 'targets.changed',
  )
  const data = JSON.parse(frame.payload)
  assert.equal(data.schemaVersion, 2)
  assert.deepEqual(data.targets, {})
  return ws
}

async function shell(page, expected, response) {
  if (response) {
    assert.equal(response.status(), 200)
    assert.equal(hash(await response.body()), expected.sha256)
  }
  const state = await page.evaluate(() => ({
    marker: document.querySelector('meta[name="codex-rc-build"]')?.content ?? null,
    entry: document.querySelector('script[type=module][src]')?.getAttribute('src'),
  }))
  assert.deepEqual(state, { marker: expected.marker, entry: expected.entry })
}

async function appearanceResponse(page, method = 'GET') {
  const r = await page.waitForResponse((r) => r.url() === appearance && r.request().method() === method)
  assert.equal(r.status(), 200)
  assert.ok(!r.fromServiceWorker() && !('x-rc-stub' in r.headers()))
  return r
}

async function openSettings(page) {
  const [r] = await Promise.all([appearanceResponse(page), button(page, '系统设置').click()])
  await menu(page).getByRole('tab', { name: '外观', exact: true }).click()
  return r.json()
}

async function closeSettings(page) {
  await button(menu(page), '关闭设置').click()
  await menu(page).waitFor({ state: 'hidden' })
}

async function save(page, before) {
  const next = (await theme(page).inputValue()) === 'light' ? 'dark' : 'light'
  await theme(page).selectOption(next)
  const [r] = await Promise.all([appearanceResponse(page, 'PUT'), button(menu(page), '保存设置').click()])
  const submitted = r.request().postDataJSON()
  assert.equal(submitted.revision, before.revision)
  assert.equal(submitted.settings.theme, next)
  const saved = await r.json()
  assert.equal(saved.revision, before.revision + 1)
  for (const key of Object.keys(submitted.settings))
    assert.deepEqual(saved.settings[key], submitted.settings[key])
  await menu(page).getByRole('status').filter({ hasText: '已保存' }).waitFor()
  return saved
}

async function cached(page, names = assets) {
  return page.evaluate(async (paths) => {
    const keys = await Promise.all((await caches.keys()).map(async (key) => (await caches.open(key)).keys()))
    if (keys.flat().some((req) => new URL(req.url).pathname.startsWith('/api/'))) throw Error('Cached API')
    return Promise.all(paths.map(async (path) => Boolean(await caches.match(path))))
  }, names)
}

async function checkLazy(page, expected) {
  const names = Object.keys(expected)
  await until(async () => (await cached(page, names)).every(Boolean))
  for (const path of names) {
    const responses = network.filter((r) => r.url() === url + path)
    assert.equal(responses.length, 1)
    const [r] = responses
    assert.equal(r.status(), 200)
    assert.ok(!r.fromServiceWorker())
    assert.ok(['br', 'gzip'].includes(r.headers()['content-encoding']))
    assert.match(r.headers()['cache-control'], /immutable/)
    const [repeat] = await Promise.all([
      page.waitForResponse((r) => r.url() === url + path && r.fromServiceWorker()),
      page.evaluate(async (name) => {
        await (await fetch(name)).arrayBuffer()
      }, path),
    ])
    assert.equal(repeat.status(), 200)
    assert.equal(hash(await repeat.body()), expected[path])
  }
  assert.equal(network.length, names.length)
}

async function cachedShell(page, expected) {
  await until(async () => {
    const html = await page.evaluate(async () => (await caches.match('/'))?.text())
    return html && hash(html) === expected.sha256
  })
}

async function exercise() {
  // Chromium assigns an unknown address space to Playwright's synthetic prior
  // document. Bind its loopback access to this ephemeral origin inside network=none.
  await context.grantPermissions(['local-network-access'], { origin })
  context.on('weberror', () => {
    blocked = true
  })
  await context.route('**/*', route)
  await context.routeWebSocket(
    (target) => target.href !== events,
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  context.on('request', (req) => {
    if (Object.hasOwn(allAssets, new URL(req.url()).pathname)) requests.push(req)
  })
  context.on('response', (r) => {
    if (r.request().serviceWorker() && Object.hasOwn(allAssets, new URL(r.url()).pathname)) network.push(r)
  })
  const page = await context.newPage()
  await page.clock.install()
  await page.clock.pauseAt(new Date(Date.now() + 60000))
  stage = 'previous shell and real login'
  await shell(page, previous, await page.goto(url + '/login'))
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const [initial, first] = await Promise.all([
    appearanceResponse(page),
    snapshot(page),
    page.locator('button[type=submit]').click(),
  ])
  assert.equal((await initial.json()).revision, revision)
  await button(page, '系统设置').waitFor()
  await until(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller)))
  await cachedShell(page, previous)
  await page.evaluate(() => {
    window.previousTab = true
  })
  assert.deepEqual(await cached(page), [false, false])
  assert.equal(requests.length, 0)
  assert.ok(!first.isClosed())

  stage = 'Rust restart and WSS recovery'
  switched = true
  await checkpoint('switch')
  await until(() => first.isClosed())
  const [probe, second] = await Promise.all([
    page.waitForResponse(
      (r) => r.request().resourceType() === 'fetch' && [url + '/', url + '/login'].includes(r.url()),
    ),
    snapshot(page),
    page.clock.fastForward(2000),
  ])
  assert.equal(probe.status(), 200)
  assert.equal(probe.fromServiceWorker(), false)
  assert.equal(hash(await probe.body()), current.sha256)
  assert.equal(probe.headers()['cache-control'], 'no-store')
  await checkpoint('recovered')
  await page.clock.fastForward(400)
  await shell(page, previous)
  assert.equal(requests.length, 0)
  assert.deepEqual(await cached(page), [false, false])

  stage = 'first old-tab settings import'
  const imports = assets.map((path) =>
    page.waitForResponse((r) => r.url() === url + path && r.fromServiceWorker()),
  )
  const [before, ...loaded] = await Promise.all([openSettings(page), ...imports])
  assert.equal(before.revision, revision)
  for (const r of loaded) assert.equal(hash(await r.body()), lazy[new URL(r.url()).pathname])
  await checkLazy(page, lazy)
  await page.clock.fastForward(3000)
  assert.ok(await page.evaluate(() => window.previousTab))
  await shell(page, previous)
  assert.ok(!second.isClosed())

  stage = 'write and reread in previous tab'
  const saved = await save(page, before)
  await closeSettings(page)
  assert.deepEqual(await openSettings(page), saved)
  assert.equal(await theme(page).inputValue(), saved.settings.theme)
  await checkLazy(page, lazy)

  stage = 'current tab and second write'
  const fresh = await context.newPage()
  const [navigation, read] = await Promise.all([
    fresh.goto(url + '/'),
    appearanceResponse(fresh),
    snapshot(fresh),
  ])
  await shell(fresh, current, navigation)
  await checkpoint('two')
  await cachedShell(fresh, current)
  assert.deepEqual(await read.json(), saved)
  assert.deepEqual(await openSettings(fresh), saved)
  assert.equal(await theme(fresh).inputValue(), saved.settings.theme)
  await checkLazy(fresh, allAssets)
  const final = await save(fresh, saved)
  await closeSettings(fresh)
  await fresh.close()
  await checkpoint('single')

  stage = 'cross-tab read and idle reload'
  await page.bringToFront()
  await closeSettings(page)
  assert.deepEqual(await openSettings(page), final)
  assert.equal(await theme(page).inputValue(), final.settings.theme)
  assert.ok(await page.evaluate(() => window.previousTab))
  await checkLazy(page, allAssets)
  await closeSettings(page)
  const [reloaded, reread, third] = await Promise.all([
    page.waitForResponse((r) => r.request().isNavigationRequest()),
    appearanceResponse(page),
    snapshot(page),
    previous.entry !== current.entry ? page.clock.fastForward(3000) : page.reload(),
  ])
  // Playwright clears its socket map on navigation. Verify the new map here
  // and have the independent Rust diagnostics client check for leaked streams.
  assert.notEqual(third, second)
  assert.ok(!third.isClosed())
  await checkpoint('reload')
  stage = 'current shell and saved settings after reload'
  await shell(page, current, reloaded)
  await cachedShell(page, current)
  assert.ok(!(await page.evaluate(() => window.previousTab)))
  assert.deepEqual(await reread.json(), final)
  assert.deepEqual(await openSettings(page), final)
  assert.equal(await theme(page).inputValue(), final.settings.theme)
  await checkLazy(page, allAssets)
  assert.deepEqual(writes, ['login', 'appearance', 'appearance'])
  assert.equal(blocked, false)
  return {
    previous: previous.marker,
    current: current.marker,
    lazy: assets,
    currentLazy: Object.keys(currentLazy),
    workerFetches: network.length,
    writes: 2,
    revision: final.revision,
    theme: final.settings.theme,
  }
}

try {
  const result = await exercise()
  process.stdout.write(JSON.stringify(result) + '\n')
} catch (error) {
  const line = error.stack?.match(/rust_retained_browser\.mjs:(\d+)/)?.[1]
  console.error(
    'FAIL',
    stage,
    error.name,
    line,
    error.message?.match(/(?:[Cc]losed|[Tt]imeout|[Ww]eb[Ss]ocket|[Rr]esponse)/)?.[0],
    'lazy requests',
    requests.length,
    'worker fetches',
    network.length,
    'writes',
    writes.length,
    'blocked',
    blocked,
  )
  process.exitCode = 1
} finally {
  lines.close()
  await browser.close()
}
