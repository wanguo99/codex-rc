import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { setTimeout as wait } from 'node:timers/promises'
import { mode, narrow, button, fixture, pair, check, origin } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'
const socketPath = process.env.RC_PLAN_FIXTURE_SOCKET
delete process.env.RC_PLAN_FIXTURE_SOCKET
const s = {}
const python = mode === 'python'
const dialog = (name) => s.page.getByRole('dialog', { name, exact: true })
const changes = []
let next
function guard(req) {
  if (permit(s, req)) return true
  if (!next || !python || req.method() !== 'POST' || req.url() !== s.base + next) return false
  const fields = req.postDataJSON()
  const key = Object.keys(fields).join()
  if (
    next === '/disconnect'
      ? key !== 'connectionEpoch' || fields.connectionEpoch !== s.epoch
      : key !== 'operationId' || !fields.operationId
  )
    return false
  changes.push(next)
  next = null
  return true
}
async function tick() {
  assert.ok(socketPath?.endsWith('/plan.sock'))
  const socket = createConnection(socketPath)
  try {
    const done = once(socket, 'data', { signal: AbortSignal.timeout(8000) })
    socket.write('tick\n')
    assert.equal((await done)[0].toString(), 'ok')
  } finally {
    socket.destroy()
  }
}
async function hold() {
  const { page, base } = s
  const url = base + '/limits'
  await page.evaluate((url) => {
    if (new URL(url).origin !== location.origin) throw Error('unexpected scope')
    const original = window.fetch
    const gates = [0, 1].map(() => {
      let release
      const done = new Promise((resolve) => {
        release = resolve
      })
      return { done, release }
    })
    const state = (window.heldLimits = { attempts: 0, resume: (i) => gates[i].release() })
    window.fetch = async (...args) => {
      if (args[1]?.method !== 'GET' || new URL(args[0], location.origin).href !== url)
        return original(...args)
      const i = state.attempts++
      const response = await original(...args)
      if (i > 1) return response
      const value = await response.clone().json()
      if (!response.ok || !value.available || value.items[0].windows[0].usedPercent !== [91, 7][i])
        throw Error('unexpected limits')
      if (i === 0) {
        state.signal = args[1].signal
        state.held = true
      } else state.fresh = true
      await gates[i].done
      if (i === 0) state.returned = true
      return response
    }
  }, url)
  // The service caches from completion. Forward the second real request only
  // after that cache expires, even if the UI started its own timer sooner.
  const start = performance.now()
  await page.route(
    url,
    async (route) => {
      await wait(Math.max(0, 31000 - (performance.now() - start)))
      const request = route.request()
      if (
        request.method() !== 'GET' ||
        request.url() !== base + '/limits' ||
        new URL(request.url()).origin !== origin
      )
        return route.abort()
      await route.continue()
    },
    { times: 1 },
  )
  await wait(32000)
  await tick()
  await page.waitForFunction(() => window.heldLimits.held)
  assert.equal(await s.quota.getAttribute('title'), '额度 75% · 60%')
}
async function rotate() {
  const { page, activate, base, epoch, strip } = s
  const old = await strip.elementHandle()
  const panel = dialog('连接管理')
  const card = panel.locator('.environment-card').filter({ hasText: 'alpha' })
  if (narrow) {
    await activate(button(page, '返回会话列表'))
    await activate(button(page, '展开导航侧栏'))
  }
  await activate(button(page, '连接管理'))
  await card.locator('.device-state[data-state="online"]').waitFor()
  const [read] = await Promise.all([page.waitForResponse(base + '/status'), activate(button(card, '断开'))])
  assert.ok(read.ok() && (await read.json()).connectionEpoch === epoch)
  const confirm = dialog('断开连接')
  await confirm.waitFor()
  next = '/disconnect'
  const [offline] = await Promise.all([
    page.waitForResponse(base + next),
    activate(button(confirm, '断开连接')),
  ])
  await card.locator('.device-state[data-state="offline"]').waitFor()
  const before = await offline.json()
  assert.ok(offline.ok() && before.manuallyDisconnected && before.state === 'offline')
  await strip.waitFor({ state: 'detached' })
  await page.waitForFunction(() => window.heldLimits.signal.aborted)
  assert.ok(
    await page.evaluate(
      () => window.heldLimits.signal.reason?.name === 'AbortError' && !window.heldLimits.returned,
    ),
  )
  assert.ok(!(await old.evaluate((el) => el.isConnected)))
  const ready = page.waitForResponse(
    async (r) => r.url() === s.path + '/control' && r.ok() && (await r.json()).epoch !== epoch,
    { timeout: 30000 },
  )
  next = '/reconnect'
  const [online] = await Promise.all([page.waitForResponse(base + next), activate(button(card, '连接'))])
  await card.locator('.device-state[data-state="online"]').waitFor()
  const after = await online.json()
  assert.ok(
    online.ok() && ['online', 'connecting'].includes(after.state) && before.targetId === after.targetId,
  )
  const [current] = await Promise.all([
    page.waitForResponse(base + '/status'),
    activate(button(card, '详情')),
  ])
  const info = await current.json()
  assert.ok(
    current.ok() &&
      info.targetId === before.targetId &&
      info.connectionEpoch &&
      info.connectionEpoch !== epoch &&
      info.state === 'online',
  )
  await activate(button(dialog('连接详情'), '关闭连接详情'))
  await activate(button(panel, '关闭管理面板'))
  await panel.waitFor({ state: 'detached' })
  const row = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha refreshed', { exact: true }) })
  await row.waitFor({ state: 'attached' })
  if (!(await strip.isVisible())) await activate(row)
  const response = await ready
  const { epoch: renewed, thread, targetId } = await response.json()
  assert.ok(targetId === info.targetId && renewed === info.connectionEpoch && thread.id === s.id)
  await strip.waitFor()
  await page.waitForFunction(() => window.heldLimits.fresh)
  return renewed
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  if (!python) {
    check(
      'FE8.Rust.epoch.blocked',
      !s.usage.available && !(await s.quota.count()) && !s.writesOnly().length,
      'Rust 额度占位，缺少真实限额的旧代次响应，未进入可用额度换代步骤',
    )
    return
  }
  await hold()
  const epoch = await rotate()
  assert.ok(!(await s.quota.count()))
  await page.evaluate(() => window.heldLimits.resume(0))
  await page.waitForFunction(() => window.heldLimits.returned)
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  )
  assert.ok(!(await s.quota.count()))
  await page.evaluate(() => window.heldLimits.resume(1))
  await s.quota.waitFor()
  check(
    'W20-068',
    epoch !== s.epoch &&
      changes.join() === '/disconnect,/reconnect' &&
      s.requests.filter((url) => url === s.base + '/limits').length === 3 &&
      (await s.quota.getAttribute('title')) === '额度 93% · 60%' &&
      (await page.evaluate(() => window.heldLimits.attempts === 2 && window.heldLimits.signal.aborted)),
    '同一设备手动断开并重连合成目标，旧代次在途读取已取消，延迟交付旧响应无回填，新代次重新核验同一会话后才显示新额度',
  )
}
await pair(() => fixture(narrow, run, guard))
