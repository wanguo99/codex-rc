import { assert, button, component, test } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'

// Browser notifications, permission prompts, push endpoints and all network replies are synthetic.
const fixture = async (t, options = {}) => {
  const p = await component(t, phone)
  const state = { enabled: false, bark: false, publicKey: '-_8B', ...options.state }
  const history = []
  const controls = { channel: 'web', errors: [], ...options.controls }
  const ready = Promise.withResolvers()
  const delay = Promise.withResolvers()
  await p.route('**/api/v2/notifications**', async (route) => {
    const req = route.request()
    const method = req.method()
    const data = method === 'GET' ? null : req.postDataJSON()
    history.push({ method, data, device: req.headers()['x-rc-device'] })
    if (controls.hold === method) {
      ready.resolve()
      await delay.promise
    }
    if (controls.errors[0] === method) {
      controls.errors.shift()
      return route.fulfill({ status: 409, json: { detail: '合成失败' } })
    }
    if (method === 'PUT') {
      if ('barkKey' in data) state.bark = !!data.barkKey
      if ('subscription' in data) state.enabled = !!data.subscription
    }
    if (method === 'POST') {
      if (controls.expired) state.enabled = false
      return route.fulfill({ json: { channel: controls.channel } })
    }
    return route.fulfill({ json: state })
  })
  await p.evaluate(async (stub) => {
    const { bindSessionDevice, bindMutationReadiness } = await import('/src/api.ts')
    bindSessionDevice('inventory')
    bindMutationReadiness(() => true)
    window.trace = []
    window.stub = stub
    window.step = Promise.withResolvers()
    const mark = async (name) => {
      window.trace.push(name)
      if (window.stub.hold === name) await window.step.promise
      if (window.stub.throwAt === name) throw new Error('synthetic')
    }
    const manager = {
      async getSubscription() {
        await mark('get')
        if (stub.noExisting) return null
        return {
          options: { applicationServerKey: stub.oldKey ? new Uint8Array(stub.oldKey).buffer : null },
          unsubscribe: () => mark('unsubscribe'),
        }
      },
      async subscribe(options) {
        await mark('subscribe')
        window.received = [options.userVisibleOnly, ...options.applicationServerKey]
        return {
          endpoint: 'https://fixture.invalid/notification',
          toJSON: () => (stub.noKeys ? {} : { keys: { auth: 'fixture', p256dh: 'fixture', unused: true } }),
        }
      },
    }
    Object.defineProperty(window, 'Notification', {
      value: {
        permission: stub.permission ?? 'default',
        async requestPermission() {
          await mark('prompt')
          this.permission = stub.result ?? 'granted'
          return this.permission
        },
      },
      configurable: true,
    })
    Object.defineProperty(window, 'PushManager', { value: class {}, configurable: true })
    if (stub.noPush) delete window.PushManager
    if (stub.noNotification) delete window.Notification
    if (stub.insecure) Object.defineProperty(window, 'isSecureContext', { value: false })
    Object.defineProperty(navigator, 'serviceWorker', {
      configurable: true,
      value: {
        async getRegistration() {
          await mark('registration')
          if (!stub.noWorker) return { active: !stub.inactive, pushManager: manager }
        },
      },
    })
    if (stub.noWorkerAPI) {
      delete navigator.serviceWorker
      delete Navigator.prototype.serviceWorker
    }
    await window.mount('NotificationPanel.vue')
  }, options.stub ?? {})
  const panel = p.locator('.channels')
  return {
    p,
    panel,
    history,
    controls,
    ready: ready.promise,
    release: delay.resolve,
    trace: () => p.evaluate(() => window.trace),
    on: button(panel, '开启推送'),
    off: button(panel, '关闭推送'),
    add: button(panel, '启用 Bark'),
    remove: button(panel, '移除 Bark'),
    field: panel.getByLabel('Bark 设备密钥'),
    send: button(panel, '发送测试通知'),
    retry: button(panel, '重新读取'),
    status: panel.getByRole('status'),
  }
}
const activate = (item, key) => (['click', 'tap'].includes(key) ? item[key]() : item.press(key))
const enabled = (item) => item.and(item.page().locator(':enabled')).waitFor()

