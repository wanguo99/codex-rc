// The origin and device are real, disposable HTTPS fixtures. Only the browser's
// permission and push APIs are programmed here. No provider or real worker is used.
import assert from 'node:assert/strict'
import { generateKeyPairSync, randomBytes } from 'node:crypto'
import { isDeepStrictEqual as same } from 'node:util'
import { api, button, check, fixture, login, mode, origin, pair, password } from './registry_fixture.mjs'

const path = api + 'notifications'
const python = mode === 'python'
const activateKey = (element, key) => element.press(key)
const tick = (page) =>
  page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
function binding() {
  const { publicKey } = generateKeyPairSync('ec', { namedCurve: 'prime256v1' })
  const { x, y } = publicKey.export({ format: 'jwk' })
  const p256dh = Buffer.concat([
    Buffer.of(4),
    Buffer.from(x, 'base64url'),
    Buffer.from(y, 'base64url'),
  ]).toString('base64url')
  return {
    endpoint: 'https://web.push.apple.com/fixture-' + randomBytes(12).toString('hex'),
    keys: { auth: randomBytes(16).toString('base64url'), p256dh },
  }
}

// Configurable late browser operations must finish independently of the panel.
// Keep only an ordered list of API names and booleans, never browser key bytes.
function installBrowser(binding) {
  const state = (window.syntheticPush = { calls: [], key: [], permission: 'default' })
  const define = (target, name, value) => Object.defineProperty(target, name, { value, configurable: true })
  async function record(name) {
    state.calls.push(name)
    if (state.pause === name) {
      await new Promise((done) => {
        state.release = done
      })
      delete state.release
    }
    if (state.reject === name) throw new Error('synthetic refusal')
  }
  const notification = {
    get permission() {
      return state.permission
    },
    async requestPermission() {
      await record('permission')
      state.permission = state.grant
      return state.permission
    },
  }
  const registration = {
    get active() {
      return state.worker !== 'inactive'
    },
    pushManager: {
      async getSubscription() {
        await record('read')
        if (!state.prior) return null
        const bytes = state.prior === 'same' ? state.key : [0]
        return {
          options: state.prior === 'missing' ? {} : { applicationServerKey: Uint8Array.from(bytes) },
          async unsubscribe() {
            await record('remove')
            return true
          },
        }
      },
      async subscribe(options) {
        await record('subscribe')
        state.keyMatches =
          options.userVisibleOnly === true &&
          state.key.length > 0 &&
          String(options.applicationServerKey) === String(state.key)
        return {
          endpoint: binding.endpoint,
          toJSON() {
            state.calls.push('serialize')
            return state.noKeys ? {} : { keys: binding.keys }
          },
        }
      },
    },
  }
  const worker = {
    async getRegistration() {
      await record('registration')
      return state.worker === 'missing' ? undefined : registration
    },
  }
  const proto = Object.getPrototypeOf(navigator)
  state.reset = (options) => {
    Object.assign(
      state,
      {
        calls: [],
        prior: null,
        noKeys: false,
        pause: '',
        reject: '',
        permission: 'default',
        grant: 'granted',
        worker: 'active',
        keyMatches: false,
      },
      options,
    )
    define(window, 'Notification', notification)
    define(window, 'PushManager', function () {})
    define(navigator, 'serviceWorker', worker)
    if (options.missing === 'Notification') delete window.Notification
    if (options.missing === 'PushManager') delete window.PushManager
    if (options.missing === 'serviceWorker') {
      delete navigator.serviceWorker
      delete proto.serviceWorker
    }
  }
  state.reset({})
}

