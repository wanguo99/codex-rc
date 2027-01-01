import assert from 'node:assert/strict'
import test from 'node:test'
import { assertStartupLayout } from '../startup-layout.mjs'
import { fixtureDeployment } from '../fixture-deployment.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'

const marker = 'codex-rc.startup-retry'
const startup = (page) => page.locator('[data-codex-startup]')
const login = (page) => page.getByRole('heading', { name: '登录工作台', exact: true })

for (const [asset, issue] of [
  ['index', 'W01-028'],
  ['startApp', 'W01-029'],
]) {
  for (const fault of ['write', 'read', 'none']) {
    test(issue + ' boot ' + asset + ' marker ' + fault, () =>
      withWorkspaceFixture(async ({ page, origin }) => {
        page.setDefaultTimeout(7000)
        const address = origin + '/?keep=' + asset
        const entries = []
        const probes = []
        page.on('request', (req) => {
          if (req.isNavigationRequest() && req.url() === address) entries.push(performance.now())
          if (req.url() === origin + '/api/v2/auth/session') probes.push(req.method())
        })
        await page.addInitScript(
          ({ marker, fault }) => {
            const method = fault === 'read' ? 'getItem' : 'setItem'
            const original = Storage.prototype[method]
            Storage.prototype[method] = function (key, ...args) {
              if (fault !== 'none' && this === sessionStorage && key === marker)
                throw Error('restricted marker')
              return original.call(this, key, ...args)
            }
          },
          { marker, fault },
        )
        const block = (url) =>
          url.origin === origin &&
          url.pathname.startsWith('/assets/' + asset + '-') &&
          url.pathname.endsWith('.js')
        // W01-028/029 retain the historical retry when only the write is denied.
        // Limit the injected fault so the third load is always allowed.
        const stop = async (route) => {
          if (fault === 'write' && entries.length >= 3) return route.fallback()
          if (asset === 'startApp' && fault === 'none') {
            // A failed mount can already have removed the static shell (W01-013).
            await page.evaluate(() => document.querySelector('[data-codex-startup]')?.remove())
          }
          return route.abort()
        }
        await page.route(block, stop)
        await page.goto(address, { waitUntil: 'commit' })
        const shell = startup(page)
        const state = shell.getByRole('status')
        const link = shell.getByRole('link', { name: '重新加载', exact: true })
        const writable = fault === 'none'
        if (fault === 'write') {
          await state.filter({ hasText: '正在重试' }).waitFor()
          await login(page).waitFor()
          assert.equal(entries.length, 3)
          assert.ok(entries[1] - entries[0] >= 1400 && entries[2] - entries[1] >= 1400)
          assert.deepEqual(probes, ['GET'])
          assert.equal(await page.evaluate((key) => sessionStorage.getItem(key), marker), null)
          assert.equal(page.url(), origin + '/login?keep=' + asset)
          return
        }
        if (writable) {
          await state.filter({ hasText: '正在重试' }).waitFor()
          assert.equal(await page.evaluate((key) => sessionStorage.getItem(key), marker), '1')
        }
        const failure = asset === 'index' ? '工作台入口加载失败，请重新加载。' : '工作台资源未加载。'
        await state.filter({ hasText: failure }).waitFor({ timeout: 4300 })
        assert.equal(await state.textContent(), failure)
        assert.equal(await shell.locator('strong').textContent(), 'Codex RC')
        assert.equal(await link.getAttribute('href'), '')
        await link.focus()
        await page.waitForTimeout(1650)
        assert.deepEqual(probes, [])
        assert.equal(entries.length, writable ? 2 : 1)
        if (writable) assert.ok(entries[1] - entries[0] >= 1400)
        assert.equal(await link.evaluate((el) => document.activeElement === el), true)
        await page.unroute(block, stop)
        await page.keyboard.press('Enter')
        await login(page).waitFor()
        assert.equal(entries.length, writable ? 3 : 2)
        assert.equal(page.url(), origin + '/login?keep=' + asset)
        assert.deepEqual(probes, ['GET'])
        await page.evaluate(() =>
          document.querySelector('script[type=module]').dispatchEvent(new Event('error')),
        )
        assert.equal(await startup(page).count(), 0)
        assert.ok(await login(page).isVisible())
        if (fault !== 'read')
          assert.equal(await page.evaluate((key) => sessionStorage.getItem(key), marker), null)
      }),
    )
  }
}

