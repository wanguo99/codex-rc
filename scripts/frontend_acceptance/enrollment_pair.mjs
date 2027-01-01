// Launched by enrollment_pair.py. Keep the child pipe private and never log a request or a credential.
import { readFileSync } from 'node:fs'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'

const { port, password, narrow, gesture, case: id, endpoint, secret } = JSON.parse(readFileSync(0, 'utf8'))
if (
  endpoint.address !== '127.0.0.1' ||
  ![port, endpoint.port].every((n) => Number.isInteger(n) && n > 0 && n <= 65535)
)
  throw new Error('Invalid loopback fixture')
const origin = 'https://127.0.0.1:' + port
const api = origin + '/api/v2/'
const viewport = narrow ? { width: 390, height: 844 } : { width: 1360, height: 840 }
const report = {
  engine,
  viewport,
  case: id,
  checks: [],
  limits: [
    '仅合成 Linux 固定主机。拦截页面等待信号并延后向组件交付真实 HTTP 回执，不模拟物理断网或 SSH 中止。',
  ],
}
const button = (root, name) => root.getByRole('button', { name, exact: true })
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
const activate = (locator) => (narrow ? locator.tap() : locator.click())
let browser,
  stage = 'open',
  blocked = 0,
  errors = 0,
  submissions = 0,
  policies = 0,
  valid = false,
  leaked = false
function check(suffix, ok, scope) {
  if (!ok) {
    stage = suffix
    throw new Error('Check failed')
  }
  const line = new Error().stack.split('\n')[2].match(/:(\d+):\d+\)?$/)[1]
  report.checks.push({
    id: id + '.' + suffix,
    scope,
    check: 'scripts/frontend_acceptance/enrollment_pair.mjs:' + line,
  })
}

