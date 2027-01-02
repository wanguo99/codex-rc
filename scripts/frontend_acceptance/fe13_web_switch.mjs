// Called by fe13_web_switch.py only. No request routing or HTTP cache interception.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { createInterface } from 'node:readline'

const { chromium } = createRequire(join(process.argv[2], 'package.json'))('playwright')
const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
const next = async () => JSON.parse((await lines.next()).value)
const start = await next()
assert.ok(Number.isInteger(start.port) && start.port > 0 && start.port < 65536)
assert.match(start.pin, /^[A-Za-z0-9+/]{43}=$/)
const origin = 'https://127.0.0.1:' + start.port
const api = origin + '/api/v2/'
const env = { ...process.env }
for (const key of ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'])
  delete env[key]
env.NO_PROXY = env.no_proxy = '127.0.0.1,localhost,::1'
const browser = await chromium.launch({
  env,
  executablePath: process.env.PLAYWRIGHT_BROWSER_EXECUTABLE || process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
  args: ['--ignore-certificate-errors-spki-list=' + start.pin],
})
let stage = 'open'
let step = 0
try {
  const context = await browser.newContext({ serviceWorkers: 'allow' })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  const button = (root, name) => root.getByRole('button', { name, exact: true })
  const appearance = api + 'appearance'
  let auth, settings, first, last
  let errors = 0,
    foreign = 0,
    documents = 0,
    streams = 0
  const writes = []
  const frames = new Set()
  page.on('pageerror', () => errors++)
  page.on('request', (r) => {
    if (new URL(r.url()).origin !== origin) foreign++
    if (r.method() !== 'GET') writes.push([r.method(), r.url()])
  })
  page.on('response', (r) => {
    if (r.request().isNavigationRequest()) {
      documents++
      auth = undefined
      settings = undefined
    }
    if (r.url() === api + 'auth/session' && r.ok()) auth = r
    if (r.url() === appearance && r.ok() && r.request().method() === 'GET') settings = r
  })
  page.on('websocket', (ws) => {
    if (ws.url() !== 'wss://127.0.0.1:' + start.port + '/api/v2/events') foreign++
    const openedOn = documents
    ws.once('framereceived', () => {
      frames.add(openedOn)
      streams++
    })
  })
  await page.goto(origin)
  await page.locator('#login-name').fill('admin')
  await page.locator('#login-password').fill(start.password)
  const connected = page.waitForEvent('websocket').then((ws) => ws.waitForEvent('framereceived'))
  await Promise.all([connected, button(page, '登录').click()])
  await page.locator('.workspace').waitFor()
  await page.waitForFunction(() => navigator.serviceWorker?.controller?.state === 'activated')
  // Only the initial warm-up reload is explicit. Recovery must discover each later entry.
  await page.reload()
  for (; step < 3; step++) {
    const input = step === 0 ? start : await next()
    assert.equal(input.step, step)
    const { entry, shell, module } = input
    stage = 'entry'
    await page.locator('script[type=module][src="' + entry + '"]').waitFor({ state: 'attached' })
    await page.locator('.workspace').waitFor()
    stage = 'cache'
    await page.waitForFunction(
      async ({ entry, shell, module }) => {
        async function matches(path, hash) {
          const hit = await caches.match(path)
          if (!hit?.ok) return false
          const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', await hit.arrayBuffer()))
          return Array.from(bytes, (n) => n.toString(16).padStart(2, '0')).join('') === hash
        }
        return (await matches('/', shell)) && (await matches(entry, module))
      },
      { entry, shell, module },
    )
    const cached = await page.evaluate(async (previous) => {
      const keys = (
        await Promise.all((await caches.keys()).map(async (name) => (await caches.open(name)).keys()))
      ).flat()
      return {
        privateEntries: keys.filter((r) => new URL(r.url).pathname.startsWith('/api/')).length,
        previousCached: !!previous && !!(await caches.match(previous)),
        previousResourceSeen:
          !!previous && performance.getEntriesByName(location.origin + previous).length > 0,
        controlled: !!navigator.serviceWorker.controller,
      }
    }, last?.entry)
    assert.ok(cached.controlled && !cached.privateEntries && !cached.previousResourceSeen)
    assert.equal(cached.previousCached, step > 0)
    stage = 'identity'
    const identity = await auth.json()
    assert.ok(identity.authenticated && identity.user.id && identity.deviceId && identity.workspace.id)
    first ??= identity
    assert.ok(
      first.user.id === identity.user.id &&
        first.workspace.id === identity.workspace.id &&
        first.deviceId === identity.deviceId,
    )
    assert.equal(await settings.request().headerValue('x-rc-device'), identity.deviceId)
    stage = 'preferences'
    const current = await settings.json()
    assert.equal(current.revision, step)
    if (last) assert.deepEqual(current, last.view)
    await button(page, '系统设置').click()
    const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
    const theme = panel.getByLabel('主题', { exact: true })
    await theme.waitFor()
    if (step) {
      assert.equal(await theme.inputValue(), last.view.settings.theme)
      assert.equal(await panel.getByLabel('正文宽度百分比').inputValue(), '73')
      assert.equal(await page.locator('html').getAttribute('data-theme'), last.view.settings.theme)
    }
    if (step < 2) {
      stage = 'save'
      const color = step === 0 ? 'light' : 'dark'
      await theme.selectOption(color)
      if (step === 0) await panel.getByLabel('正文宽度百分比').fill('73')
      const reply = page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT')
      await button(panel, '保存设置').click()
      const response = await reply
      assert.ok(response.ok())
      const view = await response.json()
      assert.equal(view.revision, step + 1)
      assert.equal(view.settings.theme, color)
      assert.equal(view.settings.chatWidth, 73)
      if (last)
        assert.deepEqual(view.settings, {
          ...last.view.settings,
          theme: color,
        })
      last = { entry, view }
      await panel.getByText('已保存', { exact: true }).waitFor()
    }
    await button(panel, '关闭设置').click()
    await panel.waitFor({ state: 'detached' })
    stage = 'counts'
    assert.equal(documents, 2 + step)
    assert.equal(frames.size, documents)
    assert.equal(errors + foreign, 0)
    assert.deepEqual(
      writes,
      [
        ['POST', api + 'auth/login'],
        ['PUT', appearance],
        ['PUT', appearance],
      ].slice(0, step + 2),
    )
    console.log(
      JSON.stringify({
        step,
        ok: true,
        version: browser.version(),
        entry,
        documents,
        revision: current.revision,
        saved: step < 2,
        errors,
        foreign,
        streams,
        writes: writes.length,
        ...cached,
      }),
    )
  }
} catch (error) {
  console.log(
    JSON.stringify({
      step,
      stage,
      line: Number(error.stack?.match(/fe13_web_switch\.mjs:(\d+):/)?.[1] || 0),
    }),
  )
  process.exitCode = 1
} finally {
  await browser.close()
}