test('W01-001 W01-006 W01-015..018 W01-021 W01-022 W01-030 offline shell waits for compatible deployment', () =>
  withWorkspaceFixture(async ({ page, origin }) => {
    page.setDefaultTimeout(8000)
    const attempts = []
    const sessions = []
    let n = 0
    const first = Promise.withResolvers()
    const last = Promise.withResolvers()
    await page.addInitScript(() => {
      window.startupOrder = []
      if (navigator.serviceWorker) {
        navigator.serviceWorker.register = (path) => {
          window.startupOrder.push(['worker', path])
          return Promise.reject(Error('synthetic registration unavailable'))
        }
      }
      const original = window.fetch
      window.fetch = function (url, options) {
        window.startupOrder.push([url, options?.credentials])
        return original.call(this, url, options)
      }
    })
    page.on('request', (req) => {
      if (req.url() === origin + '/api/v2/auth/session') sessions.push(req.method())
      if (/\/assets\/SessionWorkspace-.*\.js$/.test(req.url())) attempts.push('private')
      if (/\/assets\/RcApp-.*\.js$/.test(req.url())) attempts.push('public')
    })
    await page.route('**/api/v2/deployment', async (route) => {
      n++
      if (n === 1) {
        await first.promise
        return route.fulfill({ json: { ...fixtureDeployment(), mode: 'obsolete' } })
      }
      if (n === 2) return route.fulfill({ status: 503, body: 'synthetic offline' })
      await last.promise
      return route.fallback()
    })
    await page.goto(origin + '/?keep=fixture', { waitUntil: 'commit' })
    const shell = startup(page)
    const retry = shell.getByRole('link', { name: '重新加载' })
    const focused = () => retry.evaluate((el) => el === document.activeElement)
    try {
      await assertStartupLayout(page)
      assert.equal(await shell.getByRole('status').textContent(), '正在加载工作台…')
      assert.match(await page.locator('meta[name=viewport]').getAttribute('content'), /viewport-fit=cover/)
      assert.equal(await page.locator('link[rel=manifest]').getAttribute('href'), './manifest.webmanifest')
      assert.equal(
        await page.locator('link[rel=apple-touch-icon]').getAttribute('href'),
        '/icons/icon-192.png',
      )
      await retry.focus()
      first.resolve()
      await shell.getByText(/无法识别部署/).waitFor()
      assert.ok(await focused())
      await shell.getByText(/暂时无法连接 Codex RC，正在自动重连/).waitFor()
      assert.ok(await focused())
      assert.deepEqual(sessions, [])
      assert.deepEqual(attempts, ['public'])
      assert.equal(await login(page).count(), 0)
    } finally {
      first.resolve()
      last.resolve()
    }
    await login(page).waitFor()
    assert.equal(page.url(), origin + '/login?keep=fixture')
    assert.deepEqual(sessions, ['GET'])
    assert.deepEqual(attempts, ['public'])
    assert.equal(n, 3)
    const order = await page.evaluate(() => window.startupOrder)
    if (await page.evaluate(() => !!navigator.serviceWorker)) assert.deepEqual(order[0], ['worker', '/sw.js'])
    assert.deepEqual(
      order.filter(([path]) => path === '/api/v2/deployment').map((x) => x[1]),
      ['same-origin', 'same-origin', 'same-origin'],
    )
    assert.deepEqual(
      order.filter(([path]) => path.endsWith('?capabilities=browser-login')).map((x) => x[1]),
      ['omit', 'omit', 'omit'],
    )
  }))