async function exercise(touch, page, writes, activate, subscription) {
  const requests = []
  page.on('request', (r) => {
    if (r.url() === path) requests.push(r.method())
  })
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  await page.evaluate(installBrowser, subscription)
  const reset = (settings = {}) => page.evaluate((settings) => window.syntheticPush.reset(settings), settings)
  const calls = () => page.evaluate(() => window.syntheticPush.calls.join())
  const paused = () => page.waitForFunction(() => typeof window.syntheticPush.release === 'function')
  const resume = async () => {
    await page.evaluate(() => window.syntheticPush.release())
    await tick(page)
  }
  if (touch) await activate(button(page, '展开导航侧栏'))
  await activate(button(page, '系统设置'))
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const local = panel.locator('.channels')
  const action = (name) => button(local, name)
  const start = action('开启推送'),
    stop = action('关闭推送'),
    test = action('发送测试通知'),
    retry = action('重新读取')
  const status = (text) => local.getByRole('status').filter({ hasText: text })
  const read = () => page.waitForResponse((r) => r.url() === path && r.request().method() === 'GET')
  const put = () => page.waitForResponse((r) => r.url() === path && r.request().method() === 'PUT')
  const leave = async () => {
    await activate(tab('外观'))
    await local.waitFor({ state: 'detached' })
  }
  async function open(enabled = false) {
    const [response] = await Promise.all([read(), activate(tab('通知'))])
    assert.equal(response.status(), 200)
    assert.equal(await response.request().headerValue('x-rc-device'), deviceId)
    if (!python) {
      await retry.waitFor()
      assert.equal(response.headers()['x-rc-stub'], 'true')
      return
    }
    assert.notEqual(response.headers()['x-rc-stub'], 'true')
    const state = await response.json()
    assert.equal(state.enabled, enabled)
    assert.equal(state.bark, false)
    await (enabled ? stop : start).waitFor()
    await page.evaluate(
      (key) => {
        window.syntheticPush.key = key
      },
      [...Buffer.from(state.publicKey, 'base64url')],
    )
  }
  await open()
  check(
    'W24-293',
    await panel.getByText('勿扰会话始终不推送。', { exact: true }).isVisible(),
    '通知页明确提示勿扰优先于账号推送范围',
  )
  if (!python) {
    check(
      'W24-217',
      !(await start.count()) && !(await stop.count()) && !(await test.count()) && (await retry.isVisible()),
      'Rust H038 明示占位，无订阅、关闭与测试按钮',
    )
    for (const [key, id] of [
      [null, touch ? 'W24-219' : 'W24-218'],
      ['Enter', 'W24-220'],
      ['Space', 'W24-221'],
    ]) {
      const before = requests.length
      const [response] = await Promise.all([read(), key ? activateKey(retry, key) : activate(retry)])
      await retry.waitFor()
      check(
        id,
        response.headers()['x-rc-stub'] === 'true' &&
          requests.length === before + 1 &&
          !(await test.count()) &&
          !(await calls()),
        '仅重读一次占位 H038，不申请权限、不创建订阅',
      )
    }
    check(
      'H039.blocked',
      !requests.includes('PUT') && !(await calls()),
      'Rust 未声明通道能力，真实设备推送写入及成功路径阻塞',
    )
    return
  }
  check(
    'W24-228',
    await local.getByText('本机设置即时生效，退出登录后清除。', { exact: true }).isVisible(),
    '展示设备设置即时生效与退出清理说明',
  )
  if (touch) {
    const fits = await local.evaluate((el) => {
      const input = el.querySelector('input')
      const box = el.getBoundingClientRect()
      return (
        el.scrollWidth <= el.clientWidth + 1 &&
        box.x >= 0 &&
        box.right <= innerWidth &&
        Math.abs(input.getBoundingClientRect().width - box.width) < 2 &&
        getComputedStyle(input).fontSize === '16px' &&
        [...el.querySelectorAll('small')].every(
          (node) => getComputedStyle(node).overflowWrap === 'anywhere',
        ) &&
        [...el.querySelectorAll('button')].every((button) => button.getBoundingClientRect().height >= 38) &&
        [...el.querySelectorAll('.channel')].every((node) => getComputedStyle(node).flexWrap === 'wrap')
      )
    })
    check('W24-229', fits, '390 像素触控布局无横溢，按钮高度、折行与输入字号实测符合要求')
  }
  await leave()
  check(
    'W24-222',
    !(await local.count()) && requests.join() === 'GET',
    '离开即卸载局部通知面板，无额外设备读写',
  )
  await open()
  check('W24-223', requests.join() === 'GET,GET', '再次进入重读同一设备，未沿用旧状态')
  for (const [missing, id] of [
    ['serviceWorker', 'W24-231'],
    ['PushManager', 'W24-232'],
    ['Notification', 'W24-233'],
  ]) {
    await leave()
    await reset({ missing })
    await open()
    check(
      id,
      (await start.isDisabled()) && (await local.getByText(/请使用 HTTPS/).isVisible()) && !(await calls()),
      '模拟缺少 ' + missing + '，禁止开启，未发起浏览器权限请求',
    )
  }
  await leave()
  await reset({ permission: 'denied' })
  await open()
  check(
    'W24-234',
    (await start.isDisabled()) &&
      (await local.getByText(/请先在系统设置中允许/).isVisible()) &&
      !(await calls()),
    '已拒绝通知时提示系统设置，禁用开启',
  )
  await leave()
  await reset()
  await open()
  for (const [settings, id] of [
    [{ reject: 'permission' }, 'W24-249'],
    [{ reject: 'subscribe' }, 'W24-250'],
    [{ noKeys: true }, 'W24-251'],
    [{ worker: 'missing' }, 'W24-242'],
    [{ worker: 'inactive' }, 'W24-243'],
    [{ grant: 'denied' }, 'W24-239'],
  ]) {
    await reset(settings)
    const before = requests.length
    await activate(start)
    const hint = settings.worker ? '通知服务尚未就绪' : settings.grant ? '未获得通知权限' : '操作未确认'
    await status(hint).waitFor()
    const expected = settings.worker
      ? 'permission,registration'
      : settings.noKeys
        ? 'permission,registration,read,subscribe,serialize'
        : settings.reject === 'subscribe'
          ? 'permission,registration,read,subscribe'
          : 'permission'
    check(
      id,
      requests.length === before &&
        (await calls()) === expected &&
        (await start.isDisabled()) === !!settings.grant,
      '浏览器模拟分支停在 ' + expected.split(',').at(-1) + '，提示' + hint + '，无 H039',
    )
  }
  await leave()
  await reset()
  await open()
  for (const [pause, id, expected] of [
    ['read', 'W24-252', 'permission,registration,read'],
    ['subscribe', 'W24-253', 'permission,registration,read,remove,subscribe'],
    ['remove', 'W24-776', 'permission,registration,read,remove'],
  ]) {
    await reset({ prior: 'wrong', pause })
    const before = requests.length
    await activate(start)
    await paused()
    await start.evaluate((el) => el.click())
    assert.ok(await start.isDisabled())
    await leave()
    await resume()
    check(
      id,
      (await calls()) === expected && requests.length === before && !(await local.count()),
      '在 ' + pause + ' 等待中退出，操作返回后不开始后续动作，无提交',
    )
    await open()
    assert.equal(requests.length, before + 1)
  }
  await reset({ grant: 'default' })
  await activate(start)
  await status('未获得通知权限').waitFor()
  check(
    'W24-240',
    (await calls()) === 'permission' && (await start.isEnabled()) && !requests.includes('PUT'),
    '暂未授权可再次申请，这次未登记通道',
  )
  async function enable(prior, key) {
    await reset({ prior })
    const before = requests.length
    const [reply] = await Promise.all([put(), key ? activateKey(start, key) : activate(start)])
    const body = reply.request().postDataJSON()
    assert.equal(await reply.request().headerValue('x-rc-device'), deviceId)
    assert.ok(reply.ok() && same(body, { subscription }) && (await reply.json()).enabled)
    assert.deepEqual(requests.slice(before), ['PUT'])
    await stop.waitFor()
    assert.ok((await test.isVisible()) && (await stop.isEnabled()))
    const actual = await calls()
    const replaced = prior && prior !== 'same'
    assert.equal(
      actual,
      'permission,registration,read,' + (replaced ? 'remove,' : '') + 'subscribe,serialize',
    )
    const id = { same: 'W24-245', wrong: 'W24-246', missing: 'W24-247' }[prior] ?? 'W24-244'
    check(
      id,
      await page.evaluate(() => window.syntheticPush.keyMatches),
      '浏览器模拟旧订阅 ' + (prior || '无') + '，核对真实 H038 公钥与 userVisibleOnly，调用顺序 ' + actual,
    )
    check(
      key === 'Enter' ? 'W24-237' : key === 'Space' ? 'W24-238' : touch ? 'W24-236' : 'W24-235',
      reply.status() === 200 && !(await local.getByRole('status').count()),
      '用户明确开启，真实 H039 确认，无过期提示',
    )
    return body
  }
  async function disable(options, key, expected, id) {
    await reset(options)
    const before = requests.length
    const [reply] = await Promise.all([put(), key ? activateKey(stop, key) : activate(stop)])
    assert.ok(
      reply.ok() &&
        !(await reply.json()).enabled &&
        same(reply.request().postDataJSON(), { subscription: null }),
    )
    await start.waitFor()
    await tick(page)
    check(
      id,
      same(requests.slice(before), ['PUT']) && !(await test.count()) && (await calls()) === expected,
      '清除当前设备的服务端订阅，浏览器只执行 ' + expected + '，未申请权限',
    )
  }
  const body = await enable(null)
  check(
    'W24-241',
    same(body, { subscription }) && (await calls()) === 'permission,registration,read,subscribe,serialize',
    '首次暂未授权后再次主动申请并获准，完成真实登记',
  )
  check(
    'W24-248',
    Object.keys(body.subscription).sort().join() === 'endpoint,keys' &&
      Object.keys(body.subscription.keys).sort().join() === 'auth,p256dh',
    'H039 仅发合成端点和两个订阅参数，服务端验证并接受',
  )
  check('W24-225', !(await local.getByRole('status').count()), '新操作不残留上次权限提示')
  check('W24-226', (await test.isEnabled()) && (await stop.isEnabled()), '确认后关闭和测试入口均可用')
  for (const label of ['待审批', '待回答', '任务完成', '执行异常']) {
    const box = panel.getByRole('checkbox', { name: label, exact: true })
    assert.ok(await box.isChecked())
    await activate(box)
  }
  check(
    'W24-278',
    (await test.isEnabled()) && !writes.includes(api + 'appearance'),
    '仅设备通道开启，取消四项账号类型草稿仍显示测试入口，未实际发送',
  )
  await leave()
  await reset({ missing: 'PushManager', worker: 'missing' })
  await open(true)
  assert.ok(await stop.isEnabled())
  await disable({ missing: 'PushManager', worker: 'missing' }, null, 'registration', 'W24-258')
  await leave()
  await reset()
  await open()
  await enable('same', 'Enter')
  await disable({ prior: 'same' }, 'Enter', 'registration,read,remove', 'W24-256')
  await enable('wrong', 'Space')
  await disable({ prior: 'same' }, 'Space', 'registration,read,remove', 'W24-257')
  await enable('missing')
  await disable({ prior: 'same' }, null, 'registration,read,remove', touch ? 'W24-255' : 'W24-254')
  await enable(null)
  await leave()
  await reset({ permission: 'denied' })
  await open(true)
  await disable({ permission: 'denied' }, null, 'registration,read', 'W24-259')
  check(
    'W24-260',
    (await calls()) === 'registration,read' && (await start.isDisabled()),
    '没有旧订阅仅清服务端，系统拒绝时不再申请',
  )
  await leave()
  await reset()
  await open()
  await enable(null)
  await reset({ prior: 'same' })
  const reject = async (route) => route.abort('failed')
  await page.route(path, reject, { times: 1 })
  const rejected = requests.length
  await activate(stop)
  await status('操作未确认').waitFor()
  check(
    'W24-261',
    (await stop.isEnabled()) && !(await calls()) && same(requests.slice(rejected), ['PUT']),
    '仅模拟关闭请求在浏览器中断，无服务端回包时按钮保留，不注销浏览器端',
  )
  await leave()
  await open(true)
  await disable({ prior: 'same', reject: 'remove' }, null, 'registration,read,remove', 'W24-262')
  check(
    'W24-227',
    (await status('操作未确认').isVisible()) && (await start.isEnabled()),
    '服务端已清除但本地注销异常，提示未确认并展示开启',
  )
  await enable(null)
  await reset({ prior: 'same', pause: 'read' })
  const [response] = await Promise.all([put(), activate(stop)])
  assert.ok(response.ok() && !(await response.json()).enabled)
  await paused()
  const count = requests.length
  await start.evaluate((el) => el.click())
  check(
    'W24-224',
    (await start.isDisabled()) && (await calls()) === 'registration,read' && requests.length === count,
    '注销未结束时重复点击禁用按钮，无额外派发',
  )
  await leave()
  await resume()
  check(
    'W24-263',
    (await calls()) === 'registration,read' && requests.length === count,
    '服务端确认清除，读取原浏览器订阅期间切出，放行后无 unsubscribe',
  )
  await reset()
  await open()
  check(
    'H039.readback',
    !(await test.count()) &&
      (await start.isEnabled()) &&
      writes.every((url) => url === path || url === api + 'auth/login'),
    '最后重开核对已清除，除登录和设备订阅外没有写操作',
  )
}

await pair(async () => {
  for (const touch of [false, true]) {
    const subscription = binding()
    const permit = (req) => {
      if (!python || req.url() !== path || req.method() !== 'PUT') return false
      const body = req.postDataJSON()
      return same(body, { subscription }) || same(body, { subscription: null })
    }
    await fixture(
      touch,
      (page, writes, activate) => exercise(touch, page, writes, activate, subscription),
      permit,
    )
  }
})
