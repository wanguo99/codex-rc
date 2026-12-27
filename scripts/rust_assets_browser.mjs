// Only the stock public shell, on a fresh browser profile and a pinned test certificate.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const [url, pin] = process.argv.slice(2)
assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
const { port, origin } = new URL(url)
assert.ok(url === origin && Number(port) >= 1024 && port !== '7002')
assert.match(pin, /^[a-zA-Z0-9+/]{43}=$/)
const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const browser = await chromium.launch({
  args: [
    '--no-proxy-server',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
    '--ignore-certificate-errors-spki-list=' + pin,
  ],
})
try {
  const context = await browser.newContext()
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  await page.goto(origin + '/central/login')
  await page.locator('#login-name').waitFor()
  await page.waitForFunction(async () => {
    const root = await navigator.serviceWorker.getRegistration('/')
    return root?.active?.state === 'activated'
  })
  await page.evaluate(() => navigator.serviceWorker.register('/central/sw.js').then(() => true))
  await page.waitForFunction(async () => {
    const old = await navigator.serviceWorker.getRegistration('/central/')
    return old?.active?.scriptURL.endsWith('/central/sw.js') && old.active.state === 'activated'
  })
  const state = await page.evaluate(async () => {
    const workers = await navigator.serviceWorker.getRegistrations()
    for (const registration of workers) await registration.update()
    const keys = await Promise.all((await caches.keys()).map(async (key) => (await caches.open(key)).keys()))
    return {
      scripts: workers.map((r) => new URL(r.active.scriptURL).pathname).sort(),
      cached: keys.flat().map((r) => new URL(r.url).pathname),
    }
  })
  assert.deepEqual(state.scripts, ['/central/sw.js', '/sw.js'])
  for (const path of [
    '/',
    '/central/',
    '/manifest.webmanifest',
    '/icons/icon-192.png',
    '/icons/icon-512.png',
  ])
    assert.ok(state.cached.includes(path), path)
  assert.ok(state.cached.every((path) => !path.startsWith('/api/')))
  await context.setOffline(true)
  const offline = await page.goto(origin + '/central/login')
  assert.equal(offline.status(), 200)
  assert.ok(offline.fromServiceWorker())
  assert.match(await offline.text(), /data-codex-startup/)
  await context.close()
} finally {
  await browser.close()
}
