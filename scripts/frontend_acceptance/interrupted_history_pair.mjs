import assert from 'node:assert/strict'
import { api, origin, narrow, password, login, fixture, check, pair } from './registry_fixture.mjs'
import { step } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

function observe() {
  let current, previous
  const state = (window.gapRead = { sockets: 0, version: 0, status: [], sequence: 0 })
  const send = window.fetch,
    open = window.WebSocket
  window.WebSocket = class extends open {
    constructor(...args) {
      super(...args)
      current = this
      state.sockets++
      this.addEventListener('message', (event) => {
        if (JSON.parse(event.data).type === 'targets.changed' && current === this && previous !== this) {
          previous = this
          state.version++
          if (state.version === 2) state.restored = ++state.sequence
        }
      })
      this.addEventListener('close', () => (state.closed = ++state.sequence))
    }
  }
  window.announce = () => {
    // Controlled signal on a real device-bound socket. The service must not
    // be put into update mode or restarted to test read cancellation.
    current.dispatchEvent(
      new MessageEvent('message', { data: JSON.stringify({ type: 'service.updating', schemaVersion: 2 }) }),
    )
  }
  window.fetch = function (input, init) {
    const answer = send(input, init)
    if (!new URL(input, location.href).pathname.endsWith('/transcript')) return answer
    const item = { at: ++state.sequence, version: state.version }
    state.status.push(item)
    if (state.status.length !== 1) return answer
    return answer.then(async (reply) => {
      await reply.clone().arrayBuffer()
      item.complete = reply.ok
      await new Promise((done) => {
        window.releaseGapRead = done
        init.signal.addEventListener('abort', () => (state.cancelled = ++state.sequence), { once: true })
      })
      return reply
    })
  }
}
const reader = readerAccess()
async function run(page, writes, activate) {
  await page.addInitScript(observe)
  await page.goto(origin)
  const list = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await list).json()).items
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const path = reader.select(api + 'targets/' + encodeURIComponent(target), thread)
  const request = () =>
    page.waitForResponse(
      (r) => r.url() === path + '/transcript?archived=false' && r.request().method() === 'GET',
    )
  const read = async (response) => {
    const body = await response.json()
    assert.ok(
      response.ok() &&
        (await response.request().headerValue('x-rc-device')) === deviceId &&
        body.threadId === thread &&
        body.targetId === target &&
        body.epoch,
    )
    return {
      epoch: body.epoch,
      text: body.turns.flatMap((t) => t.items).find((i) => i.id === 'answer')?.text,
    }
  }
  const [first] = await Promise.all([request(), activate(row.locator('.thread-row'))])
  const previous = await read(first)
  await page.waitForFunction(() => window.gapRead.version === 1 && window.releaseGapRead !== undefined)
  const editor = page.locator('.composer textarea')
  await editor.fill('未发送的合成草稿')
  const next = request()
  await page.evaluate(() => window.announce())
  await page.waitForFunction(() => !!(window.gapRead.cancelled && window.gapRead.closed))
  await step('gap')
  await page.evaluate(() => window.releaseGapRead())
  const current = await read(await next)
  await page
    .locator('.chat .transcript')
    .getByText('alpha paired message recovered', { exact: true })
    .waitFor()
  const value = await page.evaluate(() => window.gapRead)
  const [old, fresh] = value.status
  check(
    'W22-116',
    value.status.length === 2 &&
      old.complete &&
      old.version === 1 &&
      value.cancelled < value.restored &&
      value.restored < fresh.at &&
      fresh.version === 2 &&
      current.epoch === previous.epoch &&
      previous.text === 'alpha paired message' &&
      current.text === 'alpha paired message recovered' &&
      (await editor.inputValue()) === '未发送的合成草稿' &&
      !writes.some((u) => u.endsWith('/messages')),
    '首个 H108 实际返回后延迟交付，在浏览器向真实 WSS 分派合成 service.updating。确认旧读取取消，真实重连 E04 后才有第二个同代次 H108；正文补回离线增量，草稿未发送。未触发更新或重启',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
