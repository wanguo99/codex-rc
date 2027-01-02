import assert from 'node:assert/strict'
import { api, origin, password, login, fixture, check, pair } from './registry_fixture.mjs'
import { step } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

function install() {
  const open = window.WebSocket,
    send = window.fetch,
    later = window.setTimeout
  let channel, first, empty, current, ready
  const snapshot = new Promise((done) => (ready = done))
  const state = (window.directoryAudit = { fault: true, failed: [], order: 0 })
  window.WebSocket = class extends open {
    constructor(...args) {
      super(...args)
      channel = this
      this.addEventListener('message', (e) => {
        if (!e.isTrusted) return
        const f = JSON.parse(e.data)
        if (f.type !== 'targets.changed') return
        const entries = Object.values(f.targets)
        if (entries.length === 1) {
          first ??= e.data
          current = e.data
          requestAnimationFrame(() => ready(f.targets))
        } else if (!entries.length) {
          empty = e.data
          state.absent = ++state.order
        }
      })
    }
  }
  // Observe scheduled and actually fired timers without altering their delay.
  window.setTimeout = function (fn, ms, ...args) {
    const beat = state.beat
    if (!beat?.watch || ms !== 250) return later.call(this, fn, ms, ...args)
    const timer = { order: ++state.order }
    beat.timers.push(timer)
    return later.call(
      this,
      () => {
        timer.fired = ++state.order
        fn(...args)
      },
      ms,
    )
  }
  window.replayPair = function (gap) {
    if (!empty || !first || !current || channel.readyState !== 1) throw new Error('Missing fixture versions')
    const a = Object.values(JSON.parse(first).targets),
      b = Object.values(JSON.parse(current).targets)
    if (a.length !== 1 || b.length !== 1 || a[0].epoch === b[0].epoch)
      throw new Error('Expected two versions')
    const beat = (state.beat = { timers: [], reads: [], watch: true })
    for (const data of [gap ? empty : first, current])
      channel.dispatchEvent(new MessageEvent('message', { data }))
    beat.watch = false
  }
  window.fetch = async function (input, init) {
    const path = new URL(input, location.href).pathname
    if (path === '/api/v2/targets' && state.beat) state.beat.reads.push(++state.order)
    const reply = await send(input, init)
    if (init.method !== 'GET') return reply
    if (state.fault && path === '/api/v2/targets') {
      const { items } = await reply.clone().json()
      if (!(await snapshot)[items[0].id]?.epoch) throw new Error('Expected one fixture target')
    } else if (state.fault && /\/(active-threads|threads)$/.test(path)) {
      await reply.clone().arrayBuffer()
      if (!reply.ok) throw new Error('Expected a real directory response')
      state.failed.push(path.split('/').at(-1))
      return new Response(JSON.stringify({ detail: '受控交付失败' }), {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
      })
    } else if (path === '/api/v2/targets' && state.hold) {
      await reply.clone().arrayBuffer()
      state.parked = ++state.order
      await new Promise((done) => (window.resume = done))
    }
    return reply
  }
}

const reader = readerAccess()
async function run(page, writes, activate) {
  await page.addInitScript(install)
  await page.goto(origin)
  const initial = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await initial).json()).items
  const base = api + 'targets/' + encodeURIComponent(target)
  const wait = (endpoint) =>
    page.waitForResponse(
      (r) => r.request().method() === 'GET' && new URL(r.url()).pathname === new URL(endpoint).pathname,
    )
  const fault = page.getByText('alpha · 会话暂不可用', { exact: true })
  await fault.waitFor()
  await page.waitForLoadState('networkidle')
  const state = () => page.evaluate(() => window.directoryAudit)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await page.evaluate(() => {
    window.directoryAudit.fault = false
    window.directoryAudit.hold = true
  })
  const offline = wait(api + 'targets')
  await step('offline')
  const response = await offline
  await page.waitForFunction(() => !!window.resume)
  const snapshot = await state()
  check(
    'W22-091.unavailable',
    snapshot.failed.join() === 'active-threads,threads' &&
      snapshot.absent < snapshot.parked &&
      response.ok() &&
      (await fault.isVisible()) &&
      !(await row.count()),
    'H052/H080 实际返回成功，仅在浏览器受控置为失败。真实空 E04 后仍保留同一目标的目录错误项，暂缓交付离线 H045',
  )
  await page.evaluate(() => {
    window.directoryAudit.hold = false
    window.resume()
  })
  await fault.waitFor({ state: 'detached' })
  const directory = () =>
    Promise.all([api + 'targets', base + '/active-threads', base + '/threads'].map(wait))
  const online = directory()
  await step('online')
  const fresh = await online
  const epoch = (await fresh[1].json()).epoch
  await row.waitFor()
  const thread = await row.getAttribute('data-thread-id')
  const url = reader.select(base, thread)
  async function replay(gap) {
    await page.waitForLoadState('networkidle')
    const reads = directory()
    await page.evaluate((gap) => window.replayPair(gap), gap)
    const [list, active, history] = await reads
    for (const r of [list, active, history])
      assert.ok(r.ok() && (await r.request().headerValue('x-rc-device')) === deviceId)
    await row.waitFor()
    await page.waitForLoadState('networkidle')
    const { beat } = await state()
    const first = beat.timers[0]
    return (
      beat.timers.length === 1 &&
      beat.reads.length === 1 &&
      first.order < first.fired &&
      first.fired < beat.reads[0] &&
      (await active.json()).epoch === epoch &&
      (await history.json()).epoch === epoch &&
      (await row.getAttribute('data-thread-id')) === thread
    )
  }
  check(
    'W22-097.earliest',
    await replay(true),
    '同连接回放已捕获的空 E04 和当前 E04，目标数量连续变化。只安排并触发首个 250ms 定时器，H045 一次并读回同号目录',
  )
  check(
    'W22-098.earliest',
    await replay(false),
    '同连接回放已捕获的旧 E04 和当前 E04，目标数量不变且代次两次变化。只安排并触发首个 250ms 定时器，H045 一次且 H052/H080 为真代次',
  )
  const transcript = wait(url + '/transcript')
  await activate(row.locator('.thread-row'))
  const body = await (await transcript).json()
  await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
  assert.ok(body.threadId === thread && body.epoch === epoch && !writes.some((u) => u.endsWith('/resume')))
}
await pair(() => fixture(false, run, reader.permit))
