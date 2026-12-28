import assert from 'node:assert/strict'
import { api, origin, password, login, fixture, check, pair, mode } from './registry_fixture.mjs'
import { step } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

function install() {
  const watch = (window.retired = { order: 0, removed: 0 })
  const open = window.WebSocket,
    send = window.fetch
  window.WebSocket = class extends open {
    constructor(...args) {
      super(...args)
      this.addEventListener('message', (event) => {
        const frame = JSON.parse(event.data)
        if (
          frame.type === 'targets.changed' &&
          !Object.keys(frame.targets).length &&
          watch.armed &&
          !watch.removed
        )
          watch.removed = ++watch.order
      })
    }
  }
  const gate = new Promise((done) => (window.releaseOld = done))
  window.fetch = function (input, init) {
    const path = new URL(input, location.href).pathname
    if (path === '/api/v2/targets' && watch.armed && !watch.read) watch.read = ++watch.order
    const answer = send(input, init)
    const name = path.match(/\/(preferences|limits)$/)?.[1]
    if (!name || init.method !== 'GET' || watch[name]) return answer
    const entry = (watch[name] = {})
    init.signal.addEventListener(
      'abort',
      () => {
        entry.aborted = ++watch.order
        entry.direct = init.signal.reason?.name === 'AbortError'
      },
      { once: true },
    )
    return answer.then(async (reply) => {
      await reply.clone().arrayBuffer()
      entry.ready = ++watch.order
      await gate
      entry.delivered = ++watch.order
      return reply
    })
  }
}
const reader = readerAccess()
async function run(page, writes, activate) {
  await page.addInitScript(install)
  await page.goto(origin)
  const wait = (part) =>
    page.waitForResponse(
      (r) => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/' + part),
    )
  const responses = ['targets', 'preferences', 'limits', 'transcript'].map(wait)
  const first = Promise.all(responses)
  const { deviceId } = await login(page, 'admin', password, activate)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const [{ id: target }] = (await (await responses[0]).json()).items
  const content = page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
  const quota = page.locator('.session-status-bar .quota-control')
  const base = api + 'targets/' + encodeURIComponent(target)
  reader.select(base, thread)
  await activate(row.locator('.thread-row'))
  const initial = await first
  const [list, pref, limits, body] = await Promise.all(initial.map((r) => r.json()))
  assert.ok(
    target &&
      list.items.some((r) => r.id === target) &&
      pref.epoch === body.epoch &&
      pref.scope &&
      body.threadId === thread,
  )
  await content.waitFor()
  await page.waitForFunction(() => window.retired.preferences?.ready && window.retired.limits?.ready)
  assert.equal(await quota.count(), 0)
  const offline = wait('targets')
  await page.evaluate(() => (window.retired.armed = true))
  await step('offline')
  assert.ok((await offline).ok())
  await row.waitFor({ state: 'detached' })
  const state = await page.evaluate(() => window.retired)
  const cancelled = (entry) =>
    entry.ready < state.removed &&
    entry.direct &&
    entry.aborted > state.removed &&
    entry.aborted < state.read &&
    !entry.delivered
  assert.ok(cancelled(state.preferences) && cancelled(state.limits))
  const again = Promise.all(['preferences', 'limits', 'transcript'].map(wait))
  await step('online')
  await row.waitFor()
  if (!(await page.evaluate(() => history.state?.codexRcOpenSession)))
    await activate(row.locator('.thread-row'))
  const latest = await again
  const [fresh, current, reply] = await Promise.all(latest.map((r) => r.json()))
  await content.waitFor()
  const epoch = fresh.epoch
  assert.ok(
    epoch &&
      epoch !== body.epoch &&
      reply.epoch === epoch &&
      fresh.targetId === target &&
      fresh.scope === pref.scope,
  )
  for (const r of [...initial, ...latest])
    assert.ok(r.ok() && (await r.request().headerValue('x-rc-device')) === deviceId)
  if (mode === 'python') await quota.waitFor()
  await page.evaluate(() => window.releaseOld())
  await page.waitForFunction(() => window.retired.preferences.delivered && window.retired.limits.delivered)
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
  const selected = await page.evaluate(() => history.state?.codexRcOpenSession)
  check(
    'W22-094',
    selected?.threadId === thread &&
      selected.epoch === epoch &&
      selected.account === fresh.scope &&
      fresh.scope === pref.scope &&
      cancelled(state.preferences) &&
      !writes.some((u) => u.endsWith('/resume')),
    '旧 H073 暂缓，真实空 E04 到达后、离线 H045 派发前主动取消。换代新 H073 接管定位，迟到旧响应未回退',
  )
  if (mode === 'python')
    check(
      'W22-095',
      cancelled(state.limits) &&
        limits.items[0].windows[0].usedPercent === 12 &&
        current.items[0].windows[0].usedPercent === 35 &&
        (await quota.getAttribute('title')) === '额度 65%',
      '旧 H064 暂缓，E04 移除后比 H045 更早主动取消。换代实际重取原生用量，后到的旧值未覆盖新值',
    )
  else
    check(
      'W22-095.blocked',
      cancelled(state.limits) &&
        [initial[2], latest[1]].every((r) => r.headers()['x-rc-stub'] === 'true') &&
        [limits, current].every((r) => !r.available && !r.items.length) &&
        !(await quota.count()),
      'Rust 两代 H064 均明确占位。E04 移除后取消旧请求，迟到也不展示可用额度，未验证原生用量',
    )
}
await pair(() => fixture(false, run, reader.permit))
