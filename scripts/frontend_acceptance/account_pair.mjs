// Invoked only by account_pair.py with temporary, synthetic registry data.
// Keep all credentials in this process. Never print raw errors, URLs or form values.
import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { json } from 'node:stream/consumers'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'

const { port, mode, password } = await json(process.stdin)
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535 && ['python', 'rust'].includes(mode))
const origin = 'https://127.0.0.1:' + port
const api = origin + '/api/v2/'
const auth = api + 'auth/'
const secret = () => randomBytes(24).toString('base64url')
const report = {
  engine,
  checks: [],
  limits: ['临时注册表和独立设备。触摸为浏览器模拟。未声明的能力只核对入口与请求。'],
}
const field = (root, name) => root.getByLabel(name, { exact: true })
const button = (root, name) => root.getByRole('button', { name, exact: true })
const menu = (page) => page.getByRole('button', { name: /用户账户菜单$/ })
const profile = (page) => page.getByRole('dialog', { name: '用户资料', exact: true })
const allowed = new Set(
  ['login', 'logout', 'password', 'register', 'recover', 'recovery-settings'].map((s) => auth + s),
)
let stage = 'start'
let browser
let device

function check(id, valid, scope) {
  stage = id
  const line = Number(new Error().stack.split('\n')[2].match(/account_pair\.mjs:(\d+):/)[1])
  assert.ok(valid)
  report.checks.push({ id, scope, ...device, check: 'scripts/frontend_acceptance/account_pair.mjs:' + line })
}

