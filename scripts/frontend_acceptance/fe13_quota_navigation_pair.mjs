// A second H064 is due immediately only if the same read survives the navigation.
// Keep the 10 s blank-thread test separate from this 30 s cache/ownership check.
import assert from 'node:assert/strict'
import { writeFileSync } from 'node:fs'
import { api, check, fixture, narrow, pair } from './registry_fixture.mjs'
import { reader, selectActive, signal } from './plan_fixture.mjs'

const mode = process.env.RC_QUOTA
const marks = process.env.RC_QUOTA_MARKS
delete process.env.RC_QUOTA
delete process.env.RC_QUOTA_MARKS
const events = { closes: 0, opens: 0, cuts: 0, navigations: 0 }
async function run(page, writes, activate) {
  const start = performance.now()
  const now = () => Math.round(performance.now() - start)
  page.on('websocket', (ws) => {
    if (!ws.url().endsWith('/events')) return
    ws.once('framereceived', () => {
      events.opens++
      events['open' + events.opens] = now()
    })
    ws.once('close', () => {
      events.closes++
      events.closed = now()
    })
  })
  // Measure dispatch in the page independently of Playwright event delivery.
  // Keep the original request-event thresholds and record both clocks on failure.
  await page.addInitScript(() => {
    const send = window.fetch.bind(window)
    const starts = (window.quotaDispatches = [])
    window.fetch = (input, init) => {
      const url = new URL(input instanceof Request ? input.url : input, location.href)
      if (url.origin === location.origin && url.pathname.endsWith('/limits')) starts.push(performance.now())
      return send(input, init)
    }
  })
  const reads = []
  page.on('request', (q) => {
    if (!q.url().endsWith('/limits')) return
    reads.push(q)
    events['request' + reads.length] = now()
  })
  page.on('response', (r) => {
    if (r.request().isNavigationRequest() && r.status() === 204) {
      events.navigations++
      events.cancelledAt = now()
    }
  })
  page.on('requestfailed', (q) => {
    if (q === reads[0]) events.cuts++
  })
  const ctx = await selectActive(page, activate)
  const same = (q, suffix) =>
    q.method() === 'GET' && q.url() === ctx.base + suffix && q.headers()['x-rc-device'] === ctx.deviceId
  const chip = page.locator('.session-status-bar .quota-control')
  const documentStart = await page.evaluate(() => performance.timeOrigin)
  assert.equal(reads.length, 1)
  const first = await reads[0].response()
  assert.equal(first?.status(), 200)
  assert.equal(await chip.count(), 0)
  events.trigger = now()
  if (mode === 'body') await signal('cut')
  else await page.evaluate(() => window.location.reload())
  const disconnected = mode === 'reconnect'
  if (disconnected) {
    // No manual refresh. Sample just before the gate, then check the exact second request time.
    await new Promise((resolve) => setTimeout(resolve, events.request1 + 29500 - now()))
    events.checked = now()
    check(
      'W20-057/066',
      events.closes === 1 &&
        events.opens === 2 &&
        events.closed > events.trigger &&
        events.open2 > events.closed &&
        events.cuts === 1 &&
        reads.length === 1 &&
        !(await chip.count()),
      '实时连接中断后重连，首条额度请求中断，刷新间隔内没有新额度请求和未确认值',
    )
  }
  // The workspace polls every 10 s. A 12 s deadline belongs to a single in-flight read.
  await page.locator('.session-status-bar .quota-control[title="额度 88%"]').waitFor({ timeout: 14000 })
  assert.equal(reads.length, 2)
  const result = await reads[1].response()
  const after = ctx.requests.slice(ctx.requests.indexOf(reads[1]) + 1)
  const pending = await after.find((q) => same(q, '/pending'))?.response()
  assert.ok(pending?.ok() && !pending.headers()['x-rc-stub'])
  const scope = await pending.json()
  const elapsed = events.request2 - events.request1
  events.elapsed = elapsed
  const starts = await page.evaluate(() => window.quotaDispatches)
  events.dispatches = starts.length
  if (starts.length === 2) events.dispatchInterval = Math.round(starts[1] - starts[0])
  const [a, b] = reads.map((request) => request.timing().startTime)
  if (a > 0 && b >= a) events.networkInterval = Math.round(b - a)
  check(
    'W20-052/059/061',
    reads.every((q) => same(q, '/limits')) &&
      result?.ok() &&
      !result.headers()['x-rc-stub'] &&
      (await result.json()).items[0].windows[0].usedPercent === 12 &&
      scope.targetId === ctx.target &&
      scope.epoch === ctx.epoch &&
      events.cuts === 1 &&
      events.navigations === Number(mode !== 'body') &&
      (await page.evaluate(() => performance.timeOrigin)) === documentStart &&
      (disconnected
        ? elapsed >= 30000 && elapsed < 43000
        : events.opens === 1 && !events.closes && elapsed < 12000) &&
      writes.every(
        (url) => url === api + 'auth/login' || url.includes('/reading?') || url.endsWith('/preferences'),
      ),
    '原页面同一设备同目标代次恢复额度和待办核验，显示剩余额度 88%，无额外操作',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
writeFileSync(marks, JSON.stringify(events), { flag: 'wx', mode: 0o600 })
