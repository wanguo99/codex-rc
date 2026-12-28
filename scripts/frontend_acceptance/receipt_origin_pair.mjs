import assert from 'node:assert/strict'
import {
  api,
  origin,
  password,
  narrow,
  button,
  field,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { until } from './interaction_pair.mjs'

// Each tab can only request one explicit resume of its own synthetic row.
// Neither the rename dialog nor a review action may write to the service.
let single
function permit(req) {
  if (
    !single ||
    req.method() !== 'POST' ||
    req.frame().page() !== single.page ||
    req.url() !== single.path ||
    req.headers()['x-rc-device'] !== single.device
  )
    return false
  const p = req.postDataJSON()
  if (!p.operationId || !p.connectionEpoch || Object.keys(p).length !== 2) return false
  single = null
  return true
}
function delay({ base, target, thread, path }) {
  const read = window.fetch
  const waiting = Promise.withResolvers()
  const state = (window.heldResume = { release: waiting.resolve, attempts: 0 })
  window.fetch = async function (input, opts) {
    const url = new URL(input, location.href).href
    const real = await Reflect.apply(read, this, arguments)
    if (url === path && opts?.method === 'POST') {
      const data = await real.clone().json()
      const { operationId, connectionEpoch } = JSON.parse(opts.body)
      state.attempts++
      state.id = operationId
      state.epoch = connectionEpoch
      state.ack =
        real.ok &&
        data.state === 'confirmed' &&
        data.threadId === thread &&
        data.operationId === operationId &&
        data.targetId === target &&
        data.action === 'resume'
      throw new TypeError('synthetic lost reply')
    }
    if (state.id && url === base + '/operations/' + state.id && opts?.method === 'GET') {
      const data = await real.clone().json()
      state.ready =
        real.ok &&
        data.operationId === state.id &&
        data.targetId === target &&
        data.threadId === thread &&
        data.action === 'resume' &&
        data.state === 'confirmed'
      state.signal = opts.signal
      await waiting.promise
      state.delivered = true
      return new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } })
    }
    return real
  }
}
const held = async (page, who, peer) =>
  page.evaluate(
    ({ who, peer }) => {
      const r = window.heldResume
      const pending = Object.keys(sessionStorage)
        .filter((key) => key.startsWith('codex-rc.lifecycle.'))
        .flatMap((key) => JSON.parse(sessionStorage.getItem(key)))
      return (
        r.ack &&
        r.ready &&
        !r.signal.aborted &&
        r.id === who.id &&
        who.id !== peer.id &&
        pending.length === 1 &&
        pending.some(
          (v) =>
            v.action === 'resume' &&
            v.id === who.id &&
            v.threadId === who.thread &&
            v.epoch === r.epoch &&
            v.target === who.target,
        )
      )
    },
    { who, peer },
  )

