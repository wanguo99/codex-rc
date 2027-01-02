import assert from 'node:assert/strict'
import {
  api,
  auth,
  button,
  check,
  fixture,
  login,
  mode,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'

const endpoint = api + 'notifications'
function install(endpoint) {
  const flow = (window.observed = { reads: 0, attempts: 0 })
  const forbid = () => {
    flow.attempts++
    throw new Error('Unexpected notification operation')
  }
  Object.defineProperty(window, 'Notification', {
    value: { permission: 'default', requestPermission: forbid },
  })
  Object.defineProperty(window, 'PushManager', {
    value: class {
      subscribe() {
        return forbid()
      }
    },
  })
  Object.defineProperty(navigator, 'serviceWorker', { value: { register: forbid, getRegistration: forbid } })
  const native = window.fetch
  window.fetch = async (url, init) => {
    if (new URL(url, location.href).href !== endpoint) return native(url, init)
    flow.reads++
    const reply = await native(url, init)
    const fault = flow.next
    flow.next = null
    if (fault === 'incomplete' && reply.ok) {
      await reply.json()
      return Response.json({})
    }
    if (fault === 'pause')
      await new Promise((resolve) => {
        window.release = resolve
      })
    return reply
  }
}

async function run(touch) {
  await fixture(touch, async (page, writes, activate) => {
    const python = mode === 'python'
    const seen = []
    page.on('request', (req) => {
      if (req.url() === endpoint) seen.push(req.method())
    })
    await page.goto(origin)
    const { deviceId } = await login(page, 'admin', password, activate)
    await page.evaluate(install, endpoint)
    if (touch) await activate(button(page, '展开导航侧栏'))
    await activate(button(page, '系统设置'))
    const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
    const tab = (name) => panel.getByRole('tab', { name, exact: true })
    const channel = panel.locator('.channels')
    const retry = button(channel, '重新读取')
    const start = button(channel, '开启推送')
    const keyInput = channel.getByLabel('Bark 设备密钥', { exact: true })
    const failed = channel.getByRole('status').filter({ hasText: '操作未确认' })
    const state = () => page.evaluate(() => ({ ...window.observed }))
    const load = async (fault, action) => {
      const before = seen.length
      await page.evaluate((value) => {
        window.observed.next = value
        window.release = null
      }, fault)
      const [reply] = await Promise.all([page.waitForResponse(endpoint), action()])
      assert.equal(reply.status(), 200)
      assert.equal(await reply.request().headerValue('x-rc-device'), deviceId)
      assert.equal(reply.headers()['x-rc-stub'] === 'true', !python)
      if (fault === 'pause') {
        await page.waitForFunction(() => !!window.release)
        assert.ok(await button(channel, '正在读取…').isDisabled())
        assert.equal((await failed.count()) + (await start.count()) + (await keyInput.count()), 0)
        await page.evaluate(() => window.release())
      }
      if (python) {
        const data = await reply.json()
        assert.ok(
          data.enabled === false &&
            data.bark === false &&
            typeof data.publicKey === 'string' &&
            data.publicKey.length > 0,
        )
      }
      const ok = python && fault !== 'incomplete'
      await (ok ? start : retry).waitFor()
      if (!ok) await failed.waitFor()
      const { reads, attempts } = await state()
      assert.equal(attempts, 0)
      assert.equal(seen.length, before + 1)
      assert.equal(reads, seen.length)
      assert.ok(seen.every((m) => m === 'GET') && writes.every((path) => path === auth + 'login'))
      return ok
        ? (await keyInput.isVisible()) && !(await failed.count()) && !(await retry.count())
        : (await retry.isEnabled()) && !(await start.count()) && !(await keyInput.count())
    }
    await tab('通知').waitFor()
    assert.equal(seen.length + (await channel.count()), 0)
    const open = () => activate(tab('通知'))
    check(
      python ? 'W24-215' : 'W24-215.blocked',
      await load('', open),
      python
        ? '系统设置初开不请求 H038，首次进入通知页仅真实读取一次设备状态，显示推送与 Bark 控件，未申请权限或订阅'
        : '仅通知页首次读到设备绑定的 H038 占位，显示重新读取且不开放推送与 Bark',
    )
    const gestures = touch
      ? [[null, 'W24-219']]
      : [
          [null, 'W24-218'],
          ['Enter', 'W24-220'],
          ['Space', 'W24-221'],
        ]
    for (const [key, id] of gestures) {
      await activate(tab('外观'))
      await channel.waitFor({ state: 'detached' })
      // The service reply is inspected separately. Only the browser sees an incomplete view.
      const denied = await load(python ? 'incomplete' : '', open)
      if (!key)
        check(
          'W24-217',
          denied,
          python
            ? '真实 H038 后仅浏览器交付缺字段视图，提示操作未确认，只可重读'
            : '真实 H038 占位显示操作未确认，只可重读',
        )
      else assert.ok(denied)
      const trigger = async () => {
        if (!key) return activate(retry)
        await retry.focus()
        await retry.press(key)
      }
      const label = key || (touch ? '轻点' : '点击')
      check(
        python ? id : id + '.blocked',
        await load('pause', trigger),
        label +
          (python
            ? '后仅发送一次同设备 H038，读取时清除提示并锁定，确认后展开控件，没有权限和写操作'
            : '后只重读一次真实占位，等待中清除旧错误，返回后无通道入口、权限或写操作'),
      )
    }
  })
}
await pair(async () => {
  await run(false)
  await run(true)
})
