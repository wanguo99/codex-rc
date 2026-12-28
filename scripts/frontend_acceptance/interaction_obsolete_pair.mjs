// Never reply to a question. Each altered status is delivered locally only
// after the authorised GET succeeded and its original signal was cancelled.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  button,
  menu,
  narrow,
  fixture,
  origin,
  password,
  login,
  pair,
  check,
} from './registry_fixture.mjs'
import { stage, until, one } from './interaction_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const indexOnly = variant.startsWith('expired')
const row = (page, label) =>
  page.locator('.thread-entry').filter({ has: page.getByText(label + ' current', { exact: true }) })
const red = (p, label) => row(p, label).locator('.red-dot.big')
const shown = (p, label) =>
  p.locator('.interaction-window-stack').getByText(label + ' question?', { exact: true })
const tick = (p) =>
  p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))

function observe({ a, b, kind, status, earlier }) {
  const native = window.fetch
  const identify = (url) => (url.startsWith(a + '/') ? 'alpha' : url.startsWith(b + '/') ? 'beta' : null)
  const state = (window.expiredReads = { held: {}, arming: true })
  const json = (body, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href).href
    const name = identify(url)
    if (
      options?.method !== 'GET' ||
      !name ||
      !url.endsWith('/' + kind) ||
      (name === 'beta' && kind === 'pending')
    )
      return Reflect.apply(native, this, arguments)
    const first = state.arming && !state.held[name]
    const reply = await Reflect.apply(native, this, arguments)
    if (!reply.ok || !state.arming) return reply
    if (!first || state.held[name]) {
      if (earlier && state.held.alpha) await state.held.alpha.next.promise
      return reply
    }
    const item = (state.held[name] = {
      signal: options.signal,
      created: performance.now(),
      latch: Promise.withResolvers(),
      next: Promise.withResolvers(),
    })
    item.body = await reply.clone().json()
    await item.latch.promise
    item.delivered = true
    item.cancelled = item.signal.aborted
    if (name === 'beta') return reply
    if (earlier) return json(earlier)
    if (!item.cancelled) return reply
    return status ? json({ detail: 'Synthetic obsolete read.' }, status) : json(item.body)
  }
}
const inspect = (page, name) =>
  page.evaluate((name) => {
    const v = window.expiredReads.held[name]
    return (
      v?.body && {
        done: !!v.delivered,
        cancelled: v.cancelled,
        aborted: v.signal.aborted,
        reason: v.signal.reason?.name,
        invalidated: v.signal.reason?.status === 409 && v.signal.reason?.message === '登录会话已变化。',
        data: v.body,
        elapsed: performance.now() - v.created,
      }
    )
  }, name)
async function release(page, name) {
  await page.evaluate((name) => window.expiredReads.held[name].latch.resolve(), name)
  return until(async () => {
    const s = await inspect(page, name)
    return s.done && s
  })
}
const isIndex = (body, t) =>
  body?.complete &&
  body.epoch === t.epoch &&
  body.targetId === t.id &&
  one(body.items)?.threadId === t.thread &&
  one(one(body.items).pendingKeys) === t.key
const isDetail = (body, t) =>
  body?.epoch === t.epoch &&
  body.targetId === t.id &&
  body.threadId === t.thread &&
  one(body.pending)?.key === t.key &&
  one(one(body.pending).questions)?.question === t.name + ' question?'

async function setup(page, activate) {
  const records = []
  let versions
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const e = JSON.parse(payload)
      if (e.type === 'targets.changed' && e.schemaVersion === 2) versions = e.targets
    }),
  )
  page.on('response', (r) => {
    if (r.ok() && r.request().method() === 'GET' && /\/(pending|interactions)$/.test(r.url())) records.push(r)
  })
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const session = await login(page, 'admin', password, activate)
  const list = (await (await targets).json()).items
  assert.ok(list.length === 2 && list.every((x) => x.manageable && x.connectionState === 'online'))
  const view = async (id, kind) => {
    const base = api + 'targets/' + encodeURIComponent(id) + '/'
    const item = records.findLast(
      (r) =>
        r.url().startsWith(base) &&
        r.url().endsWith('/' + kind) &&
        r.request().headers()['x-rc-device'] === session.deviceId,
    )
    return item && item.json().catch(() => null)
  }
  const fresh = async (id) => view(id, 'pending')
  const snapshot = async (name, id = list.find((t) => t.label === name).id, label = name) => {
    await red(page, label).waitFor()
    const thread = await row(page, label).getAttribute('data-thread-id')
    return until(async () => {
      const body = await view(id, 'interactions')
      const t = {
        id,
        name,
        thread,
        epoch: versions?.[id]?.epoch,
        key: one(body?.pending)?.key,
        base: api + 'targets/' + encodeURIComponent(id),
      }
      return t.epoch && t.key && isDetail(body, t) && isIndex(await fresh(id), t) && t
    })
  }
  const a = await snapshot('alpha'),
    b = await snapshot('beta')
  assert.ok(a.id !== b.id && a.thread === b.thread)
  return { a, b, snapshot, fresh, current: (t) => versions[t.id]?.epoch === t.epoch }
}

async function leave(page, activate) {
  if (narrow) await activate(button(page, '展开导航侧栏'))
  await activate(menu(page))
  const signout = page.getByRole('menuitem', { name: '退出登录', exact: true })
  const actual = page.waitForResponse(api + 'auth/logout')
  await activate(signout)
  assert.ok((await actual).ok())
  await button(page, '登录').waitFor()
  const closed = await Promise.all(['alpha', 'beta'].map((name) => release(page, name)))
  await wait(250)
  check(
    'W18-784',
    closed.every(
      (c) => c.aborted && c.cancelled && c.elapsed < 13000 && (c.reason === 'AbortError' || c.invalidated),
    ) && !(await page.locator('.workspace, .interaction-dock').count()),
    '两个目标的 H091 真实回包分别在途，当前设备真实退出后两个信号均中止。迟到原题未恢复工作台，未测其他类型共享读取',
  )
}

