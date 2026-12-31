// Invoked only by the registry pairing scripts with temporary, synthetic registry data.
// Keep all credentials in this process. Never print raw errors, URLs or form values.
import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { json } from 'node:stream/consumers'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'
import { heldResponse } from './held_response.mjs'
const { port, mode, password, narrow, syntheticSSH } = await json(process.stdin)
export { syntheticSSH }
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
const callerLocation = /\/((?:registry_fixture|[a-z0-9_]+_pair)\.mjs:(\d+)):/
let stage = 'start'
let browser
let device

function check(id, valid, scope) {
  stage = id
  const ref = new Error().stack.split('\n')[2].match(callerLocation)[1]
  assert.ok(valid)
  report.checks.push({ id, scope, ...device, check: 'scripts/frontend_acceptance/' + ref })
}

async function fixture(touch, run, permit = () => false) {
  const previous = device
  const viewport = touch ? { width: 390, height: 844 } : { width: 1360, height: 840 }
  device = { viewport, input: touch ? 'touch' : 'mouse' }
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    viewport,
    hasTouch: touch,
  })
  context.setDefaultTimeout(10000)
  let blocked = 0
  const errors = []
  const writes = []
  await context.route('**/*', (route) => {
    const req = route.request()
    if (
      new URL(req.url()).origin !== origin ||
      (req.method() !== 'GET' && !(req.method() === 'POST' && allowed.has(req.url())) && !permit(req))
    ) {
      blocked++
      const path = new URL(req.url()).pathname
      report.rejected = {
        method: req.method(),
        service: new URL(req.url()).origin === origin,
        route: path.match(/\/(reading|preferences|history-search|pending|seen|read|state)$/)?.[1] ?? 'other',
      }
      return route.abort()
    }
    if (req.method() !== 'GET') writes.push(req.url())
    return route.continue()
  })
  const page = await context.newPage()
  page.on('pageerror', (error) => errors.push(errorCategory(error)))
  await run(page, writes, touch ? (el) => el.tap() : (el) => el.click())
  if (errors.length || blocked) report.boundary = { errors: errors.length, blocked, categories: errors }
  check('FE3.account.scope', !errors.length && !blocked, '只向隔离服务发出预期写请求，页面没有未捕获错误')
  await context.close()
  device = previous
}
function errorCategory(error) {
  // Store only a fixed category. Browser messages can include sensitive input.
  return ['TypeError', 'AbortError', 'ReferenceError', 'SyntaxError'].includes(error.name)
    ? error.name
    : /ResizeObserver loop/i.test(error.message)
      ? 'resize'
      : /Load failed|NetworkError|Failed to fetch/i.test(error.message)
        ? 'load'
        : 'other'
}

async function fillNew(page, replacement) {
  for (const label of ['新密码', '确认新密码']) await field(page, label).fill(replacement)
}
async function login(page, name, value, activate) {
  stage = 'login'
  await page.locator('#login-name').fill(name)
  await page.locator('#login-password').fill(value)
  const ready = heldResponse(page.waitForResponse(auth + 'session'))
  await activate(button(page, '登录'))
  const session = await (await ready()).json()
  assert.ok(session.authenticated && session.user.username === name)
  await page.locator(session.mustChangePassword ? '.password-change-form' : '.workspace').waitFor()
  return session
}

async function pair(execute) {
  try {
    browser = await launchFixtureBrowser()
    report.browserVersion = browser.version()
    await execute()
  } catch (error) {
    report.failed = stage
    report.line = Number(error.stack?.match(callerLocation)?.[2] || 0)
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
}
export {
  api,
  narrow,
  auth,
  mode,
  password,
  origin,
  button,
  field,
  menu,
  profile,
  secret,
  login,
  fillNew,
  fixture,
  pair,
  check,
}

// Keep one-shot route matching in the browser driver. Removing a broad
// predicate route can otherwise release an unrelated context interception
// before its own guard has finished checking the request.
export const escapeURL = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

// Only fixed labels and non-negative counts belong in a failed probe report.
// Do not serialize response objects, URLs, form values or Playwright errors.
export function recordFailureCounts(counts) {
  const entries = Object.entries(counts)
  assert.ok(
    entries.every(
      ([name, value]) => /^[a-z][a-zA-Z]+$/.test(name) && Number.isSafeInteger(value) && value >= 0,
    ),
  )
  report.failureCounts = Object.fromEntries(entries)
}

// Report only the delay from arming the isolated account form to its native timeout.
export function recordAccountDeadline(expected, elapsed) {
  assert.ok([15000, 20000].includes(expected) && Number.isSafeInteger(elapsed) && elapsed >= expected)
  report.accountDeadlines ??= []
  report.accountDeadlines.push({ expected, elapsed })
}
