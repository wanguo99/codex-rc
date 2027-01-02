import assert from 'node:assert/strict'
import { createConnection } from 'node:net'
import { runInNewContext } from 'node:vm'
import { fileURLToPath } from 'node:url'
import { readFileSync } from 'node:fs'
import {
  api,
  mode,
  narrow,
  origin,
  button,
  password,
  secret,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const settings = api + 'appearance',
  notifications = api + 'notifications'
export const notice = async (name) => {
  const socket = createConnection({ path: process.env.RC_NOTICE_SOCKET })
  socket.setTimeout(6000, () => socket.destroy(new Error('Fixture timeout')))
  socket.write(name + '\n')
  let result = ''
  for await (const part of socket) result += part
  assert.ok(result)
  return JSON.parse(result)
}
export const background = (page, hidden) =>
  page.evaluate((hidden) => {
    Object.defineProperties(document, {
      visibilityState: { configurable: true, value: hidden ? 'hidden' : 'visible' },
      hidden: { configurable: true, value: hidden },
    })
    document.dispatchEvent(new Event('visibilitychange'))
  }, hidden)

// Run the exact packaged worker. Its fetch goes through this temporary browser
// with the actual device and session. The platform display API is a recorder.
export function worker(opts) {
  const listeners = {}
  const self = {
    registration: { scope: origin + '/', ...opts.registration },
    clients: opts.clients,
    addEventListener: (kind, fn) => (listeners[kind] = fn),
  }
  runInNewContext(
    readFileSync(new URL('../../frontend/dist/sw.js', import.meta.url), 'utf8'),
    { self, fetch: opts.fetch, URL },
    { codeGeneration: { strings: false, wasm: false } },
  )
  return (kind, event) => {
    let task
    listeners[kind]({
      ...event,
      waitUntil(value) {
        assert.ok(!task)
        task = value
      },
    })
    assert.ok(task)
    return task
  }
}
function display(page, identity) {
  let ticket, drop, calls, status, shown
  const invoke = worker({
    registration: {
      showNotification: async (label, config) => {
        assert.ok(
          status === 200 &&
            label === 'Codex RC' &&
            config.data.ticket === ticket &&
            config.tag === (ticket || 'test'),
        )
        shown++
      },
    },
    fetch: async (path, init) => {
      assert.ok(++calls === 1 && path === '/api/v2/notifications' + (ticket ? '/open/' + ticket : ''))
      assert.ok(init.cache === 'no-store' && init.credentials === 'same-origin' && init.redirect === 'error')
      assert.ok(
        init.headers['X-RC-Device'] === identity.deviceId &&
          init.headers['X-RC-Notification-Check'] === (ticket ? 'display' : undefined),
      )
      status = await page.evaluate(
        async ({ path, init, identity }) => {
          const reply = await fetch(path, init)
          if (reply.ok) {
            const data = await reply.json()
            if (
              path.includes('/open/')
                ? data.target !== identity.target || data.thread !== identity.thread
                : !data.bark
            )
              return 0
          }
          return reply.status
        },
        { path, init, identity },
      )
      if (drop) throw new TypeError('Synthetic acknowledgement loss')
      return { ok: status === 200 }
    },
  })
  return async (value, code, expected, lost = false) => {
    ticket = value
    drop = lost
    status = shown = calls = 0
    const run = invoke('push', {
      data: { json: () => ({ ticket, body: 'test', device: identity.deviceId }) },
    })
    if (lost) await assert.rejects(run, TypeError)
    else await run
    return status === code && shown === expected && calls === 1
  }
}
export function loss(url) {
  const original = window.fetch
  let drop = false
  window.dropWrite = () => {
    drop = true
  }
  window.fetch = async (input, init) => {
    if (!drop || init.method !== 'PUT' || new URL(input, location.href).href !== url)
      return original(input, init)
    drop = false
    const r = await original(input, init)
    if (!r.ok) return r
    await r.arrayBuffer()
    throw new TypeError('Synthetic acknowledgement loss')
  }
}
export async function device(page, activate, arm, { keys = false } = {}) {
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  const channel = panel.locator('.channels')
  const wait = (method = 'GET') =>
    page.waitForResponse((r) => r.url() === notifications && r.request().method() === method)
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const show = async () => {
    const [r] = await Promise.all([wait(), activate(tab('通知'))])
    assert.ok(r.ok())
    return r
  }
  if (narrow) await activate(button(page, '展开导航侧栏'))
  await activate(button(page, '系统设置'))
  const r = await show()
  if (mode === 'rust') {
    await button(channel, '重新读取').waitFor()
    assert.ok((await r.headerValue('x-rc-stub')) === 'true' && !(await button(channel, '启用 Bark').count()))
  } else {
    assert.ok(!(await r.json()).bark)
    const input = channel.getByLabel('Bark 设备密钥')
    const toggle = async (on, key, lost = false) => {
      const value = on ? secret() : null
      if (on) await input.fill(value)
      arm(value)
      const el = button(channel, on ? '启用 Bark' : '移除 Bark')
      if (lost) await page.evaluate(() => window.dropWrite())
      const [reply] = await Promise.all([wait('PUT'), key ? el.press(key) : activate(el)])
      const state = await reply.json()
      assert.ok(reply.ok() && state.bark === on && !state.enabled && !Object.hasOwn(state, 'barkKey'))
      if (lost) {
        await channel.getByRole('status').filter({ hasText: '操作未确认' }).waitFor()
        const clear = !(await input.inputValue()) && (await el.isDisabled())
        await activate(tab('外观'))
        const restored = await show()
        await button(channel, '移除 Bark').waitFor()
        check(
          'W24-277',
          clear && (await restored.json()).bark,
          '真实 H039 完成后仅丢回包。状态未确认，输入清空，按钮禁用。重开 H038 读回启用且不回显密钥',
        )
      } else {
        await button(channel, on ? '移除 Bark' : '启用 Bark').waitFor()
        return on
          ? !(await input.count())
          : !(await input.inputValue()) && (await button(channel, '启用 Bark').isDisabled())
      }
    }
    if (keys) {
      check('W24-271', await toggle(true, 'Enter'), 'Enter 启用经 H039 确认。显示移除，密钥框撤下')
      check('W24-276', await toggle(false, 'Space'), '空格移除经 H039 确认。密钥框为空，启用按钮禁用')
      check('W24-272', await toggle(true, 'Space'), '空格启用经 H039 确认。密钥框撤下')
      check('W24-275', await toggle(false, 'Enter'), 'Enter 移除经 H039 确认。回到不可空白提交的初始界面')
    }
    await toggle(true, null, keys)
  }
  await activate(button(panel, '关闭设置'))
  await panel.waitFor({ state: 'detached' })
}
export function barkDevice(reader) {
  let change
  const arm = (value) => (change = { value })
  const permit = (req) => {
    if (req.url() !== notifications || req.method() !== 'PUT' || !change) return reader.permit(req)
    const body = req.postDataJSON()
    const ok = Object.keys(body).join() === 'barkKey' && body.barkKey === change.value
    change = undefined
    return ok
  }
  return { permit, arm }
}
async function run() {
  const reader = readerAccess()
  const bark = barkDevice(reader)
  let expected
  const permit = (req) => {
    if (req.url() !== settings || req.method() !== 'PUT' || !expected) return bark.permit(req)
    const change = expected
    expected = null
    const { revision, settings: body } = req.postDataJSON()
    return revision === change.revision && JSON.stringify(body.mutedSessions) === JSON.stringify(change.list)
  }
  await fixture(
    narrow,
    async (page, writes, activate) => {
      await page.addInitScript(loss, notifications)
      await page.goto(origin)
      const list = page.waitForResponse(api + 'targets')
      const { deviceId } = await login(page, 'admin', password, activate)
      const [{ id: target }] = (await (await list).json()).items
      await device(page, activate, bark.arm, { keys: true })
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      const thread = await row.getAttribute('data-thread-id')
      reader.select(api + 'targets/' + encodeURIComponent(target), thread)
      await activate(row.locator('.thread-row'))
      await page.getByLabel('会话消息输入', { exact: true }).waitFor()
      await activate(button(page, '当前会话更多操作'))
      const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
      const toggle = menu.getByRole('region', { name: '全部操作' }).locator('[data-action=mute]')
      if (!(await toggle.count())) await activate(button(menu, '展开全部操作'))
      const mute = async (on) => {
        const list = on ? [{ target, threadId: thread }] : [],
          revision = on ? 0 : 1
        expected = { list, revision }
        const [r] = await Promise.all([
          page.waitForResponse((r) => r.url() === settings && r.request().method() === 'PUT'),
          activate(toggle),
        ])
        if (r.ok()) {
          const next = await r.json()
          assert.ok(
            next.revision === revision + 1 &&
              JSON.stringify(next.settings.mutedSessions) === JSON.stringify(list),
          )
          await menu
            .locator('[data-action=mute][aria-pressed=' + on + ']')
            .first()
            .waitFor()
        }
        return r.status()
      }
      assert.equal(await toggle.getAttribute('aria-pressed'), 'false')
      if (mode === 'rust') {
        const rejected = await mute(true)
        await page.getByText('个人设置未确认保存，请重新打开设置核对。').first().waitFor()
        check(
          'W24-406.blocked',
          rejected === 422 &&
            (await toggle.getAttribute('aria-pressed')) === 'false' &&
            !writes.includes(notifications),
          'Rust H038 声明占位，H016 拒绝完整勿扰设置。页面未启用，不调用外发，不外推到票据',
        )
        return
      }
      await background(page, true)
      const show = display(page, { target, thread, deviceId })
      const first = await notice('issue')
      check(
        'W24-414',
        await show(first, 200, 1),
        '合成完成事件经真实投递逻辑生成票据，截获外发。构建内 sw.js 经本机浏览器发送 H040 display，同源、禁缓存及重定向，目标会话核对后模拟展示一次',
      )
      check(
        'W24-415',
        await show('', 200, 1),
        '空票据只访问 H038，同一设备，无 display 标头，禁缓存及重定向。模拟展示一次',
      )
      check(
        'W24-417',
        await show(first, 200, 0, true),
        '受控丢弃真实 H040 通过的回包，worker 事件拒绝，未展示，未重试',
      )
      assert.ok(await notice('before'))
      assert.equal(await mute(true), 200)
      check('W24-416', await show(first, 404, 0), '启用勿扰后 H040 真实拒绝旧票据，未调用模拟展示')
      assert.ok(await notice('during'))
      assert.equal(await mute(false), 200)
      assert.ok(await notice('drain'))
      const fresh = await notice('issue')
      check(
        'W24-406',
        fresh !== first &&
          (await show(first, 404, 0)) &&
          (await show(fresh, 200, 1)) &&
          writes.filter((url) => url === settings).length === 2,
        '同设备启用与解除勿扰 H016 均成功。两次变更分别淘汰在途事件，恢复投递均未外发。解除后旧票据仍为 404，新票据可展示。供应商与系统展示均隔离',
      )
    },
    permit,
  )
}
if (process.argv[1] === fileURLToPath(import.meta.url)) await pair(run)