test('W01-009 defer a parser-time module error until the recovery shell exists', () =>
  withWorkspaceFixture(async ({ page, origin }) => {
    await page.goto(origin)
    await login(page).waitFor()
    const observed = await page.evaluate(
      async ({ marker, origin }) => {
        const frame = document.createElement('iframe')
        document.body.append(frame)
        const child = frame.contentWindow
        const doc = child.document
        try {
          doc.open()
          doc.write('<!doctype html><html><head></head><body>')
          const boot = doc.createElement('script')
          boot.src = origin + '/assets/boot.js'
          const loaded = new Promise((resolve, reject) => {
            boot.onload = resolve
            boot.onerror = reject
          })
          doc.head.append(boot)
          await loaded
          sessionStorage.setItem(marker, '1')
          const entry = doc.createElement('script')
          entry.type = 'module'
          doc.head.append(entry)
          const phase = doc.readyState
          entry.dispatchEvent(new child.Event('error'))
          doc.write('<main data-codex-startup><p role="status">before</p></main>')
          const message = doc.querySelector('[role=status]')
          const before = message.textContent
          const ready = new Promise((resolve) =>
            doc.addEventListener('DOMContentLoaded', resolve, { once: true }),
          )
          doc.close()
          await ready
          return [phase, before, message.textContent]
        } finally {
          frame.remove()
          sessionStorage.removeItem(marker)
        }
      },
      { marker, origin },
    )
    assert.deepEqual(observed, ['loading', 'before', '工作台入口加载失败，请重新加载。'])
    assert.ok(await login(page).isVisible())
  }))

test('W01-019 deployment limits reach the editor without exchanging a message', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').click()
      const editor = page.getByLabel('会话消息输入', { exact: true })
      const send = page.locator('button.send')
      await editor.fill('12345')
      await page
        .getByText(/上限 4 字，已超出 1 字/)
        .first()
        .waitFor({ timeout: 4000 })
      assert.ok(await send.isDisabled())
      await editor.fill('1234')
      await page.locator('button.send:enabled').waitFor({ timeout: 4000 })
      assert.equal(await editor.inputValue(), '1234')
      assert.deepEqual(commandWrites, [])
    },
    { deployment: () => fixtureDeployment({ messageLimits: { messageChars: 4 } }) },
  ))

test('W01-023 W01-026 keyboard reload while identity is pending requests a fresh session', () =>
  withWorkspaceFixture(async ({ page, origin }) => {
    page.setDefaultTimeout(6000)
    await page.addInitScript(() => {
      const send = window.fetch
      window.fetch = function (url, ...rest) {
        if (url === '/api/v2/auth/session' && !sessionStorage.getItem('fixture.pending')) {
          sessionStorage.setItem('fixture.pending', '1')
          window.pendingIdentity = true
          return new Promise(() => {})
        }
        return send.call(this, url, ...rest)
      }
    })
    await page.goto(origin + '/?keep=on')
    await page.waitForFunction(() => window.pendingIdentity)
    await assertStartupLayout(page)
    assert.equal(await login(page).count(), 0)
    await startup(page).getByRole('link').focus()
    const session = page.waitForResponse(origin + '/api/v2/auth/session')
    await page.keyboard.press('Enter')
    assert.ok((await session).ok())
    await login(page).waitFor()
    assert.equal(page.url(), origin + '/login?keep=on')
  }))

test('W01-024 W01-027 keyboard reload while the private workspace chunk is pending', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    page.setDefaultTimeout(8000)
    let count = 0
    const release = Promise.withResolvers()
    await page.route(/\/assets\/SessionWorkspace-.*\.js$/, async (route) => {
      if (++count !== 1) return route.fallback()
      await release.promise
      await route.abort()
    })
    const requested = page.waitForRequest(/\/assets\/SessionWorkspace-.*\.js$/)
    const signIn = loginWorkspace(ctx)
    try {
      await requested
      await assertStartupLayout(page)
      assert.equal(await page.locator('.workspace').count(), 0)
      await startup(page).getByRole('link').focus()
      await Promise.all([
        page.waitForEvent('framenavigated', (f) => f === page.mainFrame()),
        page.keyboard.press('Enter'),
      ])
    } finally {
      release.resolve()
    }
    await signIn
    assert.equal(count, 2)
    assert.equal(await startup(page).count(), 0)
    assert.equal(await page.locator('.workspace').count(), 1)
    assert.deepEqual(ctx.commandWrites, [])
  }))
