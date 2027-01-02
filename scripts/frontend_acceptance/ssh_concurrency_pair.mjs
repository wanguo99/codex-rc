// Both conflicts are real server decisions against one temporary target.
// Only the delivery of a credential read, a PATCH reply and two short-lived
// progress states are controlled on the corresponding device.
import assert from 'node:assert/strict'
import { button, field, fixture, pair, check } from './registry_fixture.mjs'
import { connections, dialog, hidden, list, once } from './ssh_detail.mjs'

function holdEdits({ credentials, root }) {
  const send = window.fetch
  const state = (window.holdEdits = {})
  const schedule = window.setTimeout
  window.setTimeout = (fn, ms, ...args) => {
    if (ms === 10000 && state.done) state.rescheduled = true
    return schedule(fn, ms, ...args)
  }
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href).href
    const res = await send.call(this, input, options)
    if (url === credentials && options.method === 'GET' && !state.first) {
      state.first = res.status
      state.signal = options.signal
      await new Promise((resolve) => (state.releaseKeys = resolve))
      if (options.signal.aborted) throw options.signal.reason
    }
    if (url === root && options.method === 'PATCH') {
      state.patch = res.status
      await new Promise((resolve) => (state.releasePatch = resolve))
      state.done = true
    }
    return res
  }
}

function progress({ root, list }) {
  const send = window.fetch
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href).href
    if (url === root + '/reconnect' && options.method === 'POST') window.phase = null
    const res = await send.call(this, input, options)
    if (options.method !== 'GET' || !res.ok || !window.phase || ![list, root + '/status'].includes(url))
      return res
    const data = await res.json()
    if (url === list) {
      if (data.items.length !== 1) throw new Error('Expected one fixture')
      data.items[0].connectionState = 'connecting'
    } else {
      if (data.state !== 'offline' || !data.manuallyDisconnected)
        throw new Error('Expected private manual disconnect')
      Object.assign(data, { state: 'connecting', manuallyDisconnected: false, progress: window.phase })
    }
    return Response.json(data)
  }
}

const settle = (page) =>
  page.waitForFunction(() => document.querySelector('button[aria-label="刷新连接列表"]')?.disabled === false)
