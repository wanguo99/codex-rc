// Exercise two workspaces in the same browser context, with only synthetic data.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { preview } from 'vite'
import { fixtureDeployment } from './fixture-deployment.mjs'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'
import { assertStartupLayout } from './startup-layout.mjs'

const server = await preview({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  preview: {
    host: '127.0.0.1',
    port: 0,
    headers: { 'Content-Security-Policy': "script-src 'self'; style-src 'self' 'unsafe-inline'" },
  },
  logLevel: 'silent',
})
let browser
try {
  browser = await launchFixtureBrowser()
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  const context = await browser.newContext({ serviceWorkers: 'block' })
  const html = await (await context.request.get(origin)).text()
  const modulePath = html.match(/<script\b[^>]*\btype="module"[^>]*\bsrc="([^"]+)"/)?.[1]
  assert.ok(modulePath, 'Expected one module entry in the built shell')
  const entryPattern = new URL(modulePath, origin).href
  const workspaceScripts = new Set()
  let name = 'fixture-restored'
  let deploymentUnavailable = false
  let expectPersistence = false,
    offline = false,
    rememberDays = 30
  let pauseIdentity, identityPaused, legacy
  const sockets = new Set()
  const preferences = new Map()
  await context.route('**/api/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const suffix = url.pathname.slice('/api/v2/'.length)
    assert.ok(!suffix.startsWith('tabs/'))
    if (suffix === 'deployment')
      return deploymentUnavailable
        ? route.fulfill({ status: 502 })
        : route.fulfill({ json: fixtureDeployment() })
    if (suffix === 'auth/session' && url.searchParams.has('capabilities'))
      return route.fulfill({ json: { authenticated: false, sharedLogin: true } })
    const device = 'device-' + name
    if (suffix === 'auth/session') {
      if (offline) return route.fulfill({ status: 503 })
      if (pauseIdentity) {
        identityPaused()
        await pauseIdentity.until
      }
      return route.fulfill({
        json: name
          ? {
              authenticated: true,
              deviceId: device,
              user: { id: name, username: name, platformRole: 'user' },
              workspace: { id: name + '-workspace', label: name },
            }
          : { authenticated: false, loginVersion: 'initial', rememberDays },
      })
    }
    if (suffix === 'auth/login') {
      assert.equal(request.headers()['x-rc-login'], 'initial')
      const body = request.postDataJSON()
      assert.equal(body.remember, expectPersistence)
      if (body.password !== 'fixture-password')
        return route.fulfill({ status: 401, json: { detail: '用户名或密码不正确。' } })
      assert.ok(!name)
      name = body.username
      return route.fulfill({ json: { authenticated: true } })
    }
    if (!name || request.headers()['x-rc-device'] !== device)
      return route.fulfill({ status: 401, json: { detail: 'expired' } })
    if (suffix === 'auth/logout') {
      name = null
      return route.fulfill({ json: { authenticated: false } })
    }
    if (suffix === 'targets') return route.fulfill({ json: { items: [] } })
    if (suffix === 'appearance') {
      const current = preferences.get(name) ?? { revision: 0, settings: null }
      if (request.method() === 'PUT') {
        const body = request.postDataJSON()
        assert.equal(body.revision, current.revision)
        current.revision++
        current.settings = body.settings
        preferences.set(name, current)
      }
      return route.fulfill({ json: current })
    }
    if (suffix === 'prompts') return route.fulfill({ json: { revision: 0, items: [] } })
    return route.fulfill({ status: 404, json: {} })
  })
  await context.routeWebSocket('**/events', (ws) => {
    const path = new URL(ws.url()).pathname
    assert.equal(path, '/api/v2/events')
    sockets.add(ws)
    ws.send(JSON.stringify({ schemaVersion: 2, type: 'targets.changed', targets: {} }))
  })
  async function login(page, name, silentAutofill = false) {
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    const loaded = () =>
      page.evaluate(
        (scripts) =>
          performance.getEntriesByType('resource').filter((entry) => scripts.includes(entry.name)).length,
        [...workspaceScripts],
      )
    assert.equal(await loaded(), 0, 'Login must not load private workspace scripts')
    assert.equal(await page.locator('form').getAttribute('method'), 'post')
    await page.getByLabel('用户名').fill(name)
    await page.getByLabel('密码', { exact: true }).fill('fixture-password')
    if (silentAutofill) {
      // Password managers can replace both visible field values without an input
      // event. The previously typed reactive values must not be submitted.
      await page.getByLabel('用户名').fill('stale-fixture-user')
      await page.getByLabel('密码', { exact: true }).fill('stale-fixture-password')
      await page.getByLabel('用户名').evaluate((field, value) => (field.value = value), name)
      await page.getByLabel('密码', { exact: true }).evaluate((field) => (field.value = 'fixture-password'))
    }
    await page.getByRole('button', { name: '登录', exact: true }).click()
    if (silentAutofill)
      await page.getByLabel('密码', { exact: true }).waitFor({ state: 'detached', timeout: 5000 })
    await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
    assert.ok(await loaded(), 'The session workspace loads after authentication')
    await page.waitForFunction((value) => document.title === value + ' · Codex RC', name)
  }
  // A valid tab can refresh with its own login.
  legacy = await context.newPage()
  // Keep each normal startup phase visible on a phone. The three elements
  // must occupy the same coordinates before any app CSS, during identity
  // restore, and while the authenticated workspace module is being loaded.
  const originalViewport = legacy.viewportSize()
  await legacy.setViewportSize({ width: 390, height: 844 })
  // WebKit may preload the public HTML entry again after authentication.
  // Only that known entry is public here. Keep holding every other script.
  const workspacePattern = (u) => u.href !== entryPattern && u.origin === origin && u.pathname.endsWith('.js')
  let releaseEntry, releaseIdentity, releaseWorkspace
  const entryGate = new Promise((resolve) => (releaseEntry = resolve))
  const workspaceGate = new Promise((resolve) => (releaseWorkspace = resolve))
  const holdEntry = async (route) => {
    await entryGate
    await route.continue()
  }
  const holdWorkspace = async (route) => {
    workspaceScripts.add(route.request().url())
    await workspaceGate
    await route.continue()
  }
  pauseIdentity = { slot: 'startup', until: new Promise((resolve) => (releaseIdentity = resolve)) }
  const identityStarted = new Promise((resolve) => (identityPaused = resolve))
  await legacy.route(entryPattern, holdEntry)
  let appStylesheet
  try {
    await Promise.all([legacy.waitForRequest(entryPattern), legacy.goto(origin, { waitUntil: 'commit' })])
    const initialLayout = await assertStartupLayout(legacy)
    const identityRequested = legacy.waitForRequest(
      (request) =>
        new URL(request.url()).pathname.endsWith('/auth/session') &&
        !new URL(request.url()).searchParams.has('capabilities'),
    )
    releaseEntry()
    await Promise.all([identityStarted, identityRequested])
    assert.deepEqual(await assertStartupLayout(legacy), initialLayout)
    appStylesheet = await legacy
      .locator('link[rel="stylesheet"]')
      .first()
      .evaluate((el) => el.href)
    await legacy.route(workspacePattern, holdWorkspace)
    const workspaceRequested = legacy.waitForRequest((request) => workspacePattern(new URL(request.url())))
    releaseIdentity()
    await workspaceRequested
    await legacy.waitForFunction(() => document.title === 'fixture-restored · Codex RC')
    assert.deepEqual(await assertStartupLayout(legacy), initialLayout)
  } finally {
    releaseEntry()
    releaseIdentity()
    releaseWorkspace()
    pauseIdentity = undefined
    await legacy.unroute(entryPattern, holdEntry)
    await legacy.unroute(workspacePattern, holdWorkspace)
  }
  assert.ok(workspaceScripts.size, 'Expected a separate authenticated workspace')
  await legacy.setViewportSize(originalViewport)
  await legacy.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
  await legacy.waitForFunction(() => document.title === 'fixture-restored · Codex RC')

  assert.ok(!new URL(legacy.url()).searchParams.has('account-slot'))
  await legacy.reload()
  await legacy.waitForFunction(() => document.title === 'fixture-restored · Codex RC')
  async function logout(page) {
    await page.getByRole('button', { name: /用户账户菜单$/ }).click()
    await page.getByRole('menuitem', { name: '退出登录' }).click()
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
  }
  await logout(legacy)
  await legacy.close()
  const first = await context.newPage()
  await first.goto(origin)
  await first.waitForURL(origin + '/login')
  await first.reload()
  const password = first.locator('#login-password')
  await password.fill('manual')
  await first.getByRole('button', { name: '显示密码' }).click()
  assert.equal(await password.getAttribute('type'), 'text')
  await first.getByRole('button', { name: '隐藏密码' }).click()
  assert.equal(await password.getAttribute('type'), 'password')
  assert.equal(await password.inputValue(), 'manual')
  await first.getByLabel('用户名').fill('fixture-alice')
  await first.getByLabel('密码', { exact: true }).fill('wrong-fixture-password')
  await first.getByRole('button', { name: '登录', exact: true }).click()
  await first.getByText('用户名或密码不正确。', { exact: true }).waitFor()
  assert.equal(await first.getByRole('button', { name: '登录', exact: true }).isEnabled(), true)
  assert.equal(await first.locator('#login-password').inputValue(), 'wrong-fixture-password')
  assert.equal(new URL(first.url()).pathname, '/login')
  await first.getByLabel(/保持登录 30 天/).check()
  expectPersistence = true
  await login(first, 'fixture-alice')
  expectPersistence = false
  assert.equal(new URL(first.url()).pathname, '/')

  offline = true
  await first.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await first.getByText('暂时无法核验登录').waitFor()
  assert.equal(await first.locator('.workspace').isVisible(), false)
  await first.getByRole('button', { name: '重新连接', exact: true }).click({ trial: true })
  offline = false
  await first.evaluate(() => window.dispatchEvent(new Event('online')))
  await first.locator('.workspace').waitFor()
  await first.reload()
  await first.locator('.workspace').waitFor()
  const peer = await context.newPage()
  await peer.goto(origin + '/?account-slot=' + 'b'.repeat(32))
  await peer.waitForFunction(() => document.title === 'fixture-alice · Codex RC')
  assert.ok(!peer.url().includes('account-slot'))
  await peer.reload()
  await peer.waitForFunction(() => document.title === 'fixture-alice · Codex RC')
  await logout(peer)
  await first.getByRole('heading', { name: '登录工作台' }).waitFor()
  await peer.close()
  rememberDays = 0
  const second = await context.newPage()
  // An existing login bookmark opens the same workspace and is canonicalized.
  await second.goto(origin + '/central/login')
  await second.waitForURL(origin + '/login')
  assert.equal(await second.getByLabel(/保持登录/).count(), 0)
  rememberDays = 30
  await login(second, 'fixture-bob', true)
  assert.equal(new URL(second.url()).pathname, '/')

  await logout(second)
  await second.close()
  const chooser = await context.newPage()
  await chooser.setViewportSize({ width: 375, height: 720 })
  await chooser.goto(origin)
  const toggle = chooser.getByRole('button', { name: '已记住的账号' })
  const secret = chooser.getByLabel('密码', { exact: true })
  const username = chooser.getByLabel('用户名', { exact: true })
  for (const width of [1280, 375]) {
    await chooser.setViewportSize({ width, height: 720 })
    await username.fill('fixture-alice')
    await username.press('Tab')
    assert.ok(await secret.evaluate((el) => el === document.activeElement))
    await secret.press('Shift+Tab')
    assert.ok(await username.evaluate((el) => el === document.activeElement))
  }
  assert.equal(await toggle.count(), 0)
  assert.equal(await username.getAttribute('autocomplete'), 'username')
  assert.equal(await secret.getAttribute('autocomplete'), 'current-password')
  assert.equal(await chooser.evaluate(() => localStorage.getItem('codex-rc.login-names')), null)
  await chooser.close()

  await first.reload()
  await login(first, 'fixture-alice')
  const theme = (page) => page.getByRole('combobox', { name: '界面模式', exact: true })
  async function chooseTheme(preference) {
    const [response] = await Promise.all([
      first.waitForResponse(
        (r) => r.url() === origin + '/api/v2/appearance' && r.request().method() === 'PUT',
      ),
      theme(first).selectOption(preference),
    ])
    assert.equal(response.status(), 200)
    assert.equal(response.request().postDataJSON().settings.theme, preference)
    assert.equal((await response.json()).settings.theme, preference)
    // The default dark palette may already match before the save is applied.
    await first.waitForFunction((value) => history.state?.codexRcThemePreference === value, preference)
    assert.equal(await theme(first).inputValue(), preference)
  }
  async function assertPalette(preference, media, expected) {
    await assertTheme(first, expected)
    const snapshot = await first.evaluate(() => ({
      preference: history.state.codexRcThemePreference,
      media: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light',
      root: document.documentElement.dataset.theme,
      scheme: document.querySelector('meta[name="color-scheme"]').content,
      tint: document.querySelector('meta[name="theme-color"]').content,
    }))
    assert.deepEqual(snapshot, {
      preference,
      media,
      root: expected,
      scheme: expected,
      tint: expected === 'light' ? '#f5fbff' : '#030a11',
    })
  }
  const assertTheme = async (page, expected) => {
    await page.waitForFunction((value) => document.documentElement.dataset.theme === value, expected)
    assert.equal(await page.locator('meta[name="color-scheme"]').getAttribute('content'), expected)
    assert.equal(
      await page.locator('meta[name="theme-color"]').getAttribute('content'),
      expected === 'light' ? '#f5fbff' : '#030a11',
    )
  }
  async function assertStartupCanvas(page, expected) {
    const canvas = await page.evaluate(() => ({
      theme: document.documentElement.dataset.theme,
      tint: document.querySelector('meta[name="theme-color"]').content,
      scheme: document.querySelector('meta[name="color-scheme"]').content,
      inlinePalette: !!document.querySelector('style#document-palette')?.sheet,
      backgrounds: [document.documentElement, document.body].map(
        (node) => getComputedStyle(node).backgroundColor,
      ),
    }))
    const light = expected === 'light'
    assert.deepEqual(canvas, {
      theme: expected,
      tint: light ? '#f5fbff' : '#030a11',
      scheme: expected,
      inlinePalette: true,
      backgrounds: Array(2).fill(light ? 'rgb(245, 251, 255)' : 'rgb(3, 10, 17)'),
    })
  }
  async function assertStartupTheme(page, expected, url) {
    const entry = entryPattern
    let resume
    const delayed = new Promise((resolve) => (resume = resolve))
    const delayEntry = async (route) => {
      await delayed
      await route.continue()
    }
    await page.route(entry, delayEntry)
    try {
      await Promise.all([
        page.waitForRequest(entry),
        url ? page.goto(url, { waitUntil: 'commit' }) : page.reload({ waitUntil: 'commit' }),
      ])
      await page.locator('[data-codex-startup] > strong').waitFor({ state: 'attached' })
      assert.equal(await page.title(), 'Codex RC')
      await assertStartupCanvas(page, expected)
    } finally {
      resume()
      await page.waitForLoadState('load')
      await page.unroute(entry, delayEntry)
    }
  }
  await first.emulateMedia({ colorScheme: 'dark' })
  await chooseTheme('system')
  await assertPalette('system', 'dark', 'dark')
  await first.emulateMedia({ colorScheme: 'light' })
  await assertPalette('system', 'light', 'light')
  assert.equal(await first.evaluate(() => history.state.codexRcThemePreference), 'system')
  await assertStartupTheme(first, 'light')
  await theme(first).waitFor()
  await first.emulateMedia({ colorScheme: 'dark' })
  await assertPalette('system', 'dark', 'dark')
  await chooseTheme('light')
  await assertPalette('light', 'dark', 'light')
  await first.emulateMedia({ colorScheme: 'light' })
  await assertPalette('light', 'light', 'light')
  await first.emulateMedia({ colorScheme: 'dark' })
  await assertPalette('light', 'dark', 'light')
  const failStylesheet = (route) => route.abort('failed')
  await first.route(appStylesheet, failStylesheet)
  try {
    await first.reload()
    await first.getByRole('status').filter({ hasText: '工作台资源未加载' }).waitFor()
    await assertStartupCanvas(first, 'light')
    await assertStartupLayout(first)
    await first.getByRole('link', { name: '重新加载', exact: true }).waitFor()
  } finally {
    await first.unroute(appStylesheet, failStylesheet)
  }
  await first.reload()
  await theme(first).waitFor()
  await assertTheme(first, 'light')
  deploymentUnavailable = true
  try {
    await first.reload()
    await first.getByText('暂时无法连接 Codex RC，正在自动重连…', { exact: true }).waitFor()
    await assertStartupLayout(first)
    await assertTheme(first, 'light')
  } finally {
    deploymentUnavailable = false
  }
  await theme(first).waitFor()

  await first.evaluate(() =>
    history.replaceState({ ...history.state, codexRcThemePreference: 'invalid' }, ''),
  )
  await assertStartupTheme(first, 'dark')
  await theme(first).waitFor()
  await assertTheme(first, 'light')
  // Same-identity recovery briefly removes the workspace while the request is
  // in flight. Its last verified theme must remain visible in that interval.
  let finishRecovery
  const recovering = new Promise((resolve) => (identityPaused = resolve))
  pauseIdentity = { until: new Promise((resolve) => (finishRecovery = resolve)) }
  try {
    await first.evaluate(() => window.dispatchEvent(new Event('codex-rc:auth-expired')))
    await Promise.all([recovering, theme(first).waitFor({ state: 'detached', timeout: 5000 })])
    await assertTheme(first, 'light')
  } finally {
    finishRecovery()
    pauseIdentity = undefined
  }
  await theme(first).waitFor()
  await assertTheme(first, 'light')

  name = 'fixture-bob'
  await first.evaluate(() => window.dispatchEvent(new Event('codex-rc:auth-expired')))
  await first.getByText('登录已变更').waitFor()
  assert.equal(await first.locator('.workspace').count(), 0)
  const reenter = first.getByRole('button', { name: '重新进入工作台' })
  for (const width of [1280, 375]) {
    await first.setViewportSize({ width, height: 720 })
    assert.ok(
      await reenter.evaluate((el) => {
        const style = getComputedStyle(el)
        const box = el.getBoundingClientRect()
        return (
          style.textDecorationLine.includes('underline') &&
          style.color !== getComputedStyle(el.parentElement).color &&
          box.height >= 44 &&
          box.right <= window.innerWidth
        )
      }),
    )
  }
  await reenter.click()
  await first.waitForFunction(() => document.title === 'fixture-bob · Codex RC')
  assert.ok(sockets.size > 0)
  await context.close()
  console.log('PASS shared login, explicit replacement, logout and startup ' + engine)
} finally {
  await browser?.close()
  await server.close()
}