test('异步读取本机设置，读取失败只保留重试，恢复后不主动申请权限或订阅', async (t) => {
  const { p, panel, history, ready, release, retry, on, status, trace, send } = await fixture(t, {
    controls: { hold: 'GET', errors: ['GET', 'GET', 'GET', 'GET'] },
  })
  await ready
  // CHECK notify-panel-initial
  assert(await button(panel, '正在读取…').isDisabled())
  assert.equal(await panel.getByRole('button').count(), 1)
  release()
  // CHECK notify-panel-error
  await status.getByText(/操作未确认/).waitFor()
  for (const key of ['click', 'tap', 'Enter', 'Space']) {
    const response = p.waitForResponse('**/api/v2/notifications')
    await activate(retry, key)
    await response
    await tick(p)
    // CHECK notify-panel-retry
    assert.equal(history.at(-1).method, 'GET')
  }
  await on.waitFor()
  // CHECK notify-panel-readonly
  assert(history.length === 5 && history.every((h) => h.device === 'inventory' && h.method === 'GET'))
  assert.equal(await send.count(), 0)
  assert.deepEqual(await trace(), [])
  await gone(status)
})

test('安全上下文和设备能力不足时只禁用未开启的推送，保留 Bark', async (t) => {
  for (const stub of [
    { insecure: true },
    { noWorkerAPI: true },
    { noPush: true },
    { noNotification: true },
  ]) {
    const { p, history, on, field, trace } = await fixture(t, { stub })
    // CHECK notify-panel-unsupported
    await p.getByText(/请使用 HTTPS.*iPhone/).waitFor()
    assert(await on.isDisabled())
    assert(await field.isVisible())
    assert.deepEqual(await trace(), [])
    assert.equal(history.length, 1)
  }
  const { off, on, p } = await fixture(t, {
    state: { enabled: true },
    stub: { noPush: true, noWorker: true },
  })
  // CHECK notify-panel-unsupported-off
  await off.click()
  await on.waitFor()
  assert(await on.isDisabled())
  await p.getByText(/请使用 HTTPS/).waitFor()
})

test('浏览器拒绝授权后禁用重试，暂不允许时可重新申请，原已开启时仍可关闭', async (t) => {
  const blocked = await fixture(t, { stub: { permission: 'denied' } })
  // CHECK notify-panel-denied
  await blocked.panel.getByText(/请先在系统设置中/).waitFor()
  assert(await blocked.on.isDisabled())
  assert.deepEqual(await blocked.trace(), [])
  const active = await fixture(t, {
    state: { enabled: true },
    stub: { permission: 'denied', noExisting: true },
  })
  await active.off.tap()
  await active.on.waitFor()
  // CHECK notify-panel-denied-off
  assert(await active.on.isDisabled())
  assert.deepEqual(active.history.at(-1).data, { subscription: null })
  for (const result of ['default', 'denied']) {
    const page = await fixture(t, { stub: { result } })
    await page.on.click()
    // CHECK notify-panel-refusal
    await page.status.getByText('未获得通知权限。').waitFor()
    assert.equal(await page.on.isDisabled(), result === 'denied')
    assert.deepEqual(await page.trace(), ['prompt'])
    assert.equal(page.history.length, 1)
    if (result === 'default') {
      await page.p.evaluate(() => (window.stub.result = 'granted'))
      await page.on.click()
      // CHECK notify-panel-reprompt
      await page.off.waitFor()
    }
  }
})

test('未安装或未激活服务工作线程时提示刷新，授权后的本机异常与缺失订阅材料不写设置', async (t) => {
  for (const stub of [{ noWorker: true }, { inactive: true }]) {
    const { on, status, trace, history } = await fixture(t, { stub })
    await on.tap()
    // CHECK notify-panel-unready
    await status.getByText(/通知服务尚未就绪/).waitFor()
    assert.deepEqual(await trace(), ['prompt', 'registration'])
    assert.equal(history.length, 1)
  }
  for (const stub of [{ throwAt: 'prompt' }, { throwAt: 'subscribe' }, { noKeys: true }]) {
    const { on, status, history } = await fixture(t, { stub })
    await on.click()
    // CHECK notify-panel-failure
    await status.getByText(/操作未确认/).waitFor()
    assert.equal(history.length, 1)
  }
})