async function run(page, writes, activate) {
  const load = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const session = await login(page, 'admin', password, activate)
  const target = (await (await load).json()).items[0].id
  const base = api + 'targets/' + encodeURIComponent(target)
  const second = await page.context().newPage()
  let errors = 0
  second.on('pageerror', () => errors++)
  const ready = second.waitForResponse(api + 'auth/session')
  await second.goto(origin)
  assert.equal((await (await ready).json()).deviceId, session.deviceId)
  const row = (p, name) => p.locator('.thread-entry').filter({ has: p.getByText(name, { exact: true }) })
  async function restore(p, name, lost) {
    const entry = row(p, name)
    const thread = await entry.getAttribute('data-thread-id')
    assert.ok(thread)
    const path = base + '/threads/' + encodeURIComponent(thread) + '/resume'
    await activate(entry.locator('.thread-row'))
    const resume = button(p, '恢复会话')
    await resume.waitFor()
    if (lost) await p.evaluate(delay, { base, target, thread, path })
    single = { page: p, device: session.deviceId, path }
    const read = p.waitForResponse(path)
    await activate(resume)
    const real = await read,
      ack = await real.json(),
      id = real.request().postDataJSON().operationId
    assert.ok(
      !single &&
        real.ok() &&
        id &&
        ack.operationId === id &&
        ack.targetId === target &&
        ack.threadId === thread &&
        ack.state === 'confirmed' &&
        ack.action === 'resume',
    )
    return { id, thread, target }
  }
  const peer = await restore(second, 'peer history', false)
  await second.getByLabel('会话消息输入', { exact: true }).waitFor()
  const who = await restore(page, 'alpha history', true)
  assert.notEqual(peer.thread, who.thread)
  await page.waitForFunction(() => window.heldResume.ready)
  await button(page, '核对恢复操作').waitFor()
  assert.ok(await held(page, who, peer))
  if (narrow) await activate(button(page, '返回会话列表'))
  const saved = row(page, 'alpha history')
  await activate(saved.locator('.row-more'))
  await activate(button(saved.locator('.row-quick-actions'), '重命名'))
  const manage = page.getByRole('dialog', { name: '重命名会话' })
  const history = base + '/operation-history'
  let phase = 'action',
    cursor,
    first,
    order,
    seen = []
  const known = (item, scope) =>
    item.targetId === target &&
    item.operationId === scope.id &&
    item.threadId === scope.thread &&
    item.action === 'resume' &&
    item.state === 'confirmed' &&
    !item.reviewed
  const wrong = (item) => (item.operationId === who.id ? { ...item, action: 'rename' } : item)
  await page.route(
    (url) => url.href.startsWith(history),
    async (route) => {
      const u = new URL(route.request().url())
      const step = phase
      const list = ['first', 'stalled', 'retry'].includes(step)
      const query =
        step === 'action'
          ? { threadId: who.thread }
          : step === 'stalled' || step === 'retry'
            ? { cursor }
            : {}
      if (
        route.request().method() !== 'GET' ||
        u.searchParams.toString() !== new URLSearchParams(query).toString()
      )
        return route.abort()
      // The browser's original query never sets a limit. The controlled
      // transport asks the real service for two small, signed cursor pages.
      if (list) u.searchParams.set('limit', '1')
      const real = await route.fetch({ url: u.href, maxRedirects: 0, maxRetries: 0 })
      const data = await real.json(),
        items = data.items
      if (!real.ok() || real.headers()['x-rc-stub'] === 'true' || !Array.isArray(items)) return route.abort()
      const valid = list
        ? items.length === 1 && known(items[0], items[0].operationId === who.id ? who : peer)
        : !data.nextCursor &&
          items.some((r) => known(r, who)) &&
          (step === 'action' ? items.length === 1 : items.length === 2 && items.some((r) => known(r, peer)))
      if (!valid) return route.abort()
      if (step === 'first') {
        cursor = data.nextCursor
        first = items[0]
        if (!cursor || first.operationId !== order[0]) return route.abort()
      } else if (list) {
        if (data.nextCursor || items[0].operationId !== order[1]) return route.abort()
        if (step === 'stalled') data.nextCursor = cursor
        else data.items = [first, ...items]
      } else {
        if (step === 'both') order = items.map((i) => i.operationId)
        data.items = items.map((item) =>
          step === 'weaker' && item.operationId === peer.id ? { ...item, state: 'unknown' } : wrong(item),
        )
      }
      seen.push(step)
      return route.fulfill({ json: data })
    },
  )
  const dialog = page.getByRole('dialog', { name: '会话操作记录' })
  const refresh = button(dialog, '刷新操作记录'),
    more = button(dialog, '加载更多操作')
  const rows = dialog.locator('.operation-history-item')
  const local = rows.filter({ hasText: who.id }),
    other = rows.filter({ hasText: peer.id })
  const status = (r, text) => r.getByText(text, { exact: true })
  const ids = () => rows.locator('code').allInnerTexts()
  await activate(button(manage, '核对上次操作'))
  await status(local, '重命名').waitFor()
  check(
    'W21-126',
    (await status(local, '已确认').isVisible()) &&
      (await held(page, who, peer)) &&
      writes.length === 3 &&
      seen.join() === 'action',
    '真实历史恢复已确认。只在 H066 交付时把同一会话和同一操作号改为重命名，面板显示冲突动作但原待核销恢复号和在途 H068 均保留',
  )
  phase = 'both'
  await activate(field(dialog, '仅当前会话'))
  await status(other, '已确认').waitFor()
  const fresh = await held(page, who, peer)
  phase = 'weaker'
  await activate(refresh)
  await status(other, '结果未知').waitFor()
  check(
    'W21-125',
    fresh &&
      (await held(page, who, peer)) &&
      (await status(other, '恢复会话').isVisible()) &&
      seen.join() === 'action,both,weaker',
    '另一标签真实恢复另一会话。本页 H066 首次看到其确认，刷新时仅对另一号交付未知。显示变为未知，未把陌生确认记成本页终态，原页恢复号仍在。原号沿用异动作前置',
  )
  phase = 'first'
  await activate(refresh)
  await more.waitFor()
  assert.deepEqual(await ids(), [order[0]])
  phase = 'stalled'
  await activate(more)
  const alert = dialog.getByRole('alert')
  await alert.waitFor()
  check(
    'W21-025',
    (await alert.innerText()) === '操作记录分页未推进。' &&
      (await more.isEnabled()) &&
      (await ids()).join() === order[0] &&
      seen.at(-1) === 'stalled',
    '两条真实记录，浏览器把 H066 每页大小收紧到 1。第二页只在交付时重复真实上页游标。报告分页未推进，保留第一条和可重试入口',
  )
  phase = 'retry'
  await activate(more)
  await until(async () => (await rows.count()) === 2)
  await page.waitForFunction(() => window.heldResume.signal.aborted)
  const settled = await page.evaluate(() => {
    const r = window.heldResume
    r.release()
    return (
      r.attempts === 1 &&
      !Object.keys(sessionStorage)
        .filter((k) => k.startsWith('codex-rc.lifecycle.'))
        .some((k) => JSON.parse(sessionStorage.getItem(k)).length)
    )
  })
  await page.waitForFunction(() => window.heldResume.delivered)
  check(
    'W21-024',
    settled &&
      !errors &&
      (await ids()).join() === order.join() &&
      !(await more.count()) &&
      !(await alert.count()) &&
      seen.join() === 'action,both,weaker,first,stalled,retry' &&
      writes.length === 3 &&
      (await status(local, '已确认').isVisible()),
    '沿原查询携带真实游标手动重试，第二页交付时插入上一页重复行。恢复原顺序两条且只保留一份，真实同号恢复确认核销日志并取消 H068。页长 1 属受控输入，未验证默认页长或跨页多项排序',
  )
  await second.close()
}
await pair(() => fixture(narrow, run, permit))