async function fixture(touch, run) {
  const viewport = touch ? { width: 390, height: 844 } : { width: 1360, height: 840 }
  device = { viewport, input: touch ? 'touch' : 'mouse' }
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    viewport,
    hasTouch: touch,
  })
  context.setDefaultTimeout(10000)
  let blocked = 0,
    errors = 0
  const writes = []
  await context.route('**/*', (route) => {
    const req = route.request()
    if (
      new URL(req.url()).origin !== origin ||
      (req.method() !== 'GET' && !(req.method() === 'POST' && allowed.has(req.url())))
    ) {
      blocked++
      return route.abort()
    }
    if (req.method() !== 'GET') writes.push(req.url())
    return route.continue()
  })
  const page = await context.newPage()
  page.on('pageerror', () => errors++)
  await run(page, writes, touch ? (el) => el.tap() : (el) => el.click())
  check('FE3.account.scope', !errors && !blocked, '只向隔离服务发出预期写请求，页面没有未捕获错误')
  await context.close()
}
async function fillNew(page, replacement) {
  for (const label of ['新密码', '确认新密码']) await field(page, label).fill(replacement)
}
async function login(page, name, value, activate) {
  stage = 'login'
  await page.locator('#login-name').fill(name)
  await page.locator('#login-password').fill(value)
  const ready = page.waitForResponse(auth + 'session')
  await activate(button(page, '登录'))
  const session = await (await ready).json()
  assert.ok(session.authenticated && session.user.username === name)
  await page.locator('.workspace').waitFor()
  return session
}
async function openProfile(page) {
  await menu(page).click()
  await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
  await profile(page).waitFor()
}
async function account(page, writes, activate) {
  await page.goto(origin)
  const first = await login(page, 'admin', password, activate)
  await openProfile(page)
  check(
    'W03-078',
    (await profile(page).locator('dd').allTextContents()).join('|') ===
      ['admin', '平台管理员', '用户名 / 密码', first.workspace.label].join('|') &&
      !(await profile(page).getByRole('textbox').count()),
    '本人用户名、角色、登录方式和工作区与身份响应相符，没有编辑入口',
  )
  if (mode === 'python') {
    const read = page.waitForResponse(auth + 'recovery-settings')
    await button(profile(page), '找回设置').click()
    const form = page.locator('.recovery-form')
    await form.getByText('当前方式 未设置', { exact: true }).waitFor()
    check(
      'W03-107',
      (await read).ok() && !(await form.locator('option[value="question"]').count()),
      '管理员没有仅问题选项，正确读取未设置',
    )
    const saved = page.waitForResponse(auth + 'recovery-settings')
    await button(form, '保存找回设置').click()
    const response = await saved
    const value = await field(form, '恢复码').inputValue()
    check(
      'W03-116',
      response.ok() &&
        (await response.json()).code === value &&
        !!value &&
        writes.filter((p) => p === auth + 'recovery-settings').length === 1,
      '仅恢复码设置提交一次，显示本次服务器返回的恢复码',
    )
    await button(page, '关闭找回设置').click()
    await openProfile(page)
    const again = page.waitForResponse(auth + 'recovery-settings')
    await button(profile(page), '找回设置').click()
    await form.getByText('当前方式 仅恢复码').waitFor()
    const state = await (await again).json()
    check(
      'W03-123',
      state.method === 'code' && !state.code && !(await field(form, '恢复码').count()),
      '关闭后重新打开，独立读回保存方式，不再返回或显示旧恢复码',
    )
    await button(page, '关闭找回设置').click()
    await openProfile(page)
  } else
    check(
      'FE3.recovery.unavailable',
      !first.accountRecovery && !(await button(profile(page), '找回设置').count()),
      '未声明找回设置时不展示入口',
    )
  await button(profile(page), '修改密码').click()
  await field(page, '当前密码').fill(password)
  const replacement = secret()
  await fillNew(page, replacement)
  const renewed = page.waitForResponse(auth + 'session')
  const response = page.waitForResponse(auth + 'password')
  await button(page, '修改密码').click()
  const second = await (await renewed).json()
  await menu(page).waitFor()
  check(
    'W03-097',
    (await response).ok() &&
      writes.filter((p) => p === auth + 'password').length === 1 &&
      second.authenticated &&
      first.user.id === second.user.id &&
      first.workspace.id === second.workspace.id &&
      !(await page.locator('.password-change-form').count()),
    '改密提交一次，重新核验同一身份和工作区，关闭原弹窗',
  )
  await menu(page).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await button(page, '登录').waitFor()
  const third = await login(page, 'admin', replacement, activate)
  check(
    'W03-097.readback',
    first.user.id === third.user.id && third.deviceId !== first.deviceId,
    '退出后使用新密码重新登录，身份一致且旧设备不复用',
  )
}
async function registration(page, writes, activate) {
  stage = 'registration'
  await page.goto(origin + '/?register=1')
  if (mode === 'rust') {
    await button(page, '登录').waitFor()
    check(
      'W03-163',
      new URL(page.url()).searchParams.get('register') === '1' &&
        !(await page.getByRole('link', { name: '注册账号' }).count()) &&
        !(await button(page, '创建账号').count()) &&
        !(await button(page, '忘记密码').count()) &&
        writes.length === 0,
      '未声明注册与凭据能力，保留参数，不提交注册或恢复请求',
    )
    return
  }
  await button(page, '创建账号').waitFor()
  const name = 'pair-user'
  await field(page, '用户名').fill(name)
  await fillNew(page, secret())
  const registered = page.waitForResponse(auth + 'register')
  await activate(button(page, '创建账号'))
  const result = await registered
  const code = await field(page, '恢复码').inputValue()
  check(
    'W03-015',
    result.status() === 201 && code.length > 0 && (await result.json()).code === code && writes.length === 1,
    '临时普通账号仅注册一次，页面展示与响应一致的单次恢复码',
  )
  await activate(button(page, '返回登录'))
  await button(page, '登录').waitFor()
  check(
    'W03-020',
    (await page.locator('#login-name').inputValue()) === name &&
      !(await field(page, '恢复码').count()) &&
      (await page.getByText('密码已设置，请登录。').isVisible()),
    '返回登录后保留用户名和成功提示并移除凭据',
  )
  async function recover(value) {
    await activate(button(page, '忘记密码'))
    await field(page, '用户名').fill(name)
    await field(page, '恢复码').fill(code)
    await fillNew(page, value)
    const response = page.waitForResponse(auth + 'recover')
    await activate(button(page, '设置密码'))
    return response
  }
  const next = secret()
  const recovered = await recover(next)
  await button(page, '登录').waitFor()
  check(
    'W03-033',
    recovered.ok() &&
      (await recovered.json()).accepted === true &&
      writes.length === 2 &&
      Object.keys(recovered.request().postDataJSON()).sort().join() === 'code,password,username',
    '仅凭恢复码完成一次找回，返回登录页，不自动登录',
  )
  const denied = await recover(secret())
  await page.getByRole('alert').waitFor()
  check(
    'W03-033.refusal',
    denied.status() === 403 &&
      !(await field(page, '新密码').inputValue()) &&
      !(await field(page, '确认新密码').inputValue()) &&
      writes.length === 3,
    '明确再次使用旧码被拒，清空两次密码输入，未自动重试',
  )
  await activate(button(page, '返回登录'))
  const identity = await login(page, name, next, activate)
  check(
    'W03-033.readback',
    identity.user.platformRole === 'user' && writes.length === 4,
    '一次性凭据失效，首次找回设置的新密码可登录普通账号',
  )
}
try {
  browser = await launchFixtureBrowser()
  report.browserVersion = browser.version()
  await fixture(false, account)
  await fixture(true, registration)
} catch (error) {
  report.failed = stage
  report.line = Number(error.stack?.match(/account_pair\.mjs:(\d+):/)?.[1] || 0)
  report.kind =
    error instanceof assert.AssertionError
      ? 'assertion'
      : error.name === 'TimeoutError'
        ? 'timeout'
        : 'exception'
  process.exitCode = 1
} finally {
  await browser?.close()
  console.log(JSON.stringify(report))
}
