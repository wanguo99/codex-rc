// Run against the stock application at the parent fixture's loopback HTTPS port.
// Never echo a browser error, response, credential, URL or user-supplied string.
import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'

let stage = 'input'
const member = 'fixture-recover'
const question = 'imaginary-place'
const secret = () => randomBytes(24).toString('base64url')
const [initial, replacement, final, answer] = Array.from({ length: 4 }, secret)
const privateValues = [initial, replacement, final, answer]

const role = (p, kind, name) => p.getByRole(kind, { name, exact: true })
const field = (p, name) => p.getByLabel(name, { exact: true })
const button = (p, name) => role(p, 'button', name)
const heading = (p, name) => role(p, 'heading', name).waitFor()
const menu = (p) => p.getByRole('button', { name: /用户账户菜单$/ })
const form = (p, name) => role(p, 'dialog', name)

async function clean(p) {
  const stored =
    JSON.stringify(await p.context().storageState({ indexedDB: true })) +
    (await p.evaluate(() =>
      JSON.stringify([
        sessionStorage,
        location.href,
        document.body.innerText,
        Array.from(document.querySelectorAll('input'), (field) => field.value),
      ]),
    ))
  assert.ok(!privateValues.some((value) => stored.includes(value)))
}

async function device(browser, url, omission) {
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const auth = url + '/api/v2/auth/'
  const allowed = new Set(
    ['login', 'logout', 'recover', 'register', 'recovery-settings'].map((name) => auth + name),
  )
  const calls = { login: 0, recover: 0, sockets: 0, blocked: false, omitted: 0 }
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  await context.route('**/*', async (route) => {
    const request = route.request()
    const target = new URL(request.url())
    if (target.origin === url && !privateValues.some((value) => target.href.includes(value))) {
      if (request.method() === 'GET') {
        // Synthetic UI-only cases. Omit fields on a fresh signed-out page
        // or after all unmodified registration, recovery and profile checks.
        if (omission && request.url() === auth + 'session') {
          const response = await route.fetch({ maxRedirects: 0 })
          const data = await response.json()
          if (data.accountRecovery && data.accountTickets && data.authenticated === (omission === 'profile'))
            calls.omitted++
          delete data.accountRecovery
          if (omission === 'all') delete data.accountTickets
          return route.fulfill({ response, json: data })
        }
        return route.continue()
      }
      if (!omission && request.method() === 'POST' && allowed.has(request.url())) {
        if (request.url() === auth + 'login') calls.login++
        if (request.url() === auth + 'recover') calls.recover++
        return route.continue()
      }
    }
    calls.blocked = true
    return route.abort()
  })
  await context.routeWebSocket(
    (dest) => dest.href !== 'wss://' + new URL(url).host + '/api/v2/events',
    (ws) => {
      calls.blocked = true
      return ws.close()
    },
  )
  page.on('websocket', () => calls.sockets++)
  await page.goto(url + '/login')
  await heading(page, '登录工作台')
  async function get(path, id) {
    return context.request.get(auth + path, { maxRedirects: 0, headers: id ? { 'X-RC-Device': id } : {} })
  }
  async function session() {
    const res = await get('session')
    assert.equal(res.status(), 200)
    const view = await res.json()
    assert.ok(view.accountTickets && view.accountRecovery && view.publicRegistration && view.sharedLogin)
    return view
  }
  async function submit(name, endpoint, status) {
    const [res] = await Promise.all([
      page.waitForResponse((r) => r.url() === auth + endpoint && r.request().method() === 'POST'),
      button(page, name).click(),
    ])
    assert.equal(res.status(), status)
    assert.ok(!res.headers()['x-rc-stub'])
    return res
  }
  async function withoutProfileRecovery() {
    stage = 'synthetic profile capability'
    omission = 'profile'
    await page.reload()
    await menu(page).click()
    await role(page, 'menuitem', '用户资料').click()
    const dialog = form(page, '用户资料')
    await button(dialog, '修改密码').waitFor()
    assert.equal(await button(dialog, '找回设置').count(), 0)
    assert.ok(calls.omitted && !calls.blocked)
  }
  return { page, context, calls, get, session, submit, withoutProfileRecovery }
}

async function passwords(page, value) {
  await field(page, '新密码').fill(value)
  await field(page, '确认新密码').fill(value)
}

