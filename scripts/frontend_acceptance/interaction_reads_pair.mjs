// The pending approval is a display-only native fixture. Never arm a response.
// Only the declared error cases replace a single H091 GET after validating
// the unmodified response. All following reads use the real service.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { isDeepStrictEqual as same } from 'node:util'
import { api, narrow, button, pair, check } from './registry_fixture.mjs'
import { client, ids, one, completeIndex, until, stage } from './interaction_pair.mjs'
import { observe, switchInline, inline } from './interaction_approvals_pair.mjs'

const details = (p) => p.path + '/interactions'
const view = (p) => p.page.locator('.reader-inline-interaction')
const deny = (root) => button(root, '拒绝')
const quiet = (p) => !ids.size && !p.outgoing.length && !p.writes.some((url) => url.endsWith('/responses'))
const real = (p, value) =>
  value.targetId === p.target &&
  value.epoch === p.epoch &&
  value.threadId === p.thread &&
  value.attached &&
  value.needsAttention &&
  !value.pendingUncertain &&
  same(one(value.pending), p.first)
const indexed = (p) =>
  completeIndex(
    p,
    (s) => one(s.items)?.threadId === p.thread && one(one(s.items).pendingKeys) === p.first.key,
  )
async function load(p) {
  const { page, dock } = p
  const release = Promise.withResolvers()
  let held = false
  const reads = observe(p, p.first, 0)
  await page.route(
    details(p),
    async (route) => {
      assert.equal(route.request().method(), 'GET')
      held = true
      await release.promise
      await route.continue()
    },
    { times: 1 },
  )
  const session = page.waitForResponse(api + 'auth/session')
  const fresh = page.waitForResponse(details(p))
  let before
  try {
    await page.reload()
    assert.equal((await (await session).json()).deviceId, p.device)
    await until(() => held)
    await p.dot.waitFor()
    before = (await dock.count()) === 0 && quiet(p)
  } finally {
    release.resolve()
  }
  const result = await fresh
  await deny(dock).waitFor()
  await indexed(p)
  check(
    'W18-540',
    before &&
      (await reads()) &&
      result.ok() &&
      real(p, await result.json()) &&
      (await deny(dock).isEnabled()) &&
      quiet(p),
    '同设备重载，暂缓首次 H091 时红点已到但未显示临时浮窗。实读同一目标、代次、会话和完整索引后展示唯一可操作审批',
  )
}
async function poll(p, inside) {
  const { page, dock } = p
  const reads = observe(p, p.first, 0)
  const release = Promise.withResolvers()
  let started = 0
  const track = (req) => {
    if (req.url() === details(p)) started++
  }
  page.on('request', track)
  let holding = false
  await page.route(
    details(p),
    async (route) => {
      assert.equal(route.request().method(), 'GET')
      holding = true
      await release.promise
      await route.continue()
    },
    { times: 1 },
  )
  const result = page.waitForResponse(details(p))
  let single, control
  try {
    await until(() => holding)
    await wait(3250)
    single = started === 1
    // H086 is intentionally sequential after H091. Wait for that round
    // before closing the observer, even if the old card stayed enabled.
    control = page.waitForResponse((r) => r.ok() && r.url() === p.path + '/control')
  } finally {
    release.resolve()
  }
  const r = await result
  await control
  const primary = inside ? inline(p) : dock
  const allowed = deny(primary)
  await until(() => allowed.isEnabled())
  const valid = single && r.ok() && real(p, await r.json()) && (await reads()) && quiet(p)
  if (inside) {
    page.off('request', track)
    check(
      'W18-699',
      valid && (await inline(p).count()) === 1,
      '会话内自动轮询实际发起四项检查，H091 暂缓跨过一个三秒间隔无并发重复，恢复后仍为同一条',
    )
  } else {
    await p.activate(button(dock, '关闭待处理交互'))
    await dock.waitFor({ state: 'detached' })
    const previous = started
    await wait(3400)
    page.off('request', track)
    check(
      'W18-637',
      valid && previous === started && (await p.dot.isVisible()) && quiet(p),
      '只有一个活动组，暂缓 H091 超过三秒仍仅一条在途。按本页关闭后红点保留，跨过下一间隔不再读详情。未测四组上限',
    )
  }
}
async function failure(p, id, alter, notice) {
  const inside = !['W18-650', 'W18-644', 'W18-645'].includes(id)
  const area = inside ? view(p) : p.dock
  const action = deny(area)
  const field = inside ? inline(p) : p.dock.locator('.request-card')
  const alert = area.getByRole('alert')
  const prior = await field.elementHandle()
  let source = false
  await p.page.route(
    details(p),
    async (route) => {
      if (route.request().method() !== 'GET') return route.abort()
      const result = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      const data = await result.json()
      source = result.ok() && real(p, data)
      await route.fulfill(
        alter
          ? { status: 200, json: alter(data) }
          : { status: 409, json: { detail: 'fixture read refused' } },
      )
    },
    { times: 1 },
  )
  const res = await p.page.waitForResponse(details(p))
  if (notice) await alert.filter({ hasText: notice }).waitFor()
  await until(() => action.isDisabled())
  const blocked =
    source &&
    res.status() === (alter ? 200 : 409) &&
    (await field.isVisible()) &&
    (await prior.evaluate((el) => el.isConnected)) &&
    (await action.isDisabled()) &&
    (await field.locator('button.option:enabled').count()) === 0 &&
    quiet(p)
  const again = observe(p, p.first, 0)
  const next = await p.page.waitForResponse(details(p))
  await until(() => action.isEnabled())
  const cleared =
    next.ok() && real(p, await next.json()) && (await again()) && !(await alert.count()) && quiet(p)
  check(
    id,
    blocked && cleared,
    {
      'W18-001': '受控 H091 将选项换为错误类型，明确告知交互格式不兼容，保留旧卡并禁用',
      'W18-002': '受控 H091 同一快照重复请求键，错误明确且旧卡禁用',
      'W18-644': '浮窗受控待办不完整且缺少全部卡片，最近已核准的卡片仍展示但决定禁用',
      'W18-645': '浮窗受控仍需关注、详情暂为空，继续展示原卡等候，不能提交',
      'W18-650': '浮窗 H091 受控短暂拒绝，旧卡保留并报错，所有决定不可用',
      'W18-706': '会话内 H091 受控不完整并缺少题卡，保留最近完整卡片并禁用审批',
      'W18-711': '会话内 H091 受控短暂拒绝，警报与旧卡同时保留，禁用决定',
    }[id] + '。后续真实四项读取恢复，未提交',
  )
  if (id === 'W18-711')
    check(
      'W18-713',
      cleared && (await action.isEnabled()) && (await inline(p).count()) === 1,
      '受控拒绝后普通定时重读成功，旧警报消失，重新启用原请求按钮且只有一张卡',
    )
}
async function visible(p) {
  const { page } = p
  // Simulate the visibility event only. No fabricated API responses.
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  const reads = observe(p, p.first, 0)
  const request = page.waitForRequest(details(p))
  const started = performance.now()
  await page.evaluate(() => {
    delete document.visibilityState
    document.dispatchEvent(new Event('visibilitychange'))
  })
  const fresh = await request
  const immediate = performance.now() - started < 2500
  const reply = await fresh.response()
  await until(() => deny(inline(p)).isEnabled())
  check(
    'W18-702',
    immediate && reply?.ok() && real(p, await reply.json()) && (await reads()) && quiet(p),
    '受控模拟隐藏后恢复浏览器自身的可见状态并发出事件，早于三秒轮询启动新详情和真实权限核对，未响应审批',
  )
}
async function run(p) {
  await load(p)
  await p.activate(p.dock.locator('.interaction-banner-main'))
  await p.dock.locator('.request-card').waitFor()
  await failure(p, 'W18-644', (s) => ({ ...s, pendingUncertain: true, pending: [] }))
  await failure(p, 'W18-645', (s) => ({ ...s, needsAttention: true, pending: [] }))
  await failure(p, 'W18-650', null, 'fixture read refused')
  await poll(p, false)
  const reads = observe(p, p.first, 0)
  await switchInline(p)
  await deny(inline(p)).waitFor()
  await indexed(p)
  check(
    'W18-698',
    (await reads()) && (await deny(inline(p)).isEnabled()) && !(await p.dock.count()) && quiet(p),
    '仅在临时浏览器预设会话内模式，重载同一设备后进入原会话，自动以四项实读显示原审批。未提交',
  )
  await poll(p, true)
  await failure(p, 'W18-706', (s) => ({ ...s, pending: [], pendingUncertain: true }))
  await failure(
    p,
    'W18-001',
    (s) => ({ ...s, pending: [{ ...one(s.pending), options: [1] }] }),
    '交互请求格式不兼容。',
  )
  await failure(p, 'W18-002', (s) => ({ ...s, pending: [...s.pending, ...s.pending] }), '交互请求标识重复。')
  await failure(p, 'W18-711', null, 'fixture read refused')
  await visible(p)
  await stage('withdraw')
  await completeIndex(p, (s) => !s.items.length)
  await inline(p).waitFor({ state: 'detached' })
  check(
    'FE7.reads.end',
    quiet(p) && !(await p.dock.count()),
    '仅由合成服务终止请求，完整索引为空，浏览器从未派发决定或答案',
  )
}
await pair(() => client(narrow, run))