async function rotate(page, state) {
  const { a, b, current, snapshot } = state
  await stage('offline')
  await row(page, 'alpha').waitFor({ state: 'detached' })
  const alpha = await until(async () => {
    const v = await inspect(page, 'alpha')
    return v.aborted && v
  })
  assert.ok(alpha.elapsed < 11000 && alpha.reason === 'AbortError' && !alpha.done)
  if (!indexOnly) {
    const beta = await release(page, 'beta')
    await shown(page, 'beta').waitFor()
    check(
      'W18-783',
      !beta.aborted &&
        !beta.cancelled &&
        isDetail(beta.data, b) &&
        current(b) &&
        (await red(page, 'beta').isVisible()),
      '相同原生会话和题号的两目标同时延迟交付 H091。仅断开 alpha，旧详情已中止，beta 原信号有效且题面可见。未枚举同目标全部等待者',
    )
  }
  const history = page.waitForResponse((r) => r.ok() && r.url().startsWith(a.base + '/threads?'))
  await Promise.all([stage('rotate'), history.then(() => stage('scan'))])
  const renewed = await snapshot('renewed', a.id)
  assert.ok(renewed.epoch !== a.epoch && renewed.thread === a.thread && current(b))
  await shown(page, 'renewed').waitFor()
  const old = await release(page, 'alpha')
  assert.ok(old.cancelled)
  await wait(250)
  const actual = page.waitForResponse(a.base + '/pending')
  await stage('verify')
  assert.ok(isIndex(await (await actual).json(), renewed))
  await tick(page)
  const intact =
    (await shown(page, 'renewed').isVisible()) &&
    !(await shown(page, 'alpha').count()) &&
    current(renewed) &&
    current(b) &&
    (await red(page, 'renewed').isVisible()) &&
    (await red(page, 'beta').isVisible()) &&
    !(await row(page, 'alpha').count()) &&
    !(await page.getByText(/Synthetic obsolete read|待处理列表未更新/).count()) &&
    !(await button(page, '登录').count())
  if (indexOnly)
    check(
      'W18-819',
      intact,
      '先读成功的 alpha 旧 H070 经真实断开与换代，新题已核验后受控迟交 ' +
        variant.slice(-3) +
        '；新 H070 仍可按真实事件验证，两端待办与登录均保留',
    )
  else
    check(
      'W18-786',
      intact,
      '旧代次 alpha H091 已取消。新代次重新核验后迟交' +
        (variant === 'denied' ? '受控 403' : '原成功题面') +
        '，旧题未替换新连接，当前目标和 beta 仍有待办。未检查组件内部异常对象',
    )
}

async function earlier(page, state) {
  const { a, b, snapshot, fresh } = state
  await stage('retire')
  await red(page, 'alpha').waitFor({ state: 'detached' })
  const empty = await fresh(a.id)
  assert.ok(empty.complete && empty.epoch === a.epoch && !empty.items.length)
  await stage('renew')
  const renewed = await snapshot('renewed', a.id, 'alpha')
  assert.equal(renewed.epoch, a.epoch)
  const next = await fresh(a.id)
  assert.ok(next.revision > empty.revision)
  await page.evaluate(observe, { a: a.base, b: b.base, kind: 'pending', earlier: empty })
  await stage('late')
  const row = await until(() => inspect(page, 'alpha'))
  assert.ok(isIndex(row.data, renewed) && row.data.revision >= next.revision)
  assert.equal((await release(page, 'alpha')).cancelled, false)
  await wait(300)
  const preserved =
    (await shown(page, 'renewed').isVisible()) &&
    (await red(page, 'alpha').isVisible()) &&
    (await red(page, 'beta').isVisible()) &&
    state.current(renewed) &&
    state.current(b)
  await page.evaluate(() => window.expiredReads.held.alpha.next.resolve())
  check(
    'W18-822',
    preserved,
    '主动退场后真实空索引，后续原会话收到新题，新完整索引已显示。下一次真实 H070 受控换回早先空页，暂缓后续读取时新红点未消失',
  )
}

async function run(page, writes, activate) {
  const state = await setup(page, activate)
  const { a, b } = state
  if (variant === 'earlier') await earlier(page, state)
  else {
    await page.evaluate(observe, {
      a: a.base,
      b: b.base,
      kind: indexOnly ? 'pending' : 'interactions',
      status: indexOnly ? Number(variant.slice(-3)) : variant === 'denied' ? 403 : 0,
    })
    await stage(indexOnly ? 'late' : 'burst')
    const ha = await until(() => inspect(page, 'alpha'))
    assert.ok(!ha.aborted && (indexOnly ? isIndex(ha.data, a) : isDetail(ha.data, a)))
    if (!indexOnly) {
      const hb = await until(() => inspect(page, 'beta'))
      assert.ok(!hb.aborted && isDetail(hb.data, b))
    }
    if (variant === 'logout') await leave(page, activate)
    else await rotate(page, state)
  }
  if (variant !== 'logout') {
    await stage('revoke')
    await row(page, variant === 'earlier' ? 'alpha' : 'renewed').waitFor({ state: 'detached' })
    await shown(page, 'beta').waitFor()
    assert.ok(await red(page, 'beta').isVisible())
  }
  assert.ok(writes.every((url) => url === api + 'auth/login' || url === api + 'auth/logout'))
}
await pair(() => fixture(narrow, run))
