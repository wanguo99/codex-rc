// Two temporary authorizations share a native thread and RPC id. No decisions
// are sent. Every response originates at a loopback server on the same build.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { api, origin, password, login, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { stage, until } from './interaction_pair.mjs'
const variant = process.env.RC_TASK_SCENARIO

function observe(startup) {
  const raw = window.fetch
  const initial = Promise.withResolvers(),
    catalog = Promise.withResolvers()
  const info = (window.dual = { calls: [], release: initial.resolve, show: catalog.resolve })
  window.fetch = async function (input, options) {
    const parts = new URL(input, location.href).pathname.match(
      /^\/api\/v2\/targets\/([^/]+)\/(active-threads|threads|pending)$/,
    )
    if (!parts || options?.method !== 'GET') return Reflect.apply(raw, this, arguments)
    const [, id, what] = parts
    const item = { id, what, issued: info.live, began: performance.now(), signal: options.signal }
    info.calls.push(item)
    const reply = await Reflect.apply(raw, this, arguments)
    item.ok = reply.ok
    if (startup && what === 'pending') await initial.promise
    if (startup && what === 'threads') await catalog.promise
    if (what === 'pending' && info.pause && (!info.only || info.only === id) && !info.first) {
      info.first = item
      const result = await reply.clone().json()
      info.prior = {
        id: result.targetId,
        epoch: result.epoch,
        complete: result.complete,
        revision: result.revision,
        key: result.items[0]?.pendingKeys[0],
      }
      await info.pause.promise
    }
    item.end = performance.now()
    return reply
  }
}
const row = (page, label) =>
  page.locator('.thread-entry').filter({ has: page.getByText(label + ' current', { exact: true }) })
const dot = (page, label) => row(page, label).locator('.red-dot.big')
const front = (page, prompt) =>
  page.locator('.interaction-dock').getByText(prompt + ' question?', { exact: true })