let owner, peer
async function run(page, writes, activate) {
  const { targets, detail, close, panel } = await connections(page, activate)
  const [{ credentials, root, card, target, status }] = targets
  await activate(button(page, '连接管理'))
  await card.waitFor()
  await settle(page)
  await page.evaluate(holdEdits, { credentials, root })
  const [before] = await Promise.all([once(page, status), activate(button(card, '详情'))])
  const epoch = (await before.json()).connectionEpoch
  assert.ok(epoch)
  await page.waitForFunction(() => window.holdEdits.first === 200)
  await activate(button(detail, '改名'))
  const input = field(detail, '连接显示名')
  const label = 'unsaved-edit'
  await input.fill(label)
  await fixture(
    true,
    async (other, requests, tap) => {
      const second = await connections(other, tap)
      const [item] = second.targets
      assert.equal(item.root, root)
      await tap(button(other, '展开导航侧栏'))
      await tap(button(other, '连接管理'))
      await item.open()
      await tap(button(second.detail, '改名'))
      await field(second.detail, '连接显示名').fill('peer-update')
      const revision = target.configRevision
      function rename(r, value) {
        if (r.method() !== 'PATCH' || r.url() !== root) return false
        const body = r.postDataJSON()
        return body.label === value && body.expectedRevision === revision && Object.keys(body).length === 2
      }
      peer = (r) => rename(r, 'peer-update')
      const [saved] = await Promise.all([once(other, root, 'PATCH'), tap(button(second.detail, '保存名称'))])
      assert.ok(saved.ok() && (await saved.json()).configRevision === revision + 1)
      await item.card.getByText('peer-update', { exact: true }).waitFor()
      await second.close()
      owner = (r) => rename(r, label)
      const [rejected] = await Promise.all([once(page, root, 'PATCH'), activate(button(detail, '保存名称'))])
      await page.waitForFunction(() => !!window.holdEdits.releasePatch)
      const closeButton = button(detail, '关闭连接详情')
      assert.ok(await closeButton.isDisabled())
      await page.evaluate(() => {
        const x = window.holdEdits
        if (!x.signal.aborted) throw Error('Stale credential signal still active')
        document.activeElement.blur()
        x.releaseKeys()
        x.releasePatch()
      })
      await detail.getByRole('alert').waitFor()
      check(
        'W06-050',
        rejected.status() === 409 &&
          (await input.inputValue()) === label &&
          (await closeButton.evaluate((el) => !el.disabled && document.activeElement === el)) &&
          (await page.evaluate(() => window.holdEdits.rescheduled)),
        '另一真实隔离设备先改名，旧修订保存获 409。旧读取已中止，锁定解除后保留未保存值，失焦时回关闭按钮并重启状态轮询',
      )
      await close()
      await activate(button(panel, '刷新连接列表'))
      await card.getByText('peer-update', { exact: true }).waitFor()
      await settle(page)
      const confirm = dialog(page, '断开连接')
      const [asked] = await Promise.all([once(page, status), activate(button(card, '断开'))])
      assert.equal((await asked.json()).connectionEpoch, epoch)
      await confirm.waitFor()
      peer = (r) =>
        r.method() === 'POST' &&
        r.url() === root + '/disconnect' &&
        r.postDataJSON().connectionEpoch === epoch
      await item.disconnect()
      await settle(other)
      await other.evaluate(progress, { root, list })
      const join = button(item.card, '连接')
      for (const phase of ['checking', 'waiting']) {
        await other.evaluate((value) => (window.phase = value), phase)
        await tap(button(item.card, '详情'))
        await second.detail
          .getByText(phase === 'waiting' ? '等待设备上线' : 'SSH 已连接，正在检查 Codex', { exact: true })
          .waitFor()
        await second.close()
        await settle(other)
        assert.ok(await button(item.card, '断开').isEnabled())
        assert.equal(await join.isEnabled(), phase === 'waiting')
      }
      peer = (r) =>
        r.method() === 'POST' &&
        r.url() === root + '/reconnect' &&
        !!r.postDataJSON().operationId &&
        Object.keys(r.postDataJSON()).length === 1
      const [connected] = await Promise.all([once(other, root + '/reconnect', 'POST'), tap(join)])
      await item.card.locator('.device-state[data-state="online"]').waitFor()
      await settle(other)
      const { live } = await item.open()
      check(
        'W06-026',
        connected.ok() &&
          requests.length === 4 &&
          live.state === 'online' &&
          !!live.connectionEpoch &&
          live.connectionEpoch !== epoch,
        '仅对浏览器交付检查中和等待中进度，前者禁用连接，后者允许显式重连。实际服务仅收到一次重连并生成新代次',
      )
      await second.close()
      owner = (r) =>
        r.method() === 'POST' &&
        r.url() === root + '/disconnect' &&
        r.postDataJSON().connectionEpoch === epoch
      const [denied] = await Promise.all([
        once(page, root + '/disconnect', 'POST'),
        activate(button(confirm, '断开连接')),
      ])
      const feedback = card.getByRole('alert')
      await feedback.waitFor()
      const error = await denied.json()
      const message = await feedback.innerText()
      const [again] = await Promise.all([once(page, status), activate(button(card, '断开'))])
      const current = await again.json()
      check(
        'W06-035.refusal',
        denied.status() === 409 &&
          message.length > 0 &&
          (!error.requestId || message.includes(error.requestId)) &&
          current.state === 'online' &&
          current.connectionEpoch === live.connectionEpoch &&
          writes.length === 3,
        '确认时另一设备已重连，旧代次断开被拒且有反馈，再次核对取得新的在线代次',
      )
      await confirm.waitFor()
      await activate(button(confirm, '取消'))
      await hidden(confirm)
      check(
        'W06-035',
        writes.length === 3 && (await button(card, '断开').isEnabled()),
        '重查同一目标的新代次后确认仍可见，取消后未再写入，保持在线',
      )
    },
    (r) => !!peer && peer(r),
  )
}
await pair(() => fixture(false, run, (r) => !!owner && owner(r)))
