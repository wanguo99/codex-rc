import assert from 'node:assert/strict'
import { generateKeyPairSync, randomBytes } from 'node:crypto'
import { isDeepStrictEqual } from 'node:util'
import { api, button, check, fixture, login, origin, pair, password, secret } from './registry_fixture.mjs'

const url = api + 'notifications'
const test = url + '/test'
function subscription() {
  const { publicKey } = generateKeyPairSync('ec', { namedCurve: 'prime256v1' })
  const { x, y } = publicKey.export({ format: 'jwk' })
  const point = Buffer.concat([Buffer.of(4), Buffer.from(x, 'base64url'), Buffer.from(y, 'base64url')])
  return {
    endpoint: 'https://web.push.apple.com/fixture-' + randomBytes(12).toString('hex'),
    keys: { auth: randomBytes(16).toString('base64url'), p256dh: point.toString('base64url') },
  }
}
function setup({ url, sub }) {
  const define = (obj, name, value) => Object.defineProperty(obj, name, { value, configurable: true })
  const registration = {
    active: true,
    pushManager: {
      async getSubscription() {
        return null
      },
      async subscribe() {
        return { endpoint: sub.endpoint, toJSON: () => ({ keys: sub.keys }) }
      },
    },
  }
  define(window, 'Notification', { permission: 'granted', requestPermission: async () => 'granted' })
  define(window, 'PushManager', class {})
  define(navigator, 'serviceWorker', {
    register: async () => registration,
    getRegistration: async () => registration,
  })
  const audit = (window.attempts = { log: [] })
  const original = window.fetch
  window.fetch = async (input, init) => {
    const path = new URL(input, location.href).href
    const send = path === url + '/test'
    if (!send && !(path === url && init.method === 'GET')) return original(input, init)
    audit.log.push(send ? 'POST' : 'GET')
    const reply = await original(input, init)
    audit.log.push(reply.status)
    if (send && audit.fault === 'hold') {
      await reply.clone().arrayBuffer()
      await new Promise((resolve) => (audit.finish = resolve))
      audit.done = true
    }
    if (send && audit.fault === 'lost') {
      await reply.arrayBuffer()
      throw new TypeError('Synthetic acknowledgement loss')
    }
    if (!send && audit.fault === 'read') {
      await reply.arrayBuffer()
      return Response.json({}, { status: 400 })
    }
    return reply
  }
}
async function run(touch) {
  const sub = subscription(),
    bark = secret()
  const changes = [{ subscription: sub }, { barkKey: bark }]
  let allowed = false
  const permit = (req) => {
    if (req.url() === url && req.method() === 'PUT' && changes.length)
      return isDeepStrictEqual(req.postDataJSON(), changes.shift())
    if (req.url() === test && req.method() === 'POST' && allowed) {
      allowed = false
      return isDeepStrictEqual(req.postDataJSON(), {})
    }
    return false
  }
  await fixture(
    touch,
    async (page, writes, activate) => {
      await page.addInitScript(setup, { url, sub })
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      if (touch) await activate(button(page, '展开导航侧栏'))
      await activate(button(page, '系统设置'))
      const panel = page.getByRole('dialog', { name: '系统设置' })
      const tab = (name) => panel.getByRole('tab', { name, exact: true })
      const area = panel.locator('.channels')
      const action = button(area, '发送测试通知')
      const wait = (path = url, method = 'GET') =>
        page.waitForResponse((r) => r.url() === path && r.request().method() === method)
      const open = async () => {
        const [r] = await Promise.all([wait(), activate(tab('通知'))])
        assert.ok(r.ok())
        return r.json()
      }
      assert.ok(!(await open()).enabled)
      const change = async (label) => {
        const [r] = await Promise.all([wait(url, 'PUT'), activate(button(area, label))])
        assert.ok(r.ok() && (await r.request().headerValue('x-rc-device')) === deviceId)
        return r.json()
      }
      assert.ok((await change('开启推送')).enabled)
      await area.getByLabel('Bark 设备密钥').fill(bark)
      const saved = await change('启用 Bark')
      assert.ok(saved.enabled && saved.bark && !changes.length)
      const status = area.getByRole('status')
      const send = async (key, fault = '') => {
        await page.evaluate((fault) => Object.assign(window.attempts, { log: [], fault }), fault)
        const count = writes.length
        allowed = true
        const [answer] = await Promise.all([wait(test, 'POST'), key ? action.press(key) : activate(action)])
        const channel = (await answer.json()).channel
        assert.ok(
          answer.ok() &&
            (await answer.request().headerValue('x-rc-device')) === deviceId &&
            channel === (fault === 'gone' ? 'bark' : 'web'),
        )
        const stopped = fault === 'hold' || fault === 'lost'
        if (fault === 'hold') {
          await page.waitForFunction(() => !!window.attempts.finish)
          await activate(tab('外观'))
          await area.waitFor({ state: 'detached' })
          await page.evaluate(() => window.attempts.finish())
          await page.waitForFunction(() => window.attempts.done)
        } else {
          const msg =
            fault === 'lost' || fault === 'read'
              ? '操作未确认'
              : fault === 'gone'
                ? 'Bark 已接收'
                : '系统推送服务已接收'
          await status.filter({ hasText: msg }).waitFor()
          await page.waitForFunction(() =>
            [...document.querySelectorAll('.channels button')].some(
              (el) => el.textContent.includes('发送测试通知') && !el.disabled,
            ),
          )
        }
        const events = await page.evaluate(() => window.attempts.log)
        return (
          !allowed &&
          writes.length === count + 1 &&
          writes.at(-1) === test &&
          isDeepStrictEqual(events, stopped ? ['POST', 200] : ['POST', 200, 'GET', 200])
        )
      }
      if (touch) {
        check('W24-281', await send(), '触摸一次，H041 在本机设备只提交一次空对象，收到 web 后再读 H038')
      } else {
        check('W24-280', await send(), '鼠标点击，H041 在本机设备只提交一次空对象，收到 web 后再读 H038')
        check(
          'W24-284',
          (await status.textContent()).includes('请查看本机通知') &&
            (await button(area, '移除 Bark').isVisible()),
          '已启用两种渠道。本地 Web Push 返回 201，展示本机通知提示。服务侧校验固定测试文案、空票据与无备用调用',
        )
        check('W24-282', await send('Enter'), '回车仅发一次 H041，回执后复核 H038')
        check('W24-283', await send('Space'), '空格仅发一次 H041，回执后复核 H038')
        check(
          'W24-290',
          (await send(null, 'lost')) && (await button(area, '关闭推送').isVisible()),
          '真实 H041 返回后受控丢弃回包，提示未确认，推送仍启用，未补发或追加读取',
        )
        check(
          'W24-291',
          (await send(null, 'read')) && !(await status.textContent()).includes('已接收'),
          'H041 成功，随后真实 H038 交付前受控改为拒绝。未确认替换先前成功提示',
        )
        check(
          'W24-289',
          (await send(null, 'hold')) && !(await area.count()),
          '仅延迟已完成的 H041，离开通知页后再交付。面板卸载，没有追加 H038',
        )
        const current = await open()
        assert.ok(current.enabled && current.bark)
      }
      check(
        'W24-287',
        (await send(null, 'gone')) &&
          (await button(area, '开启推送').isVisible()) &&
          (await button(area, '移除 Bark').isVisible()),
        '供应商隔离返回 ' +
          (touch ? '404' : '410') +
          '，服务删除匹配订阅并调用本地 Bark。H038 回读后仅保留 Bark，按钮同步',
      )
    },
    permit,
  )
}
await pair(async () => {
  await run(false)
  await run(true)
})