test('逐入口开启及关闭推送，按公钥识别旧订阅，先后端清除再注销浏览器订阅', async (t) => {
  for (const [key, stub] of [
    ['click', { noExisting: true }],
    ['tap', { oldKey: [251, 255, 1] }],
    ['Enter', { oldKey: [1, 2, 3] }],
    ['Space', {}],
  ]) {
    const { p, on, off, send, history, trace, ready, release, controls } = await fixture(t, { stub })
    await activate(on, key)
    // CHECK notify-panel-enable
    await off.waitFor()
    assert(await send.isVisible())
    const seen = await trace()
    // CHECK notify-panel-subscribe
    assert.deepEqual(await p.evaluate(() => window.received), [true, 251, 255, 1])
    // CHECK notify-panel-subscription-change
    assert.deepEqual(seen, [
      'prompt',
      'registration',
      'get',
      ...(['click', 'tap'].includes(key) ? [] : ['unsubscribe']),
      'subscribe',
    ])
    assert.deepEqual(history.at(-1), {
      method: 'PUT',
      data: {
        subscription: {
          endpoint: 'https://fixture.invalid/notification',
          keys: { auth: 'fixture', p256dh: 'fixture' },
        },
      },
      device: 'inventory',
    })
    controls.hold = 'PUT'
    await activate(off, key)
    await ready
    // CHECK notify-panel-disable
    assert.deepEqual(history.at(-1).data, { subscription: null })
    assert.deepEqual(await trace(), seen)
    release()
    await on.waitFor()
    await enabled(on)
    // CHECK notify-panel-local-clear
    assert.deepEqual(
      (await trace()).slice(seen.length),
      stub.noExisting ? ['registration', 'get'] : ['registration', 'get', 'unsubscribe'],
    )
    assert.equal(await send.count(), 0)
  }
})

test('一次操作在途时禁止重复触发，离开后不再发出新的保存或注销动作', async (t) => {
  for (const hold of ['get', 'subscribe']) {
    const { p, on, add, field, trace, history } = await fixture(t, { stub: { hold } })
    await field.fill('demo-only')
    await on.click()
    await p.waitForFunction((hold) => window.trace.includes(hold), hold)
    // CHECK notify-panel-busy
    assert((await on.isDisabled()) && (await add.isDisabled()))
    await on.evaluate((el) => el.dispatchEvent(new MouseEvent('click')))
    assert.equal((await trace()).filter((item) => item === 'prompt').length, 1)
    await p.evaluate(() => {
      window.mountedApp.unmount()
      window.step.resolve()
    })
    await tick(p)
    // CHECK notify-panel-disposed
    assert.equal(history.length, 1)
    if (hold === 'get') assert(!(await trace()).includes('subscribe'))
  }
  const { p, off, trace } = await fixture(t, { state: { enabled: true }, stub: { hold: 'get' } })
  await off.click()
  await p.waitForFunction(() => window.trace.includes('get'))
  await p.evaluate(() => {
    window.mountedApp.unmount()
    window.step.resolve()
  })
  await tick(p)
  // CHECK notify-panel-disposed-off
  assert(!(await trace()).includes('unsubscribe'))
})

test('Bark 密钥框掩码、长度边界、空白清理及移动控件不溢出', async (t) => {
  const { panel, p, field, add, send } = await fixture(t)
  await field.waitFor()
  // CHECK notify-panel-bark-field
  assert.deepEqual(await field.evaluate((el) => [el.type, el.autocomplete, el.maxLength]), [
    'password',
    'off',
    128,
  ])
  await panel.getByText(/api.day.app.*不含会话正文/).waitFor()
  await panel.getByText('本机设置即时生效，退出登录后清除。').waitFor()
  for (const [text, allowed] of [
    ['', false],
    ['abcdefg', false],
    ['a'.repeat(8), true],
    ['demo demo', false],
    ['demo-only_1', true],
    ['demo-only$1', false],
    ['abcdefg ', false],
    ['  demo-only  ', true],
    ['a'.repeat(128), true],
  ]) {
    await field.fill(text)
    // CHECK notify-panel-bark-valid
    assert.equal(await add.isEnabled(), allowed)
  }
  await field.focus()
  await p.keyboard.insertText('z')
  assert.equal((await field.inputValue()).length, 128)
  await p.setViewportSize({ width: 320, height: 620 })
  // CHECK notify-panel-narrow
  assert(
    await panel.evaluate(
      (el) =>
        el.scrollWidth <= el.clientWidth + 1 &&
        getComputedStyle(el.querySelector('input')).fontSize === '16px' &&
        Array.from(el.querySelectorAll('button')).every((b) => b.getBoundingClientRect().height >= 38),
    ),
  )
  assert.equal(await send.count(), 0)
})

test('四种激活方式分别写入和移除 Bark，成功后无需再保存系统设置', async (t) => {
  const { add, remove, field, send, history } = await fixture(t)
  for (const key of ['click', 'tap', 'Enter', 'Space']) {
    await field.fill('  demo-only_1 ')
    await activate(add, key)
    // CHECK notify-panel-bark-add
    await remove.waitFor()
    assert.equal(await field.count(), 0)
    assert.deepEqual(history.at(-1).data, { barkKey: 'demo-only_1' })
    await send.waitFor()
    await activate(remove, key)
    // CHECK notify-panel-bark-remove
    await field.waitFor()
    assert.deepEqual(history.at(-1).data, { barkKey: null })
    assert.equal(await field.inputValue(), '')
    assert(await add.isDisabled())
    assert.equal(await send.count(), 0)
  }
})