const byTarget = (r, t) => r.targetId === t.id && r.epoch === t.epoch
async function run(page, _writes, activate) {
  const startup = variant === 'startup'
  await page.addInitScript(observe, startup)
  let versions
  const pending = [],
    detail = [],
    body = []
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const change = JSON.parse(payload)
      if (change.type === 'targets.changed' && change.schemaVersion === 2) versions = change.targets
    }),
  )
  page.on('response', (r) => {
    if (!r.ok() || r.request().method() !== 'GET') return
    if (r.url().endsWith('/pending')) pending.push(r)
    if (r.url().endsWith('/interactions')) detail.push(r)
    if (r.url().includes('/transcript?')) body.push(r)
  })
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const session = await login(page, 'admin', password, activate)
  const list = (await (await targets).json()).items
  assert.equal(list.length, 2)
  if (startup) {
    await page.waitForFunction(
      () =>
        new Set(window.dual.calls.filter((c) => c.what === 'pending' && c.ok && !c.end).map((c) => c.id))
          .size === 2,
    )
    check(
      'W18-792',
      !body.length &&
        pending.length >= 2 &&
        (await page.evaluate(
          (targets) =>
            targets.every((t) =>
              window.dual.calls.some((c) => c.id === t.id && c.what === 'pending' && c.ok && !c.end),
            ),
          list,
        )),
      '两目标启动，两个独立 H070 都已实读且同时未交付，浏览器未读聊天正文。未测过期页和队列，不排除初始化版本变化时的额外读取',
    )
    await page.evaluate(() => window.dual.release())
  }
  const read = async (which) => {
    const replies = await Promise.all(
      which.map(async (r) => {
        const result = await r.json().catch(() => null)
        if (
          !result ||
          r.request().headers()['x-rc-device'] !== session.deviceId ||
          !r.url().startsWith(api + 'targets/' + encodeURIComponent(result.targetId) + '/')
        )
          return null
        return result
      }),
    )
    return replies.filter(Boolean)
  }
  for (const label of ['alpha', 'beta']) await dot(page, label).waitFor()
  const thread = await row(page, 'alpha').getAttribute('data-thread-id')
  assert.ok(thread && (await row(page, 'beta').getAttribute('data-thread-id')) === thread)
  if (startup) {
    await page.waitForFunction(
      () =>
        new Set(window.dual.calls.filter((c) => c.what === 'threads' && !c.end).map((c) => c.id)).size === 2,
    )
    check(
      'W18-793',
      !body.length &&
        (await page.evaluate(
          () =>
            new Set(
              window.dual.calls.filter((c) => c.what === 'active-threads' && c.end && c.ok).map((c) => c.id),
            ).size === 2,
        )),
      '历史页未交付前，两个真实活跃列表和待办已发布，两个同号原生会话均出现待办红点',
    )
    await page.evaluate(() => window.dual.show())
    await page.waitForFunction(
      () =>
        new Set(window.dual.calls.filter((c) => c.what === 'threads' && c.end && c.ok).map((c) => c.id))
          .size === 2,
    )
    await wait(300)
  }
  const snapshot = async (label) => {
    const records = await read(detail)
    const d = records.find(
      (x) =>
        x.threadId === thread &&
        x.pending?.length === 1 &&
        x.pending[0].questions?.[0]?.question === label + ' question?',
    )
    if (!d) return
    const t = { id: d.targetId, epoch: d.epoch, key: d.pending[0].key }
    const current = versions?.[t.id]
    if (!t.key || !list.some((x) => x.id === t.id) || !current || current.epoch !== d.epoch) return
    const index = (await read(pending)).find(
      (x) =>
        byTarget(x, t) &&
        x.complete &&
        x.items.length === 1 &&
        x.items[0].threadId === thread &&
        x.items[0].pendingKeys[0] === t.key,
    )
    if (index) return t
  }
  const alpha = await until(() => snapshot('alpha'))
  const beta = await until(() => snapshot('beta'))
  assert.ok(alpha.id !== beta.id)
  if (startup) {
    check(
      'W18-721',
      (await dot(page, 'alpha').isVisible()) &&
        (await dot(page, 'beta').isVisible()) &&
        alpha.epoch !== beta.epoch,
      '按设备、目标与连接代次核对 H070 和 H091，区分同一原始 Thread。未改静音偏好',
    )
    check(
      'W18-794',
      (await row(page, 'alpha').count()) === 1 &&
        (await row(page, 'beta').count()) === 1 &&
        (await page.locator('.thread-entry .red-dot.big').count()) === 2 &&
        !body.length,
      '两目标历史页晚到后合并同号行，各保留一行与一个待办。未测响应队列',
    )
    await stage('retire')
    await dot(page, 'alpha').waitFor({ state: 'detached' })
    await front(page, 'beta').waitFor()
    check(
      'W18-723',
      (await row(page, 'alpha').isVisible()) &&
        (await dot(page, 'beta').isVisible()) &&
        (await read(pending)).some((i) => byTarget(i, alpha) && i.complete && !i.items.length),
      '合成源使用相同 Thread 和请求号，只有 alpha 退场，beta 保留原红点与问题。未提交答复',
    )
  }
  if (startup) return
  const current = (t) => versions[t.id]
  await wait(1100)
  const revision = (t) => current(t).revision
  const arm = async (only) => {
    await page.evaluate((only) => {
      const s = window.dual
      s.pause = Promise.withResolvers()
      s.only = only
      s.after = s.calls.length
      // Record the real timestamp read immediately before the outer 12s
      // cancellation signal, independently of HTTP setup and timer jitter.
      const timeout = AbortSignal.timeout
      const now = performance.now
      let previous
      performance.now = function () {
        previous = Reflect.apply(now, this, arguments)
        return previous
      }
      AbortSignal.timeout = function (ms) {
        const signal = Reflect.apply(timeout, this, arguments)
        if (ms === 12000) s.live = previous
        return signal
      }
    }, only)
  }
  const inspect = () =>
    page.evaluate(() => {
      const s = window.dual
      return s.calls
        .slice(s.after)
        .filter((c) => c.what === 'pending')
        .map((c) => ({
          id: c.id,
          began: c.began,
          issued: c.issued,
          ok: c.ok,
          closed: c.signal.aborted,
          done: !!c.end,
        }))
    })
  const release = () => page.evaluate(() => window.dual.pause.resolve())
  if (variant === 'burst') {
    await arm()
    const advance = async (step) => {
      const prev = [alpha, beta].map(revision)
      await stage(step)
      await until(() => [alpha, beta].every((t, i) => revision(t) > prev[i]))
    }
    const offset = pending.length
    await advance('burst')
    await page.waitForFunction(() => window.dual.first)
    const first = (await inspect())[0]
    await page.waitForFunction(() => window.dual.prior)
    const old = await page.evaluate(() => window.dual.prior)
    assert.ok(old.id === first.id && old.complete)
    await advance('again')
    const held = await until(async () => {
      const calls = await inspect()
      return calls.length >= 2 && calls[1].done && calls
    })
    check(
      'W18-814',
      held.length === 2 &&
        !held[0].done &&
        held[1].id !== first.id &&
        held.every((c) => c.ok && c.began >= c.issued && c.began - c.issued < 300) &&
        held[1].issued - first.issued >= 900,
      '双目标近同时发出真实变更。观察各自 12 秒信号前的调度时钟，第一条未交付时另一目标相隔至少 900 毫秒启动。未测三个以上并发',
    )
    await wait(1050)
    assert.equal((await inspect()).length, 2)
    await release()
    const next = await until(async () => {
      const calls = await inspect()
      return calls.length >= 3 && calls[2].done && calls
    })
    const same = first.id === alpha.id ? alpha : beta
    const currentIndex = await until(async () =>
      (await read(pending.slice(offset))).find(
        (i) => byTarget(i, same) && i.complete && i.revision >= revision(same),
      ),
    )
    check(
      'W18-813',
      next.length === 3 &&
        next[2].id === first.id &&
        next[0].done &&
        next[2].ok &&
        old.revision < currentIndex.revision &&
        currentIndex.items[0].pendingKeys[0] === same.key,
      '同目标第二次失效，暂缓首读且另一目标完成后仍只有一项在途。交付后原目标按新修订单读',
    )
    check(
      'W18-821',
      old.revision < revision(same) &&
        old.key === same.key &&
        old.epoch === same.epoch &&
        (await dot(page, 'alpha').isVisible()) &&
        (await dot(page, 'beta').isVisible()) &&
        currentIndex.revision >= revision(same),
      '迟到的完整索引早于当前版本，真实后续读取达到新修订，两个红点仍在。新旧索引待办键相同，未核对全部内部状态',
    )
    return
  }
  await arm(alpha.id)
  await stage('late')
  await page.waitForFunction(() => window.dual.first)
  const first = (await inspect())[0]
  assert.ok(first.id === alpha.id && !first.closed && !first.done)
  await stage('offline')
  await row(page, 'alpha').waitFor({ state: 'detached' })
  const stopped = await until(async () => (await inspect())[0].closed)
  check(
    'W18-828',
    stopped && (await dot(page, 'beta').isVisible()) && !(await row(page, 'alpha').count()),
    '临时所有者另一 Web 会话主动断开 alpha，已实读但尚未交付的 H070 信号被取消，beta 待办继续显示。未测同一设备多个排队读取',
  )
  await stage('rotate')
  await dot(page, 'renewed').waitFor()
  const renewed = await until(() => snapshot('renewed'))
  await release()
  await page.waitForFunction(() => window.dual.first.end)
  await wait(250)
  const restored = await read(pending)
  check(
    'W18-779',
    alpha.id === renewed.id &&
      alpha.epoch !== renewed.epoch &&
      restored.some((i) => byTarget(i, renewed) && i.complete) &&
      (await dot(page, 'renewed').isVisible()) &&
      !(await row(page, 'alpha').count()),
    '同一临时目标更换连接代次，旧读取已作废，H070 与 H091 按新代次重读，旧响应交付后旧行未恢复。未检验其余控制读取的复用',
  )
  check(
    'W18-827',
    current(renewed).epoch === renewed.epoch &&
      current(beta).epoch === beta.epoch &&
      (await dot(page, 'beta').isVisible()) &&
      (await dot(page, 'renewed').isVisible()),
    '同目标原始号未改，更新 SSH 凭据并重连后，WSS 新代次和新详情一致，另一目标仍处于原代次。未输入或提交答案',
  )
  await stage('revoke')
  await row(page, 'renewed').waitFor({ state: 'detached' })
  await front(page, 'beta').waitFor()
  check(
    'W18-826',
    !(await row(page, 'alpha').count()) &&
      !(await row(page, 'renewed').count()) &&
      (await dot(page, 'beta').isVisible()) &&
      (await page.locator('.thread-entry .red-dot.big').count()) === 1,
    '仅撤去临时 alpha 目标授权，服务端拒读原目录，工作台只保留 beta 同号会话原待办。未测草稿或响应锁',
  )
}
await pair(() => fixture(narrow, run))
