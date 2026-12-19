// Exercise two workspaces in the same browser context, with only synthetic data.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { preview } from 'vite'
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
  const identities = new Map([['default', 'fixture-legacy']])
  let supported = false
  let deploymentUnavailable = false
  let capabilityUnavailable = false
  let legacy
  let unexpectedLegacyReads = 0
  let replacedSlot = null
  let replacementRequests = 0
  let pauseIdentity
  let identityPaused
  const sockets = new Set()
  const identityReads = new Map()
  await context.route('**/api/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    if (path === '/api/v2/deployment')
      return deploymentUnavailable
        ? route.fulfill({ status: 502 })
        : route.fulfill({
            json: { mode: 'central', apiVersion: 2 },
          })
    const match = /^\/api\/v2\/(?:tabs\/([0-9a-f]{32})\/)?(.*)$/.exec(path)
    assert.ok(match, `unexpected API path: ${path}`)
    const [_, slot = 'default', suffix] = match
    if (suffix === 'auth/session' && url.searchParams.get('capabilities') === 'tab-sessions') {
      assert.equal(slot, 'default')
      if (capabilityUnavailable) return route.fulfill({ status: 404, json: { detail: 'fixture missing' } })
      return route.fulfill({ json: { authenticated: false, tabSessions: supported } })
    }
    assert.equal(new URL(request.frame().url()).searchParams.get('account-slot') ?? 'default', slot)
    if (supported && slot === 'default' && suffix === 'auth/session' && request.frame().page() !== legacy)
      unexpectedLegacyReads++
    const name = identities.get(slot)
    const device = `${slot}-${name}`
    if (suffix === 'auth/session') {
      const page = request.frame().page()
      const slots = identityReads.get(page) ?? new Set()
      slots.add(slot)
      identityReads.set(page, slots)
      if (pauseIdentity?.slot === slot) {
        identityPaused()
        await pauseIdentity.until
      }
      return route.fulfill({
        json: name
          ? {
              authenticated: true,
              tabSessions: true,
              deviceId: device,
              user: { id: name, username: name, platformRole: 'user' },
              workspace: { id: name + '-workspace', label: name },
            }
          : { authenticated: false, tabSessions: true },
      })
    }
    if (suffix.endsWith('auth/login')) {
      assert.ok(!name)
      const body = request.postDataJSON()
      assert.equal(body.remember, false)
      if (body.password !== 'fixture-password' || !['fixture-alice', 'fixture-bob'].includes(body.username))
        return route.fulfill({ status: 401, json: { detail: '用户名或密码不正确。' } })
      identities.set(slot, body.username)
      return route.fulfill({ json: { authenticated: true } })
    }
    assert.ok(name)
    if (slot === replacedSlot) {
      if (request.headers()['x-rc-device'] !== `${slot}-fixture-alice`) replacementRequests++
      return route.fulfill({ status: 401, json: { detail: 'Fixture identity changed' } })
    }
    assert.equal(request.headers()['x-rc-device'], device)
    if (suffix === 'auth/logout') {
      identities.delete(slot)
      return route.fulfill({ json: { authenticated: false } })
    }
    if (suffix === 'targets') return route.fulfill({ json: { items: [] } })
    if (suffix === 'prompts') return route.fulfill({ json: { revision: 0, items: [] } })
    return route.fulfill({ status: 404, json: {} })
  })
  await context.routeWebSocket('**/events', (ws) => {
    const path = new URL(ws.url()).pathname
    const match = /^\/api\/v2\/(?:tabs\/([0-9a-f]{32})\/)?events$/.exec(path)
    assert.ok(match)
    assert.ok(identities.has(match[1] ?? 'default'))
    sockets.add(match[1] ?? 'default')
    ws.send(JSON.stringify({ schemaVersion: 2, type: 'targets.changed', targets: {} }))
  })
  async function login(page, name, silentAutofill = false) {
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    const workspaceLoaded = () =>
      page.evaluate(() =>
        performance
          .getEntriesByType('resource')
          .some((entry) => /\/assets\/SessionWorkspace-[^/]+\.js$/.test(entry.name)),
      )
    assert.equal(await workspaceLoaded(), false, 'Login must not load the full session workspace')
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
    assert.equal(await workspaceLoaded(), true, 'The session workspace loads after authentication')
    await page.waitForFunction((value) => document.title === value + ' · Codex RC', name)
  }
  // An already open pre-upgrade tab can refresh with its old login.
  legacy = await context.newPage()
  // Keep each normal startup phase visible on a phone. The three elements
  // must occupy the same coordinates before any app CSS, during identity
  // restore, and while the authenticated workspace module is being loaded.
  const originalViewport = legacy.viewportSize()
  await legacy.setViewportSize({ width: 390, height: 844 })
  const entryPattern = '**/assets/index-*.js'
  const workspacePattern = '**/assets/SessionWorkspace-*.js'
  let releaseEntry, releaseIdentity, releaseWorkspace
  const entryGate = new Promise((resolve) => (releaseEntry = resolve))
  const workspaceGate = new Promise((resolve) => (releaseWorkspace = resolve))
  const holdEntry = async (route) => {
    await entryGate
    await route.continue()
  }
  const holdWorkspace = async (route) => {
    await workspaceGate
    await route.continue()
  }
  pauseIdentity = { slot: 'default', until: new Promise((resolve) => (releaseIdentity = resolve)) }
  const identityStarted = new Promise((resolve) => (identityPaused = resolve))
  await legacy.route(entryPattern, holdEntry)
  await legacy.route(workspacePattern, holdWorkspace)
  try {
    await Promise.all([legacy.waitForRequest(entryPattern), legacy.goto(origin, { waitUntil: 'commit' })])
    const initialLayout = await assertStartupLayout(legacy)
    const identityRequested = legacy.waitForRequest(
      (request) =>
        new URL(request.url()).pathname === '/api/v2/auth/session' &&
        !new URL(request.url()).searchParams.has('capabilities'),
    )
    releaseEntry()
    await Promise.all([identityStarted, identityRequested])
    assert.deepEqual(await assertStartupLayout(legacy), initialLayout)
    const workspaceRequested = legacy.waitForRequest(workspacePattern)
    releaseIdentity()
    await workspaceRequested
    await legacy.waitForFunction(() => document.title === 'fixture-legacy · Codex RC')
    assert.deepEqual(await assertStartupLayout(legacy), initialLayout)
  } finally {
    releaseEntry()
    releaseIdentity()
    releaseWorkspace()
    pauseIdentity = undefined
    await legacy.unroute(entryPattern, holdEntry)
    await legacy.unroute(workspacePattern, holdWorkspace)
  }
  await legacy.setViewportSize(originalViewport)
  await legacy.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
  await legacy.waitForFunction(() => document.title === 'fixture-legacy · Codex RC')
  supported = true
  // Simulate the history marker persisted by the previous frontend release.
  await legacy.evaluate(() => {
    const state = { ...history.state }
    delete state.codexRcLegacyAccountVisit
    history.replaceState(state, '')
  })
  await legacy.reload()
  await legacy.waitForFunction(() => document.title === 'fixture-legacy · Codex RC')
  assert.equal(new URL(legacy.url()).searchParams.has('account-slot'), false)

  // Directly typing the plain address in a new tab must never load the default login.
  function passwordManager() {
    class Entry {
      constructor(data) {
        Object.assign(this, data)
      }
    }
    Object.defineProperty(window, 'PasswordCredential', { value: Entry })
    Object.defineProperty(navigator, 'credentials', {
      value: {
        store(entry) {
          window.savedName = entry.password === 'fixture-password' ? entry.id : 'invalid'
        },
        get(options) {
          if (options.mediation === 'required' && options.password)
            return new Entry({ id: 'fixture-alice', password: 'fixture-password' })
        },
      },
    })
  }
  const first = await context.newPage()
  await first.addInitScript(passwordManager)
  await first.goto(origin)
  await first.getByLabel(/记住账号/).check()
  await first.getByLabel('用户名').fill('fixture-alice')
  await first.getByLabel('密码', { exact: true }).fill('wrong-fixture-password')
  await first.getByRole('button', { name: '登录', exact: true }).click()
  await first.getByText('用户名或密码不正确。', { exact: true }).waitFor()
  assert.equal(await first.getByRole('button', { name: '登录', exact: true }).isEnabled(), true)
  assert.equal(await first.evaluate(() => window.savedName), undefined)
  await first.getByLabel(/记住账号/).check()
  await login(first, 'fixture-alice')
  assert.equal(await first.evaluate(() => window.savedName), 'fixture-alice')
  const firstSlot = new URL(first.url()).searchParams.get('account-slot')
  assert.match(firstSlot, /^[0-9a-f]{32}$/)
  const second = await context.newPage()
  await second.addInitScript(passwordManager)
  await second.goto(origin)
  await second.getByLabel(/记住账号/).check()
  await login(second, 'fixture-bob', true)
  assert.equal(await second.evaluate(() => window.savedName), 'fixture-bob')
  const chooser = await context.newPage()
  await chooser.setViewportSize({ width: 375, height: 720 })
  await chooser.addInitScript(passwordManager)
  await chooser.goto(origin)
  const toggle = chooser.getByRole('button', { name: '已记住的账号' })
  await toggle.click()
  const secret = chooser.getByLabel('密码', { exact: true })
  await chooser.getByRole('button', { name: 'fixture-alice', exact: true }).click()
  assert.equal(await secret.inputValue(), 'fixture-password')
  await toggle.click()
  await chooser.getByRole('button', { name: 'fixture-bob', exact: true }).click()
  assert.equal(await chooser.getByLabel('用户名').inputValue(), 'fixture-bob')
  assert.equal(await secret.inputValue(), '')
  await toggle.click()
  await chooser.getByRole('button', { name: '移除账号 fixture-bob' }).click()
  assert.equal(
    await chooser.evaluate(() => localStorage.getItem('codex-rc.login-names')),
    JSON.stringify(['fixture-alice']),
  )
  await chooser.close()
  const fallback = await context.newPage()
  await fallback.addInitScript(() =>
    Object.defineProperty(window, 'PasswordCredential', { value: undefined }),
  )
  await fallback.goto(origin)
  await fallback.getByRole('button', { name: '已记住的账号' }).click()
  await fallback.getByRole('button', { name: 'fixture-alice', exact: true }).click()
  assert.equal(
    await fallback.evaluate(() => document.activeElement.getAttribute('autocomplete')),
    'current-password',
  )
  assert.equal(await fallback.getByLabel('用户名').inputValue(), 'fixture-alice')
  await fallback.close()
  const secondSlot = new URL(second.url()).searchParams.get('account-slot')
  assert.match(secondSlot, /^[0-9a-f]{32}$/)
  assert.notEqual(firstSlot, secondSlot)
  assert.equal(unexpectedLegacyReads, 0)
  const theme = (page) => page.getByRole('combobox', { name: '界面模式', exact: true })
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
    const entry = '**/assets/index-*.js'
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
  await theme(first).selectOption('system')
  await assertTheme(first, 'dark')
  await first.emulateMedia({ colorScheme: 'light' })
  await assertTheme(first, 'light')
  assert.equal(await first.evaluate(() => history.state.codexRcThemePreference), 'system')
  await assertStartupTheme(first, 'light')
  await theme(first).waitFor()
  await first.emulateMedia({ colorScheme: 'dark' })
  await assertTheme(first, 'dark')
  await theme(first).selectOption('light')
  await first.emulateMedia({ colorScheme: 'light' })
  await first.emulateMedia({ colorScheme: 'dark' })
  await assertTheme(first, 'light')
  await assertTheme(second, 'dark')
  await assertStartupTheme(first, 'light')
  await assertStartupTheme(second, 'dark')
  await Promise.all([theme(first).waitFor(), theme(second).waitFor()])
  const appStylesheet = '**/assets/startApp-*.css'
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
  // Corrupted hints and hints attached to a different slot cannot affect the
  // public shell. The verified account's actual preference still corrects it.
  for (const fields of [{ codexRcThemePreference: 'invalid' }, { codexRcAccountSlot: '0'.repeat(32) }]) {
    await first.evaluate((patch) => history.replaceState({ ...history.state, ...patch }, ''), fields)
    await assertStartupTheme(first, 'dark')
    if ('codexRcAccountSlot' in fields) {
      await first.getByRole('heading', { name: '登录工作台' }).waitFor()
      await first.evaluate((slot) => {
        const url = new URL(location.href)
        url.searchParams.set('account-slot', slot)
        history.replaceState({ ...history.state, codexRcAccountSlot: slot }, '', url)
      }, firstSlot)
      await first.reload()
    }
    await theme(first).waitFor()
    await assertTheme(first, 'light')
  }

  // Same-identity recovery briefly removes the workspace while the request is
  // in flight. Its last verified theme must remain visible in that interval.
  let finishRecovery
  const recovering = new Promise((resolve) => (identityPaused = resolve))
  pauseIdentity = { slot: firstSlot, until: new Promise((resolve) => (finishRecovery = resolve)) }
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
  // Failure before the fingerprinted entry has executed must not turn a
  // brand-new tab into a legacy logged-in tab on boot.js's automatic reload.
  const earlyFailure = await context.newPage()
  let failedEntry = false
  await earlyFailure.route('**/assets/index-*.js', (route) => {
    if (failedEntry) return route.continue()
    failedEntry = true
    return route.abort('failed')
  })
  await earlyFailure.goto(origin)
  await earlyFailure.waitForFunction(
    () =>
      document.title === 'fixture-legacy · Codex RC' ||
      [...document.querySelectorAll('h1,h2')].some((node) => node.textContent === '登录工作台'),
  )
  assert.ok(failedEntry)
  assert.match(new URL(earlyFailure.url()).searchParams.get('account-slot') ?? '', /^[0-9a-f]{32}$/)
  await earlyFailure.getByRole('heading', { name: '登录工作台' }).waitFor()
  assert.equal(unexpectedLegacyReads, 0)
  await earlyFailure.close()
  // A gateway missing the capability endpoint must retry rather than
  // silently fall back to the default authenticated cookie.
  capabilityUnavailable = true
  const capabilityFailure = await context.newPage()
  await capabilityFailure.goto(origin)
  await capabilityFailure.getByText('无法识别部署或 API 版本不兼容，请重新检测。', { exact: true }).waitFor()
  assert.equal(unexpectedLegacyReads, 0)
  capabilityUnavailable = false
  await capabilityFailure.getByRole('heading', { name: '登录工作台' }).waitFor()
  assert.match(new URL(capabilityFailure.url()).searchParams.get('account-slot'), /^[0-9a-f]{32}$/)
  assert.equal(unexpectedLegacyReads, 0)
  await capabilityFailure.close()
  // Reloading a new visit during a gateway outage must still be a fresh login.
  deploymentUnavailable = true
  const interrupted = await context.newPage()
  await interrupted.addInitScript(() => {
    for (const name of ['localStorage', 'sessionStorage'])
      Object.defineProperty(window, name, {
        get() {
          throw new DOMException('Fixture storage unavailable', 'SecurityError')
        },
      })
  })
  await interrupted.goto(origin)
  await interrupted.getByText('暂时无法连接 Codex RC，正在自动重连…', { exact: true }).waitFor()
  deploymentUnavailable = false
  await interrupted.reload()
  await interrupted.getByRole('heading', { name: '登录工作台' }).waitFor()
  assert.match(new URL(interrupted.url()).searchParams.get('account-slot'), /^[0-9a-f]{32}$/)
  assert.equal(unexpectedLegacyReads, 0)
  await interrupted.close()
  await first.reload()
  await first.waitForFunction(() => document.title === 'fixture-alice · Codex RC')
  await second.reload()
  await second.waitForFunction(() => document.title === 'fixture-bob · Codex RC')
  // Simulate an established slot from the previous release without the new
  // exact-entry marker. Its existing login survives the upgrade.
  await first.evaluate(() => {
    const state = { ...history.state }
    delete state.codexRcAccountSlot
    history.replaceState(state, '')
  })
  await first.reload()
  await first.waitForFunction(() => document.title === 'fixture-alice · Codex RC')
  assert.equal(new URL(first.url()).searchParams.get('account-slot'), firstSlot)

  // A copied/bookmarked address (even with a valid logged-in slot) is a fresh
  // entry. Never consult Alice's identity or take over her workspace.
  const reopened = await context.newPage()
  await assertStartupTheme(reopened, 'dark', first.url())
  await reopened.getByRole('heading', { name: '登录工作台' }).waitFor()
  await assertTheme(reopened, 'dark')
  const reopenedSlot = new URL(reopened.url()).searchParams.get('account-slot')
  assert.match(reopenedSlot, /^[0-9a-f]{32}$/)
  assert.notEqual(reopenedSlot, firstSlot)
  assert.deepEqual([...identityReads.get(reopened)], [reopenedSlot])
  await login(reopened, 'fixture-bob')
  await reopened.reload()
  await reopened.waitForFunction(() => document.title === 'fixture-bob · Codex RC')
  assert.equal(new URL(reopened.url()).searchParams.get('account-slot'), reopenedSlot)
  await reopened.close()

  // A refresh before capability discovery must not convert a copied URL into
  // an established visit.
  capabilityUnavailable = true
  const copiedDuringFailure = await context.newPage()
  await copiedDuringFailure.goto(first.url())
  await copiedDuringFailure
    .getByText('无法识别部署或 API 版本不兼容，请重新检测。', { exact: true })
    .waitFor()
  capabilityUnavailable = false
  await copiedDuringFailure.reload()
  await copiedDuringFailure.getByRole('heading', { name: '登录工作台' }).waitFor()
  assert.notEqual(new URL(copiedDuringFailure.url()).searchParams.get('account-slot'), firstSlot)
  assert.deepEqual(
    [...identityReads.get(copiedDuringFailure)],
    [new URL(copiedDuringFailure.url()).searchParams.get('account-slot')],
  )
  await copiedDuringFailure.close()

  await first.getByRole('button', { name: /用户账户菜单$/ }).click()
  assert.equal(await first.getByRole('menuitem', { name: '新标签页登录其他账号' }).count(), 0)
  await first.keyboard.press('Escape')
  await second.getByRole('button', { name: /用户账户菜单$/ }).click()
  await second.getByRole('menuitem', { name: '退出登录' }).click()
  await second.getByRole('heading', { name: '登录工作台' }).waitFor()
  await assertTheme(second, 'dark')
  assert.equal(await second.evaluate(() => history.state.codexRcThemePreference), undefined)
  assert.equal(identities.get('default'), 'fixture-legacy')
  assert.equal(identities.get(firstSlot), 'fixture-alice')
  assert.equal(identities.has(secondSlot), false)
  await first.reload()
  await first.waitForFunction(() => document.title === 'fixture-alice · Codex RC')
  assert.ok(sockets.has(firstSlot) && sockets.has(secondSlot))
  assert.equal(unexpectedLegacyReads, 0)
  // A replacement cookie during current-page recovery must not attach the
  // replacement identity or send private requests with its device binding.
  replacedSlot = firstSlot
  identities.set(firstSlot, 'fixture-replacement')
  await first.evaluate(() => window.dispatchEvent(new Event('codex-rc:auth-expired')))
  await first.getByRole('button', { name: '登录', exact: true }).waitFor()
  await assertTheme(first, 'dark')
  assert.equal(await first.evaluate(() => history.state.codexRcThemePreference), undefined)
  assert.equal(await first.title(), 'Codex RC')
  assert.equal(replacementRequests, 0)
  assert.equal(await second.getByRole('button', { name: '登录', exact: true }).count(), 1)
  await context.close()
  console.log(
    'PASS fresh address tabs, legacy reload, copied address isolation, scoped HTTP/events and logout: ' +
      engine,
  )
} finally {
  await browser?.close()
  await server.close()
}