async function oneTime(page, response) {
  const code = field(page, '恢复码')
  await code.waitFor()
  assert.equal(await code.isEditable(), false)
  const value = await code.inputValue()
  assert.ok(value.length >= 32 && (await response.json()).code === value && !privateValues.includes(value))
  assert.ok(response.headers()['cache-control'].includes('no-store'))
  privateValues.push(value)
  return value
}

async function register({ page, session, submit, calls }) {
  stage = 'registration'
  const guest = await session()
  assert.ok(!guest.authenticated && !guest.user && !guest.deviceId)
  await button(page, '忘记密码').waitFor()
  await role(page, 'link', '注册账号').click()
  await heading(page, '注册普通账号')
  await field(page, '用户名').fill(member)
  await passwords(page, initial)
  const response = await submit('创建账号', 'register', 201)
  const code = await oneTime(page, response)
  await button(page, '返回登录').click()
  await heading(page, '登录工作台')
  assert.ok(!(await session()).authenticated && !calls.login && !calls.sockets)
  await clean(page)
  return code
}

async function profile({ page, session, submit }, name, password) {
  stage = 'explicit login'
  await page.fill('#login-name', name)
  await page.fill('#login-password', password)
  await submit('登录', 'login', 200)
  await menu(page).waitFor()
  stage = 'profile'
  const view = await session()
  const admin = name === 'admin'
  assert.ok(view.authenticated && !view.mustChangePassword && view.deviceId && view.workspace.id)
  assert.ok(view.user.username === name && view.user.platformRole === (admin ? 'admin' : 'user'))
  await menu(page).click()
  await role(page, 'menuitem', '用户资料').click()
  const dialog = form(page, '用户资料')
  await dialog.waitFor()
  assert.deepEqual(await dialog.locator('dd').allTextContents(), [
    name,
    admin ? '平台管理员' : '普通用户',
    '用户名 / 密码',
    view.workspace.label,
  ])
  assert.equal(await dialog.locator('.profile-avatar').innerText(), name[0].toUpperCase())
  assert.ok(!(await dialog.innerText()).includes(admin ? member : '平台管理员'))
  await button(dialog, '修改密码').waitFor()
  await button(dialog, '找回设置').waitFor()
  return view
}

async function settings({ page }, current) {
  stage = 'read recovery settings'
  const [res] = await Promise.all([
    page.waitForResponse(
      (r) => new URL(r.url()).pathname === '/api/v2/auth/recovery-settings' && r.request().method() === 'GET',
    ),
    button(form(page, '用户资料'), '找回设置').click(),
  ])
  assert.equal(res.status(), 200)
  assert.deepEqual(await res.json(), { method: current, question: null })
  const dialog = form(page, '找回设置')
  await dialog.getByText(current ? '当前方式 仅恢复码' : '当前方式 未设置', { exact: true }).waitFor()
  assert.equal(await field(dialog, '恢复码').count(), 0)
  return dialog
}

async function configure(device) {
  const dialog = await settings(device, null)
  stage = 'configure both'
  await field(dialog, '找回方式').selectOption('both')
  await field(dialog, '辅助问题').selectOption(question)
  await field(dialog, '找回答案').fill(answer)
  const result = await device.submit('保存找回设置', 'recovery-settings', 200)
  const code = await oneTime(dialog, result)
  assert.equal(await field(dialog, '找回答案').inputValue(), '')
  await button(dialog, '关闭找回设置').click()
  await clean(device.page)
  return code
}

