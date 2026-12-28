// Hold delivery of the first valid identity while a read-only observer checks
// the paired target list. This separates login recovery from the first WSS.
import assert from 'node:assert/strict'
import {
  auth,
  button,
  field,
  fixture,
  pair,
  login,
  origin,
  password,
  check,
  secret,
  syntheticSSH,
  menu,
  profile,
  fillNew,
} from './registry_fixture.mjs'
import { dialog, hidden, list, once } from './ssh_detail.mjs'

function watch(forced) {
  const socket = window.WebSocket
  const send = window.fetch
  const state = (window.ownerRecovery = { channels: [], quiet: false, ready: false })
  window.fetch = async function (input, init) {
    const reply = await send.call(this, input, init)
    if (String(input) === '/api/v2/auth/session' && reply.ok && !state.started) {
      const who = await reply.clone().json()
      if (who.authenticated && who.deviceId && !who.mustChangePassword) {
        state.started = true
        const deadline = performance.now() + 6500
        do {
          const response = await send.call(this, '/api/v2/targets', {
            credentials: 'same-origin',
            headers: { 'X-RC-Device': who.deviceId },
          })
          if (!response.ok) break
          const data = await response.json()
          const live = forced ? 'forced' : 'healthy'
          const other = forced ? 'stale' : 'manual'
          if (
            data.items.length === 2 &&
            data.items.some((t) => t.label === live && t.connectionState === 'online') &&
            data.items.some((t) => t.label === other && t.connectionState === (forced ? 'failed' : 'offline'))
          ) {
            state.ready = true
            break
          }
          await new Promise((done) => setTimeout(done, 200))
        } while (performance.now() < deadline)
        state.quiet = state.channels.length === 0
      }
    }
    return reply
  }
  window.WebSocket = new Proxy(socket, {
    construct(Target, args) {
      const [url, protocols] = args
      if (url !== 'wss://' + location.host + '/api/v2/events') throw new Error('Unexpected transport')
      const next = new Target(...args)
      const record = {
        bound:
          !!history.state?.rcDevice &&
          protocols?.[0] === 'codex-rc-v2' &&
          protocols?.[1] === 'device.' + history.state.rcDevice,
      }
      state.channels.push(record)
      state.end = () => next.close(4001)
      next.addEventListener('open', () => (record.open = next.protocol === 'codex-rc-v2'))
      next.addEventListener('message', (e) => {
        const msg = JSON.parse(e.data)
        if (msg.type === 'targets.changed' && msg.schemaVersion === 2) record.snapshot = true
      })
      next.addEventListener('close', () => (record.closed = true))
      return next
    },
  })
}

const ready = (page) => page.evaluate(() => window.ownerRecovery.ready && window.ownerRecovery.quiet)
const handshake = (page, n = 1) =>
  page.waitForFunction((min) => {
    const all = window.ownerRecovery.channels
    return all.length >= min && all.at(-1).snapshot && all.at(-1).open && all.at(-1).bound
  }, n)
async function change(page, current) {
  const form = page.locator('.password-change-form')
  await field(form, '当前密码').fill(current)
  await fillNew(form, secret())
  const [updated, identity] = await Promise.all([
    once(page, auth + 'password', 'POST'),
    once(page, auth + 'session'),
    field(form, '确认新密码').press('Enter'),
  ])
  assert.ok(updated.ok() && identity.ok())
  await page.locator('.workspace').waitFor()
  return identity.json()
}

async function voluntary(page, writes, activate) {
  await page.addInitScript(watch, false)
  await page.goto(origin)
  const initial = await login(page, 'admin', password, activate)
  check(
    'W06-174',
    (await ready(page)) && writes.length === 1,
    '登录后、首次事件握手前只读观察到可恢复目标已在线，手动断开目标仍离线，浏览器无连接写入',
  )
  await handshake(page)
  async function inspect() {
    const panel = dialog(page, '连接管理')
    const detail = dialog(page, '连接详情')
    const [res] = await Promise.all([once(page, list), activate(button(page, '连接管理'))])
    const entries = (await res.json()).items
    const active = entries.find((r) => r.label === 'healthy')
    const manual = entries.find((r) => r.label === 'manual')
    assert.ok(active.connectionState === 'online' && manual.connectionState === 'offline')
    async function review(entry) {
      const card = panel.locator('.environment-card').filter({ hasText: entry.label })
      const [reply] = await Promise.all([
        once(page, list + '/' + encodeURIComponent(entry.id) + '/status'),
        activate(button(card, '详情')),
      ])
      const data = await reply.json()
      await detail.locator('.connection-detail-state[data-state="' + data.state + '"]').waitFor()
      await activate(button(detail, '关闭连接详情'))
      await hidden(detail)
      return data
    }
    const first = await review(active)
    const second = await review(manual)
    assert.ok(
      first.connectionEpoch &&
        first.state === 'online' &&
        second.manuallyDisconnected &&
        second.state === 'offline',
    )
    await activate(button(panel, '关闭管理面板'))
    await hidden(panel)
    return first.connectionEpoch
  }
  const epoch = await inspect()
  assert.notEqual(epoch, syntheticSSH[0].previous)
  const [retained] = await Promise.all([once(page, auth + 'session'), page.reload()])
  await handshake(page)
  check(
    'W06-177',
    (await retained.json()).deviceId === initial.deviceId &&
      (await ready(page)) &&
      (await inspect()) === epoch &&
      writes.length === 1,
    '保留登录刷新工作台，同设备绑定握手收到快照，健康目标代次未变，手动断开仍生效',
  )
  await page.evaluate(() => window.ownerRecovery.end())
  await handshake(page, 2)
  check(
    'W06-178',
    (await page.evaluate(() => window.ownerRecovery.channels[0].closed)) &&
      (await inspect()) === epoch &&
      writes.length === 1,
    '主动结束本页事件通道后自动重新握手，仍使用同一已核验连接，未对手动断开目标发起重连',
  )
  await activate(menu(page))
  await activate(page.getByRole('menuitem', { name: '用户资料', exact: true }))
  await activate(button(profile(page), '修改密码'))
  const replaced = await change(page, password)
  await page.locator('.thread-row').filter({ hasText: 'healthy current' }).waitFor()
  check(
    'W06-176',
    replaced.authenticated &&
      replaced.user.id === initial.user.id &&
      replaced.deviceId !== initial.deviceId &&
      (await inspect()) === epoch &&
      writes.length === 2,
    '本人主动改密并重新签发设备，原有健康连接保持代次，未重连显式断开的设备',
  )
}
async function forced(page, writes, activate) {
  await page.addInitScript(watch, true)
  await page.goto(origin)
  const current = syntheticSSH[1].temporary
  const before = await login(page, 'forced-member', current, activate)
  assert.ok(
    before.mustChangePassword &&
      !(await page.locator('.workspace').count()) &&
      (await page.evaluate(() => !window.ownerRecovery.channels.length)),
  )
  const after = await change(page, current)
  await handshake(page)
  check(
    'W06-175',
    before.deviceId !== after.deviceId &&
      after.authenticated &&
      !after.mustChangePassword &&
      (await ready(page)) &&
      writes.length === 2,
    '首次改密前不开放工作台，改密后按新身份恢复已验证连接，另一合成目标的旧口令失效未阻断成功目标',
  )
}
await pair(async () => {
  await fixture(false, voluntary)
  if (syntheticSSH.length === 2) await fixture(false, forced)
})