test('本机两个通道可并存，更新失败清空输入框，服务成功但本机注销失败时仍显示服务器状态', async (t) => {
  const { on, off, p, add, field, remove, send, trace, status, history } = await fixture(t, {
    state: { enabled: true },
    stub: { throwAt: 'unsubscribe' },
    controls: { errors: ['PUT'] },
  })
  await field.fill('demo-only')
  await add.click()
  await status.waitFor()
  // CHECK notify-panel-bark-reset
  assert.equal(await field.inputValue(), '')
  assert(await add.isDisabled())
  await field.fill('demo-only')
  await add.click()
  await remove.waitFor()
  await gone(status)
  // CHECK notify-panel-coexist
  assert(await off.isVisible())
  await off.click()
  await on.waitFor()
  // CHECK notify-panel-partial
  await status.getByText(/操作未确认/).waitFor()
  assert((await remove.isVisible()) && (await send.isVisible()))
  assert.deepEqual(await trace(), ['registration', 'get', 'unsubscribe'])
  assert.equal(history.length, 4)
  await remove.click()
  await field.waitFor()
  assert.equal(await send.count(), 0)
  assert.equal(await p.getByText('demo-only').count(), 0)
})

test('发送测试通知后区分渠道回执，再读本机状态并应用失效订阅变化', async (t) => {
  const { p, send, controls, on, history, status } = await fixture(t, {
    state: { enabled: true, bark: true },
  })
  for (const [key, channel, text] of [
    ['click', 'web', '系统推送服务已接收，请查看本机通知。'],
    ['tap', 'bark', 'Bark 已接收，请查看手机通知。'],
    ['Enter', 'failed', '发送失败，请检查通知权限或 Bark 密钥。'],
    ['Space', 'bark', 'Bark 已接收，请查看手机通知。'],
  ]) {
    controls.channel = channel
    controls.expired = channel === 'bark'
    const get = p.waitForResponse((r) => r.url().endsWith('/notifications') && r.request().method() === 'GET')
    await activate(send, key)
    // CHECK notify-panel-test-status
    await status.getByText(text).waitFor()
    await get
    await enabled(send)
    // CHECK notify-panel-test-reload
    assert.deepEqual(
      history.slice(-2).map((h) => [h.method, h.data]),
      [
        ['POST', {}],
        ['GET', null],
      ],
    )
    if (channel === 'bark') assert(await on.isVisible())
  }
})

test('测试在途时退出通知面板不追加状态读取，重复点击不重复提交', async (t) => {
  const { p, send, ready, release, history, off } = await fixture(t, {
    state: { enabled: true },
    controls: { hold: 'POST' },
  })
  const response = p.waitForResponse('**/notifications/test')
  await send.click()
  await ready
  // CHECK notify-panel-test-pending
  assert((await send.isDisabled()) && (await off.isDisabled()))
  await send.evaluate((el) => el.dispatchEvent(new MouseEvent('click')))
  await p.evaluate(() => window.mountedApp.unmount())
  release()
  await response
  await tick(p)
  // CHECK notify-panel-test-disposed
  assert.deepEqual(
    history.map((h) => h.method),
    ['GET', 'POST'],
  )
})

test('测试请求失败、发送后复查失败及关闭订阅失败统一提示，写请求均不自动重放', async (t) => {
  const { send, controls, off, history, status, trace } = await fixture(t, { state: { enabled: true } })
  // Vue starts the initial GET on mount. Its route may run after fixture() resolves.
  await enabled(send)
  assert.deepEqual(
    history.map((h) => h.method),
    ['GET'],
  )
  for (const [method, action] of [
    ['POST', send],
    ['GET', send],
    ['PUT', off],
  ]) {
    controls.errors.push(method)
    const before = history.length
    await action.click()
    await enabled(action)
    // CHECK notify-panel-test-error
    await status.getByText(/操作未确认/).waitFor()
    const requests = history.slice(before).map((h) => h.method)
    assert.deepEqual(requests, method === 'GET' ? ['POST', 'GET'] : [method])
    assert.deepEqual(controls.errors, [])
    assert(await off.isVisible())
  }
  assert.deepEqual(await trace(), [])
})
