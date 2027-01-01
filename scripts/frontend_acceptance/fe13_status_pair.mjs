import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { setTimeout as wait } from 'node:timers/promises'
import { api, mode, narrow, button, fixture, pair, check, origin } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'
const socketPath = process.env.RC_PLAN_FIXTURE_SOCKET
delete process.env.RC_PLAN_FIXTURE_SOCKET
const s = {}
const extra = {}
assert.equal(mode, 'python')
const exact = (root, text) => root.getByText(text, { exact: true })
const row = (name) => s.page.locator('.thread-entry').filter({ has: exact(s.page, name) })
const model = (name) => s.strip.getByRole('button', { name: '模型与权限：' + name, exact: true })
const title = () => s.quota.getAttribute('title')
const quotaReads = []
let firstArrival
const guard = (req) => {
  if (permit(s, req) || permit(extra, req)) return true
  if (!extra.id || req.method() !== 'PATCH' || req.url() !== s.base + '/preferences') return false
  const { connectionEpoch, scope, revision, data } = req.postDataJSON()
  return (
    connectionEpoch === s.epoch &&
    !!scope &&
    Number.isSafeInteger(revision) &&
    Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
    !data.pins.length &&
    !data.manualOrder.length &&
    Object.keys(data.seen).length === 2 &&
    !!data.seen[s.id] &&
    !!data.seen[extra.id]
  )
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
async function select(name, path, id, expected) {
  const { page, activate, strip } = s
  const old = await strip.elementHandle()
  if (narrow) await activate(button(page, '返回会话列表'))
  const [resp] = await Promise.all([
    page.waitForResponse((r) => r.url() === path + '/control' && r.ok()),
    activate(row(name)),
  ])
  const { epoch, thread } = await resp.json()
  await model(expected).waitFor()
  assert.ok(
    epoch === s.epoch &&
      thread.id === id &&
      thread.model === expected &&
      !(await old.evaluate((el) => el.isConnected)),
  )
  assert.equal(await title(), '额度 75% · 60%')
}
async function observe(page) {
  page.on('response', (r) => {
    if (r.url().startsWith(api) && r.url().endsWith('/limits')) firstArrival ??= performance.now()
  })
  page.on('request', (req) => {
    if (req.url().startsWith(api) && req.url().endsWith('/limits')) quotaReads.push(performance.now())
  })
  // Only delay delivery after the real, successful control response. Never replace the payload.
  await page.addInitScript(() => {
    const read = window.fetch
    let release
    let gate = new Promise((resolve) => {
      release = resolve
    })
    window.observed = []
    window.usageAt = []
    window.resume = () => {
      gate = null
      release()
    }
    window.pause = () => {
      gate = new Promise((resolve) => {
        release = resolve
      })
    }
    window.fetch = async function (...args) {
      if (args[1]?.method === 'GET' && new URL(args[0], location.origin).pathname.endsWith('/limits'))
        window.usageAt.push(Date.now())
      const response = await read.apply(this, args)
      if (gate && response.ok && response.url.endsWith('/control')) {
        const snapshot = await response.clone().json()
        window.observed.push(snapshot.thread.model)
        await gate
      }
      return response
    }
  })
}
async function update() {
  const { page, base, epoch, id } = s
  const control = page.waitForResponse(
    async (r) => r.url() === s.path + '/control' && r.ok() && (await r.json()).thread.model === 'limited',
  )
  const ready = page.waitForResponse(async (r) => {
    if (!r.ok() || !(r.url().startsWith(base + '/threads?') || r.url() === base + '/active-threads'))
      return false
    const data = await r.json()
    return (
      data.epoch === epoch &&
      data.threads.some((t) => t.id === id && t.title === 'alpha changed' && t.model === 'limited')
    )
  })
  await page.evaluate(() => window.pause())
  await tick()
  await Promise.all([control, ready])
  await exact(page.locator('.chat-heading'), 'alpha changed').waitFor()
  await page.waitForFunction(() => window.observed.at(-1) === 'limited')
  assert.ok(await model('demo').isVisible())
  check(
    'FE13.status.held',
    (await model('demo').isEnabled()) && !(await model('limited').count()),
    '目录与标题已更新，新控制回复仍暂留，已核实的 demo 按钮仍可操作，未提前显示 limited',
  )
  await page.evaluate(() => window.resume())
  await model('limited').waitFor()
  check(
    'FE13.status.applied',
    (await model('limited').isEnabled()) && !(await model('demo').count()),
    '放行后更新为可操作的 limited，旧模型退场',
  )
}
async function refresh() {
  const { page, base, epoch, id } = s
  // The UI starts its interval on dispatch. The service caches from completion.
  // Delay only forwarding this GET until the independently timed service cache expires.
  assert.ok(firstArrival)
  await page.route(
    base + '/limits',
    async (route) => {
      await wait(Math.max(0, 31000 - (performance.now() - firstArrival)))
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
  const reply = page.waitForResponse(base + '/limits', { timeout: 46000 })
  await wait(32000 - (performance.now() - quotaReads[0]))
  const updated = page.waitForResponse(async (r) => {
    if (!r.ok() || !(r.url().startsWith(base + '/threads?') || r.url() === base + '/active-threads'))
      return false
    const data = await r.json()
    return data.epoch === epoch && data.threads.some((t) => t.id === id && t.title === 'alpha refreshed')
  })
  await tick()
  const [limits] = await Promise.all([reply, updated])
  await exact(page.locator('.chat-heading'), 'alpha refreshed').waitFor()
  await page.locator('.quota-control[title="额度 65% · 60%"]').waitFor()
  check(
    'W20-054',
    limits.ok() &&
      limits.request().method() === 'GET' &&
      (await limits.json()).items[0].windows[0].usedPercent === 35 &&
      quotaReads.length === 2 &&
      (await page.evaluate(
        () =>
          window.usageAt.length === 2 &&
          window.usageAt[0] >= window.firstSelect &&
          window.usageAt[1] - window.firstSelect >= 30000,
      )) &&
      (await title()) === '额度 65% · 60%' &&
      (await model('limited').isVisible()),
    '同一目标和代次切换两次会话，首次额度保持，保留选择且从首选操作至下一次读取至少 30 秒，第二次 GET 等待服务缓存自然过期后转发，目录更新和新额度同屏可见',
  )
}
async function archive() {
  const { page, base, activate, strip } = s
  if (narrow) await activate(button(page, '返回会话列表'))
  await page.getByRole('combobox', { name: '筛选类型', exact: true }).selectOption('status')
  const [result] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
    ),
    page.getByRole('combobox', { name: '筛选值', exact: true }).selectOption('archived'),
  ])
  await strip.waitFor({ state: 'detached' })
  assert.ok(result.ok() && !(await result.json()).threads.length)
}
async function run(page, writes, activate) {
  await observe(page)
  let empty = false
  await attach(s, page, writes, async (el) => {
    empty = !(await page.locator('.session-status-bar').count())
    await page.evaluate(() => {
      window.firstSelect = Date.now()
    })
    await activate(el)
  })
  s.activate = activate
  await page.waitForFunction(() => window.observed.length > 0)
  assert.ok(empty && (await model('demo').isVisible()))
  check(
    'FE13.status.catalog',
    (await model('demo').isDisabled()) && (await page.evaluate(() => window.observed[0] === 'demo')),
    '首次控制回复仍暂留，目录显示 demo 且模型按钮不可操作',
  )
  await page.evaluate(() => window.resume())
  // The initial directory text alone does not mean the first control has been accepted.
  // Allow any follow-up verification of that read to finish before changing the fixture.
  await s.strip.getByRole('button', { name: '模型与权限：demo', exact: true, disabled: false }).waitFor()
  check('FE13.status.initial', await model('demo').isEnabled(), '初始控制可用后才推进设置变更')
  await update()
  extra.id = await row('alpha history').getAttribute('data-thread-id')
  extra.base = s.base
  extra.path = s.base + '/threads/' + encodeURIComponent(extra.id)
  assert.ok(extra.id && extra.id !== s.id)
  await select('alpha history', extra.path, extra.id, 'demo-next')
  await select('alpha changed', s.path, s.id, 'limited')
  assert.equal(quotaReads.length, 1)
  await refresh()
  await archive()
  check(
    'W20-001',
    empty && !(await s.strip.count()) && quotaReads.length === 2,
    '未选择和空归档视图没有状态条，控制读取暂缓时按目录显示，目录变化后已读控制快照优先，同目标不同会话重建状态条',
  )
}
await pair(() => fixture(narrow, run, guard))
