// Only via settings_pair.py, two fresh local devices. The server transport
// is replaced there before any provider is configured.
import assert from 'node:assert/strict'
import { json } from 'node:stream/consumers'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'

const { port, mode, password } = await json(process.stdin)
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535 && ['python', 'rust'].includes(mode))
const origin = 'https://127.0.0.1:' + port
const api = origin + '/api/v2/'
const path = api + 'notifications'
const button = (root, name) => root.getByRole('button', { name, exact: true })
const report = {
  engine,
  checks: [],
  limits: [
    '临时空目录，设备均为浏览器模拟。Python 仅替换发送服务，不联系外部提供方。Rust 拒绝不计通道成功。',
  ],
}
let stage = 'start'
let profile
function check(id, ok, scope) {
  stage = id
  const line = Number(new Error().stack.split('\n')[2].match(/settings_pair\.mjs:(\d+):/)[1])
  assert.ok(ok)
  report.checks.push({
    id,
    scope,
    ...profile,
    check: 'scripts/frontend_acceptance/settings_pair.mjs:' + line,
  })
}

async function run(browser, touch) {
  const viewport = touch ? { width: 390, height: 844 } : { width: 1360, height: 840 }
  const activate = (el) => (touch ? el.tap() : el.click())
  profile = { viewport, input: touch ? 'touch' : 'mouse' }
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    viewport,
    hasTouch: touch,
  })
  context.setDefaultTimeout(9000)
  let blocked = 0,
    errors = 0,
    sessions = 0
  const calls = []
  const updates = []
  const updatePath = api + 'admin/updates'
  const allowed = new Map([[api + 'auth/login', 'POST']])
  if (mode === 'python') {
    allowed.set(updatePath, 'POST')
    allowed.set(path, 'PUT')
    allowed.set(path + '/test', 'POST')
  }
  await context.route('**/*', (route) => {
    const req = route.request()
    const url = req.url()
    if (new URL(url).origin !== origin || (req.method() !== 'GET' && allowed.get(url) !== req.method())) {
      blocked++
      return route.abort()
    }
    if (url === updatePath) {
      updates.push(req.method())
      if (req.method() === 'POST') {
        const body = req.postDataJSON()
        if (
          body.action !== 'configure' ||
          body.target !== null ||
          body.settings?.strategy !== 'notify' ||
          body.settings?.confirmAutomatic !== false ||
          body.settings?.channel !== 'stable'
        ) {
          blocked++
          return route.abort()
        }
      }
    }
    if (url === api + 'auth/session') sessions++
    if (url === path || url === path + '/test') calls.push(req.method())
    return route.continue()
  })
  const page = await context.newPage()
  page.on('pageerror', () => errors++)
  stage = 'login'
  await page.goto(origin)
  await page.locator('#login-name').fill('admin')
  await page.locator('#login-password').fill(password)
  const auth = page.waitForResponse(api + 'auth/session')
  await activate(button(page, '登录'))
  const { deviceId } = await (await auth).json()
  assert.ok(deviceId)
  await page.locator('.workspace').waitFor()
  stage = 'notice'
  const lookup = page.waitForResponse(path + '/open/*')
  await page.evaluate(() => {
    location.hash = 'notice=' + 'o'.repeat(32)
  })
  const expired = await lookup
  await page.waitForFunction(() => !location.hash)
  check(
    'W24-448',
    expired.status() === (mode === 'rust' ? 422 : 404) && (await page.locator('.workspace').isVisible()),
    '不可用票据清除，保留原工作台',
  )
  const prior = sessions
  stage = 'settings'
  if (touch) await activate(button(page, '展开导航侧栏'))
  await activate(button(page, '系统设置'))
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const action = (name) => button(panel, name)
  const send = action('发送测试通知')
  const key = panel.getByLabel('Bark 设备密钥')
  async function open() {
    stage = 'status'
    const response = page.waitForResponse(path)
    await activate(tab('通知'))
    const read = await response
    assert.equal(read.status(), 200)
    assert.equal(await read.request().headerValue('x-rc-device'), deviceId)
    return read
  }
  const read = await open()
  if (mode === 'rust') {
    await action('重新读取').waitFor()
    check(
      'W24-217',
      read.headers()['x-rc-stub'] === 'true' &&
        !(await key.count()) &&
        !(await action('开启推送').count()) &&
        !(await send.count()),
      'H038 占位只提供重新读取，不露出推送、密钥或测试入口',
    )
    const again = page.waitForResponse(path)
    await activate(action('重新读取'))
    assert.equal((await again).headers()['x-rc-stub'], 'true')
    await action('重新读取').waitFor()
    check(
      'H039-H041-blocked',
      calls.join() === 'GET,GET' && !(await send.count()),
      '显式重读一次，无通道提交或测试发送',
    )
  } else {
    await key.waitFor()
    check(
      'W24-279',
      !(await read.json()).bark && !(await send.count()) && (await action('启用 Bark').isDisabled()),
      '新设备无通道，不可发送测试',
    )
    await key.fill('  fixture-only  ')
    const changed = page.waitForResponse(path)
    await activate(action('启用 Bark'))
    const update = await changed
    const remove = action('移除 Bark')
    await remove.waitFor()
    const body = update.request().postDataJSON()
    check(
      touch ? 'W24-270' : 'W24-269',
      update.status() === 200 &&
        update.request().method() === 'PUT' &&
        Object.keys(body).join() === 'barkKey' &&
        body.barkKey === 'fixture-only' &&
        !(await key.count()) &&
        (await send.isVisible()) &&
        (await action('开启推送').isVisible()),
      '只提交去空白的合成键值，启用后隐藏输入并显示测试，不改系统推送',
    )
    for (const success of [true, false]) {
      stage = 'send'
      const result = page.waitForResponse(path + '/test')
      const status = page.waitForResponse(path)
      await activate(send)
      const delivered = await result
      assert.deepEqual(delivered.request().postDataJSON(), {})
      assert.equal((await delivered.json()).channel, success ? 'bark' : 'failed')
      await panel.getByText(success ? /Bark 已接收/ : /发送失败，请检查/).waitFor()
      const fresh = await status
      check(
        success ? 'W24-285' : 'W24-286',
        fresh.request().method() === 'GET' && (await fresh.json()).bark && (await remove.isVisible()),
        success ? '模拟接收后提示并复核通道' : '模拟提供方拒绝，提示失败并复核通道',
      )
    }
    const cleared = page.waitForResponse(path)
    await activate(remove)
    const receipt = await cleared
    assert.deepEqual(receipt.request().postDataJSON(), { barkKey: null })
    await key.waitFor()
    check(
      touch ? 'W24-274' : 'W24-273',
      !(await receipt.json()).bark && !(await send.count()) && !(await key.inputValue()),
      '只移除备用通道，无密钥回填',
    )
    await activate(tab('外观'))
    const final = await open()
    await key.waitFor()
    check(
      'H038-H041-sequence',
      !(await final.json()).bark && calls.join() === 'GET,PUT,POST,GET,POST,GET,PUT,GET',
      '重开核对已移除，所有提交单次派发',
    )
  }
  stage = 'policy'
  await activate(tab('更新'))
  const save = action('保存更新策略')
  const period = panel.getByLabel('版本检测周期')
  if (mode === 'python') {
    const initial = touch ? 'weekly' : 'daily'
    const next = touch ? 'monthly' : 'weekly'
    await period.waitFor()
    check(
      'H006',
      updates.join() === 'GET' && (await period.inputValue()) === initial,
      '独立登录读取当前策略，第二设备读到前一修订',
    )
    await period.selectOption(next)
    const saving = page.waitForResponse(updatePath)
    await activate(save)
    const response = await saving
    const body = response.request().postDataJSON()
    const status = await response.json()
    await panel.getByText('更新策略已保存', { exact: true }).waitFor()
    check(
      'W24-649',
      response.status() === 202 &&
        status.revision === body.operationId &&
        status.operationId === null &&
        status.period === next &&
        body.settings.period === next &&
        (touch ? !!body.settings.revision : body.settings.revision === null) &&
        updates.join() === 'GET,POST' &&
        (await period.inputValue()) === next,
      '单次保存，服务返回与新操作号相同的修订，未启动安装',
    )
  } else {
    await panel.getByRole('group', { name: '项目与反馈' }).waitFor()
    check(
      'H006-H007-blocked',
      !(await save.count()) && !(await period.count()) && !updates.length,
      '无管理更新能力，不读取或提交策略',
    )
  }
  await activate(action('关闭设置'))
  await panel.waitFor({ state: 'detached' })
  check(
    'FE2-guard',
    !errors && !blocked && prior === sessions,
    '无额外身份读取、意外写操作、外部请求或页面异常',
  )
  await context.close()
}
let browser
try {
  browser = await launchFixtureBrowser()
  report.browserVersion = browser.version()
  for (const mobile of [false, true]) await run(browser, mobile)
} catch (error) {
  report.failed = stage
  report.line = Number(error.stack?.match(/settings_pair\.mjs:(\d+):/)?.[1] || 0)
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
