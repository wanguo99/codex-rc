// Redeem real fixture tickets in separate, previously anonymous stock browser contexts.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

let stage = 'input'

async function redeem(browser, { url, tickets, passwords, target }, flow) {
  stage = flow + ' setup'
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const session = url + '/api/v2/auth/session'
  const use = url + '/api/v2/auth/account-tickets/consume'
  const login = url + '/api/v2/auth/login'
  const ticket = tickets[flow]
  const password = passwords[flow]
  const username = ticket.username || 'open-member'
  const recovery = flow === 'recovery'
  let blocked = false
  let logins = 0
  await context.route('**/*', (route) => {
    const request = route.request()
    const dst = new URL(request.url())
    if (dst.origin === url && !dst.searchParams.has('code')) {
      if (request.method() === 'GET') return route.continue()
      if (request.method() === 'POST' && request.url() === use) return route.continue()
      if (request.method() === 'POST' && request.url() === login && ++logins === 1) return route.continue()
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
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const button = (name) => page.getByRole('button', { name, exact: true })
  const field = (name) => page.getByLabel(name, { exact: true })
  const name = field('用户名')
  const submit = async (status) => {
    await field('新密码').fill(password)
    await field('确认新密码').fill(password)
    const [response] = await Promise.all([page.waitForResponse(use), button('设置密码').click()])
    assert.equal(response.status(), status)
    const body = response.request().postDataJSON()
    assert.deepEqual(Object.keys(body).sort(), ['code', 'password', 'purpose', 'username'])
    assert.ok(body.code === ticket.code && body.purpose === (recovery ? 'recovery' : 'invite'))
    if (status === 409) {
      await page.getByRole('alert').waitFor()
      assert.equal(await field('新密码').inputValue(), '')
      assert.ok((await field('一次性凭据').inputValue()) === ticket.code)
    } else {
      assert.deepEqual(await response.json(), { accepted: true })
    }
  }
  if (recovery) {
    const [initial] = await Promise.all([page.waitForResponse(session), page.goto(url + '/login')])
    const policy = await initial.json()
    await page.fill('#login-name', username)
    await button('忘记密码').click()
    if (policy.accountRecovery) await button('使用管理员恢复码').click()
    await page.getByRole('heading', { name: '管理员恢复码', exact: true }).waitFor()
    assert.equal(await name.inputValue(), username)
    await field('管理员恢复码').fill(ticket.code)
    console.log(policy.accountRecovery ? 'recovery choice' : 'direct administrator code')
  } else {
    const fragment = new URLSearchParams({ account: 'invite', code: ticket.code })
    if (ticket.username) fragment.set('username', ticket.username)
    await page.goto(url + '/#' + fragment)
    await page.getByRole('heading', { name: '接受注册邀请', exact: true }).waitFor()
    assert.ok(page.url() === url + '/login')
    assert.equal(await name.isEditable(), flow === 'open')
    assert.equal(await name.inputValue(), ticket.username ?? '')
    assert.ok((await field('一次性凭据').inputValue()) === ticket.code)
    if (flow === 'open') {
      stage = 'reserved and occupied names'
      for (const conflict of [tickets.directed.username, 'admin']) {
        await name.fill(conflict)
        await submit(409)
      }
      await name.fill(username)
    }
  }
  stage = flow + ' acceptance'
  await submit(200)
  await page.getByText('密码已设置，请登录。', { exact: true }).waitFor()
  assert.equal(await page.locator('#login-name').inputValue(), username)
  assert.equal(await page.locator('#login-password').inputValue(), '')
  assert.equal(logins, 0)
  const guest = await context.request.get(session, { maxRedirects: 0 })
  assert.equal((await guest.json()).authenticated, false)
  stage = flow + ' explicit login'
  await page.fill('#login-password', password)
  const [authenticated, view] = await Promise.all([
    page.waitForResponse(login),
    page.waitForResponse(session),
    page.locator('button[type=submit]').click(),
  ])
  assert.equal(authenticated.status(), 200)
  const identity = await view.json()
  assert.ok(identity.authenticated && !identity.mustChangePassword)
  assert.ok(identity.user.username === username && identity.user.platformRole === 'user')
  assert.equal(logins, 1)
  const targets = await context.request.get(url + '/api/v2/targets', {
    headers: { 'X-RC-Device': identity.deviceId },
    maxRedirects: 0,
  })
  assert.equal(targets.status(), 200)
  assert.deepEqual(
    (await targets.json()).items.map((t) => t.id),
    recovery ? [target] : [],
  )
  assert.equal(blocked, false)
  await context.close()
  return identity.workspace.id
}

async function probe() {
  const input = await json(stdin)
  assert.match(input.url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port } = new URL(input.url)
  assert.ok(input.url === origin && Number(port) >= 1024 && port !== '7002')
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    const scopes = new Set()
    for (const flow of ['open', 'directed', 'recovery']) scopes.add(await redeem(browser, input, flow))
    assert.equal(scopes.size, 3)
  } finally {
    await browser.close()
  }
}

// Do not print fragments, requests, responses, secrets or Playwright error text.
probe().catch(() => {
  console.log(stage)
  process.exitCode = 1
})