try {
  browser = await launchFixtureBrowser()
  report.browserVersion = browser.version()
  const context = await browser.newContext({
    viewport,
    hasTouch: narrow,
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
  })
  context.setDefaultTimeout(15000)
  await context.route('**/*', (route) => {
    const req = route.request()
    const url = req.url()
    const post = req.method() === 'POST'
    let allowed =
      new URL(url).origin === origin && (req.method() === 'GET' || (post && url === api + 'auth/login'))
    if (url === api + 'enrollment-policy') policies++
    if (post && url === api + 'ssh-host-check') {
      const body = req.postDataJSON()
      allowed =
        body.address === endpoint.address &&
        body.port === endpoint.port &&
        body.linuxUser === endpoint.user &&
        Object.keys(body).sort().join() === 'address,linuxUser,port'
    }
    if (post && url === api + 'enroll-ssh') {
      submissions++
      const body = req.postDataJSON()
      valid =
        !!req.headers()['x-rc-device'] &&
        body.address === endpoint.address &&
        body.port === endpoint.port &&
        body.linuxUser === endpoint.user &&
        body.credential?.method === 'password' &&
        body.credential.password === secret &&
        body.credential.remember === false &&
        !!body.credential.operationId
      allowed = valid && submissions === 1
    }
    if (allowed) return route.continue()
    blocked++
    return route.abort()
  })
  await context.addInitScript(() => {
    const original = window.fetch.bind(window)
    const released = new Promise((resolve) => {
      window.releaseEnrollment = resolve
    })
    window.fetch = async (url, init) => {
      if (url !== '/api/v2/enroll-ssh') return original(url, init)
      // Deliver an authentic late reply even after the local consumer stopped waiting.
      window.enrollmentSignal = init.signal
      const response = await original(url, { ...init, signal: undefined })
      const status = await response.clone().json()
      await released
      window.deliveredEnrollment = {
        status: response.status,
        empty: status.catalogEmpty === true,
        bound: !!status.targetId && status.targetId === status.binding?.targetId && status.state === 'online',
        stub: response.headers.get('X-RC-Stub') === 'true',
      }
      return response
    }
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(target, args) {
        if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw new Error('Unexpected socket')
        return Reflect.construct(target, args)
      },
    })
  })
  const page = await context.newPage()
  page.on('pageerror', () => errors++)
  page.on('console', (message) => {
    if (message.text().includes(secret) || message.text().includes(password)) leaked = true
  })
  page.on('response', (response) => {
    if (
      [api + 'enrollment-policy', api + 'ssh-host-check', api + 'enroll-ssh'].includes(response.url()) &&
      (!response.ok() || response.headers()['x-rc-stub'] === 'true')
    )
      report.unavailable = {
        route: response.url().slice(api.length),
        status: response.status(),
        stub: response.headers()['x-rc-stub'] === 'true',
      }
  })
  stage = 'login'
  await page.goto(origin + '/login')
  await page.locator('#login-name').fill('admin')
  await page.locator('#login-password').fill(password)
  await activate(button(page, '登录'))
  stage = 'policy'
  await activate(button(page, '添加 Codex 设备'))
  const form = dialog(page, '新增 SSH 连接')
  const panel = dialog(page, '连接管理')
  const close = button(form, '关闭新增连接')
  const address = form.getByLabel('主机 IP', { exact: true })
  const user = form.getByLabel('SSH 用户名', { exact: true })
  const credential = form.getByLabel('SSH 密码', { exact: true })
  await address.fill(endpoint.address)
  await user.fill(endpoint.user)
  await form.locator('summary').click()
  await form.getByLabel('SSH 端口').fill(String(endpoint.port))
  await credential.fill(secret)
  stage = 'dispatch'
  const sent = page.waitForRequest(api + 'enroll-ssh')
  await activate(button(form, '验证并连接'))
  await sent
  await page.waitForFunction(() => !!window.enrollmentSignal)
  check(
    'dispatch',
    valid &&
      submissions === 1 &&
      (await credential.inputValue()) === '' &&
      (await address.isDisabled()) &&
      (await button(form, '取消').isDisabled()) &&
      (await page.evaluate(() => !window.enrollmentSignal.aborted)),
    '只向固定回环主机送一次带设备和操作编号的登记，密码已清空，字段及底部取消禁用。',
  )
  const before = policies
  if (gesture === 'ready') {
    stage = 'ready'
    await page.evaluate(() => window.releaseEnrollment())
    await page.waitForFunction(() => !!window.deliveredEnrollment)
    const reply = await page.evaluate(() => window.deliveredEnrollment)
    check(
      'receipt',
      reply.status === 201 && reply.bound && !reply.stub,
      '主机在线且目标编号与绑定一致，无占位头。',
    )
    await form.waitFor({ state: 'detached' })
    const hint = panel.locator('.enrollment-notice')
    await hint.getByText('设备已就绪。').waitFor()
    const actions = hint.getByRole('button')
    const labels = (await actions.allTextContents()).map((s) => s.trim())
    check(
      'order',
      labels.join() === (reply.empty ? '新建会话,继续已有会话' : '继续已有会话,新建会话') &&
        (await actions.first().evaluate((el) => el.classList.contains('primary'))) &&
        (await actions.last().evaluate((el) => el.classList.contains('outline'))),
      '仅当服务明确目录为空时优先新建，其他情况优先继续。',
    )
    check('single', submissions === 1, '一次明确点击只登记一次，不创建原生会话。')
  } else {
    stage = 'dismiss'
    if (gesture === 'keyboard') await close.press('Escape')
    else if (gesture === 'backdrop') {
      const backdrop = page.locator('.modal-scrim').filter({ has: form })
      if (narrow) await backdrop.tap({ position: { x: 2, y: 2 } })
      else await backdrop.click({ position: { x: 2, y: 2 } })
    } else await activate(close)
    await form.waitFor({ state: 'detached' })
    check(
      'local',
      (await page.evaluate(() => window.enrollmentSignal.aborted)) &&
        /已停止等待.*核对结果/.test(await panel.innerText()),
      '关闭仅取消本次页面等待，提示核对登记结果。',
    )
    await activate(button(panel, '添加 Codex 设备'))
    check(
      'clear',
      (await address.inputValue()) === '' &&
        (await user.inputValue()) === '' &&
        (await credential.inputValue()) === '',
      '重开时地址、用户名和密码为空。',
    )
    await user.fill('next-fixture')
    stage = 'late-result'
    await page.evaluate(() => window.releaseEnrollment())
    await page.waitForFunction(() => !!window.deliveredEnrollment)
    const reply = await page.evaluate(async () => {
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      return window.deliveredEnrollment
    })
    check('reply', reply.status === 201 && !reply.stub, '迟到回复为实际登记回执，排除占位与拒绝。')
    check(
      'owner',
      (await user.inputValue()) === 'next-fixture' &&
        (await user.isEnabled()) &&
        (await credential.inputValue()) === '' &&
        (await panel.locator('.enrollment-notice').count()) === 0,
      '旧回执未关闭新表单、覆盖输入或显示旧设备就绪。',
    )
    check('single', policies === before && submissions === 1, '未自动重读登记策略或重复登记。')
  }
  const stored = await page.evaluate(
    ([web, ssh]) =>
      [localStorage, sessionStorage].some((area) => {
        const data = JSON.stringify(area)
        return data.includes(web) || data.includes(ssh)
      }),
    [password, secret],
  )
  check('storage', !stored && !leaked, '回执到达后两类 Web Storage 未残留合成密码，页面控制台无明文。')
  check('boundaries', !blocked && !errors, '无额外写入、跨站网络请求或未捕获页面错误。')
} catch {
  report.failed = id + '.' + stage
  process.exitCode = 1
} finally {
  await browser?.close()
  console.log(JSON.stringify(report))
}