async function recover({ page, submit, session, calls }, code, password, combined) {
  stage = 'forgot password'
  const before = { ...calls }
  await page.fill('#login-name', member)
  await button(page, '忘记密码').click()
  await heading(page, '找回密码')
  assert.equal(await field(page, '用户名').inputValue(), member)
  await button(page, '使用管理员恢复码').waitFor()
  const method = field(page, '恢复方式')
  assert.equal(await method.inputValue(), 'code')
  if (combined) {
    for (const choice of ['code', 'question']) {
      stage = choice === 'code' ? 'missing question' : 'missing code'
      await method.selectOption(choice)
      if (choice === 'code') await field(page, '恢复码').fill(code)
      else {
        await field(page, '辅助问题').selectOption(question)
        await field(page, '找回答案').fill(answer)
      }
      await passwords(page, password)
      const refused = await submit('设置密码', 'recover', 403)
      const body = refused.request().postDataJSON()
      assert.ok('code' in body === (choice === 'code') && 'answer' in body === (choice === 'question'))
      const reason = '找回凭据不正确、已失效或未设置。'
      const error = await refused.json()
      assert.equal(error.detail, reason)
      assert.ok(error.requestId && !privateValues.some((value) => JSON.stringify(error).includes(value)))
      await page.getByRole('alert').filter({ hasText: reason }).filter({ hasText: error.requestId }).waitFor()
      assert.equal(await field(page, '新密码').inputValue(), '')
      assert.ok(!(await session()).authenticated)
    }
    stage = 'combined form validation'
    await method.selectOption('both')
    await field(page, '辅助问题').selectOption(question)
    await field(page, '恢复码').fill(code)
    await passwords(page, password)
    const empty = field(page, '找回答案')
    assert.ok(await empty.evaluate((input) => input.validity.valueMissing))
    await button(page, '设置密码').click()
    assert.equal(calls.recover, before.recover + 2)
    await empty.fill(answer)
  } else {
    await field(page, '恢复码').fill(code)
    await passwords(page, password)
  }
  stage = combined ? 'combined reset' : 'code reset'
  const response = await submit('设置密码', 'recover', 200)
  assert.deepEqual(await response.json(), { accepted: true })
  await heading(page, '登录工作台')
  await page.getByText('密码已设置，请登录。', { exact: true }).waitFor()
  assert.equal(await page.inputValue('#login-name'), member)
  assert.equal(await page.inputValue('#login-password'), '')
  assert.ok(!(await session()).authenticated)
  assert.equal(calls.login, before.login)
  assert.equal(calls.sockets, before.sockets)
  await clean(page)
}

async function retired({ page, get, session }, view) {
  stage = 'old device retired'
  assert.equal((await get('recovery-settings', view.deviceId)).status(), 401)
  assert.ok(!(await session()).authenticated)
  await page.reload()
  await heading(page, '登录工作台')
  await clean(page)
}

async function exercise(browser, url, password) {
  stage = 'entry'
  const a = await device(browser, url)
  const b = await device(browser, url)
  const first = await register(a)
  const original = await profile(b, member, initial)
  await settings(b, 'code')
  await recover(a, first, replacement, false)
  await retired(b, original)
  const next = await profile(a, member, replacement)
  const second = await configure(a)
  await recover(b, second, final, true)
  await retired(a, next)
  const restored = await profile(b, member, final)
  assert.ok(restored.user.id === original.user.id && restored.workspace.id === original.workspace.id)
  assert.equal(new Set([original.deviceId, next.deviceId, restored.deviceId]).size, 3)
  const dialog = await settings(b, null)
  await button(dialog, '关闭找回设置').click()
  stage = 'account switch'
  await menu(b.page).click()
  await role(b.page, 'menuitem', '退出登录').click()
  await heading(b.page, '登录工作台')
  const admin = await profile(b, 'admin', password)
  assert.ok(admin.user.id !== restored.user.id && admin.workspace.id !== restored.workspace.id)
  await button(b.page, '关闭用户资料').click()
  await clean(b.page)
  assert.ok(!a.calls.blocked && !b.calls.blocked && a.calls.recover + b.calls.recover === 4)
  await b.withoutProfileRecovery()
  await a.context.close()
  await b.context.close()
}

async function missingCapabilities(browser, url) {
  for (const omission of ['all', 'recovery']) {
    stage = 'synthetic omitted capabilities'
    const { context, page, calls } = await device(browser, url, omission)
    assert.ok(calls.omitted > 0)
    const forgot = button(page, '忘记密码')
    if (omission === 'all') assert.equal(await forgot.count(), 0)
    else {
      await forgot.click()
      await heading(page, '管理员恢复码')
      assert.equal(await field(page, '恢复方式').count(), 0)
    }
    assert.ok(!calls.blocked && !calls.sockets)
    await context.close()
  }
}

async function probe() {
  const { url, password } = await json(process.stdin)
  privateValues.push(password)
  const { origin, port, hostname, protocol } = new URL(url)
  assert.ok(
    origin === url &&
      protocol === 'https:' &&
      hostname === '127.0.0.1' &&
      Number(port) >= 1024 &&
      port !== '7002',
  )
  stage = 'launch'
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    await exercise(browser, url, password)
    await missingCapabilities(browser, url)
  } finally {
    await browser.close()
  }
}

probe().catch(() => {
  process.stdout.write(stage)
  process.exitCode = 1
})
