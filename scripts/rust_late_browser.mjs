// Only the fixture runner supplies credentials. No browser state or sensitive output is saved.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

let stage = 'input'

async function scenario(browser, { url, password, alternate }, switching) {
  const api = url + '/api/v2/'
  const session = api + 'auth/session'
  const issue = api + 'admin/account-tickets'
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  let blocked = false
  await context.route('**/*', (route) => {
    const req = route.request()
    const dst = new URL(req.url())
    if (dst.origin === url && !dst.searchParams.has('code')) {
      if (req.method() === 'GET') return route.continue()
      if (req.method() === 'POST' && [api + 'auth/login', issue].includes(req.url())) return route.continue()
    }
    blocked = true
    return route.abort()
  })
  await context.routeWebSocket(
    (target) => target.href !== 'wss://' + new URL(url).host + '/api/v2/events',
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  // Use the workbench's own cross-tab read lock. The session endpoint always
  // runs on the real server; this changes when the tab is able to request it.
  const holdIdentity = () =>
    page.evaluate(
      () =>
        new Promise((ready) => {
          navigator.locks.request(
            'codex-rc.browser',
            () =>
              new Promise((release) => {
                window.releaseLogin = release
                ready()
              }),
          )
        }),
    )
  const releaseIdentity = async () => {
    const [checked] = await Promise.all([
      page.waitForResponse(session),
      page.evaluate(() => window.releaseLogin()),
    ])
    return checked.json()
  }
  const readIdentity = async () => {
    const response = await context.request.get(session, { maxRedirects: 0 })
    assert.equal(response.status(), 200)
    return response.json()
  }
  const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
  const secret = panel.locator('input[readonly]')
  const create = panel.getByRole('button', { name: '创建邀请', exact: true })
  const close = panel.getByRole('button', { name: '关闭管理面板', exact: true })
  const open = async () => {
    await page.getByRole('button', { name: '用户管理', exact: true }).click()
    await panel.getByRole('tab', { name: '创建用户' }).click()
    await panel.getByLabel('开户方式').selectOption('invite')
  }
  const fill = (name) => panel.getByLabel('用户名', { exact: true }).fill(name)
  const issued = () => page.waitForResponse((r) => r.url() === issue && r.request().method() === 'POST')
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  stage = 'management'
  await open()
  const original = await readIdentity()
  assert.equal(original.user.username, 'admin')
  if (!switching) {
    stage = 'normal delivery'
    await fill('early')
    const [response, verified] = await Promise.all([issued(), page.waitForResponse(session), create.click()])
    assert.equal(response.status(), 201)
    const ticket = await response.json()
    assert.equal((await verified.json()).deviceId, original.deviceId)
    await secret.waitFor()
    const link = new URL(await secret.inputValue())
    assert.ok(link.origin === url && link.pathname === '/' && !link.search)
    assert.deepEqual(Object.fromEntries(new URLSearchParams(link.hash.slice(1))), {
      account: 'invite',
      username: 'early',
      code: ticket.code,
    })
    const expires = await page.evaluate(
      (seconds) => new Date(seconds * 1000).toLocaleString(),
      ticket.expiresAt,
    )
    assert.ok(
      (await panel.locator('.user-form p.muted.small').allTextContents()).some((t) => t.includes(expires)),
    )
    stage = 'hide'
    await panel.getByRole('button', { name: '隐藏', exact: true }).click()
    await secret.waitFor({ state: 'detached' })
    stage = 'close'
    await fill('close')
    const [second] = await Promise.all([issued(), create.click()])
    assert.equal(second.status(), 201)
    await secret.waitFor()
    await close.click()
    await panel.waitFor({ state: 'detached' })
    await open()
    await panel.locator('.ticket-row').filter({ hasText: 'close' }).waitFor()
    assert.equal(await secret.count(), 0)
  }
  const name = switching ? 'late-switch' : 'late-logout'
  // Observe every mount, including a transient insertion subsequently cleared by Vue.
  await page.evaluate(() => {
    window.secretRendered = false
    new MutationObserver((records) => {
      for (const record of records)
        for (const node of record.addedNodes)
          if (
            node instanceof Element &&
            (node.matches('input[readonly]') || node.querySelector('input[readonly]'))
          )
            window.secretRendered = true
    }).observe(document.body, { subtree: true, childList: true })
  })
  if (!switching) {
    stage = 'verification timeout'
    await holdIdentity()
    await fill('timeout')
    const [timed] = await Promise.all([issued(), create.click()])
    assert.equal(timed.status(), 201)
    assert.ok(await close.isDisabled())
    await panel.locator('button[aria-label="关闭管理面板"]:enabled').waitFor({ timeout: 15000 })
    assert.equal((await releaseIdentity()).deviceId, original.deviceId)
    assert.equal(await secret.count(), 0)
  }
  stage = 'delay'
  await fill(name)
  let capture
  const pending = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('ticket timeout')), 15000)
    capture = (route) => {
      clearTimeout(timer)
      resolve(route)
    }
  })
  await page.route(issue, (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    capture(route)
  })
  const [route] = await Promise.all([pending, create.click()])
  // Fetch exactly once using the browser's real request. Hold the response, never replace its body.
  stage = 'fetch'
  const response = await route.fetch({ maxRedirects: 0 })
  assert.equal(response.status(), 201)
  const late = await response.json()
  assert.ok(late.username === name && typeof late.code === 'string' && late.code.length >= 32)
  assert.ok(await close.isDisabled())
  // A WSS logout event can otherwise refresh the old tab halfway through the second tab's login.
  if (switching) await holdIdentity()
  stage = 'logout'
  // Simulate another tab via Playwright's cookie-sharing request context. No synthetic auth result.
  const logout = await context.request.post(api + 'auth/logout', {
    headers: { Origin: url, 'X-RC-Device': original.deviceId },
    maxRedirects: 0,
    data: {},
  })
  assert.equal(logout.status(), 200)
  const anonymous = await readIdentity()
  assert.equal(anonymous.authenticated, false)
  if (switching) {
    stage = 'account switch'
    const login = await context.request.post(api + 'auth/login', {
      headers: { Origin: url, 'X-RC-Login': anonymous.loginVersion },
      maxRedirects: 0,
      data: { username: 'alternate', password: alternate },
    })
    assert.equal(login.status(), 200)
    const next = await readIdentity()
    assert.ok(next.deviceId !== original.deviceId && next.user.username === 'alternate')
  }
  stage = switching ? 'late switch' : 'late logout'
  const [delivered] = await Promise.all([issued(), route.fulfill({ response })])
  stage = switching ? 'late switch proof' : 'late logout proof'
  assert.equal(delivered.status(), 201)
  if (switching) assert.equal((await releaseIdentity()).user.username, 'alternate')
  await panel.waitFor({ state: 'detached' })
  stage = 'waiting heading ' + String(switching)
  await page.getByRole('heading', { name: switching ? '登录已变更' : '登录工作台', exact: true }).waitFor()
  assert.equal(await page.evaluate(() => window.secretRendered), false)
  assert.equal(await secret.count(), 0)
  if (switching) {
    stage = 'reenter'
    await page.getByRole('button', { name: '重新进入工作台' }).click()
    await open()
    assert.equal(await secret.count(), 0)
    assert.equal(await panel.locator('.ticket-row').count(), 0)
  }
  assert.equal(blocked, false)
  await context.close()
}

async function probe() {
  const args = await json(stdin)
  const { url } = args
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port } = new URL(url)
  assert.ok(url === origin && Number(port) >= 1024 && port !== '7002')
  stage = 'chromium'
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    for (const switching of [false, true]) await scenario(browser, args, switching)
  } finally {
    await browser.close()
  }
}

probe().catch(() => {
  console.log(stage)
  process.exitCode = 1
})
