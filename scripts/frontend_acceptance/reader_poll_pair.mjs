// Keep the real socket and clock. Only the current browser's view of the
// live snapshots and two H108 response copies changes, never the wire.
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const access = readerAccess()
async function observe() {
  const state = (window.readerClock = { snapshots: 0, ticks: [], reads: [] })
  const interval = window.setInterval.bind(window)
  window.setInterval = function (fn, ms, ...args) {
    if (ms !== 10000) return interval(fn, ms, ...args)
    return interval(
      function (...params) {
        state.ticks.push({ at: performance.now(), visible: document.visibilityState === 'visible' })
        return fn.apply(this, params)
      },
      ms,
      ...args,
    )
  }
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(W, args) {
      const ws = new W(...args)
      if (Array.isArray(args[1]) && args[1].includes('codex-rc-v2'))
        ws.addEventListener('message', (e) => {
          const m = JSON.parse(e.data)
          if (m.type !== 'transcript.live') return
          if (e.isTrusted && m.schemaVersion === 2 && m.reset) state.snapshots++
          e.stopImmediatePropagation()
        })
      return ws
    },
  })
  const transport = window.fetch.bind(window)
  window.fetch = async function (path, opts) {
    if (!state.path || !new URL(path, location.href).href.startsWith(state.path)) return transport(path, opts)
    const n = state.reads.length + 1
    const result = { tick: state.ticks.length, start: performance.now() }
    state.reads.push(result)
    const response = await transport(path, opts)
    const page = await response.clone().json()
    result.ok =
      response.ok &&
      page.targetId === state.target &&
      page.threadId === state.id &&
      !!page.epoch &&
      page.turns.some((t) => t.items.some((i) => i.id === 'answer'))
    result.done = performance.now()
    result.delivered = n === 1 ? 'busy' : n === 3 ? 'invalid' : 'actual'
    if (n === 1)
      return new Response(JSON.stringify({ detail: '暂时不可用' }), {
        status: 429,
        headers: { 'Content-Type': 'application/json', 'Retry-After': '4' },
      })
    if (n === 3)
      return new Response(JSON.stringify({ ...page, turns: null }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    return response
  }
}
async function run(page, writes, activate) {
  await page.addInitScript(observe)
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const t = (await (await initial).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const raw = await row.getAttribute('data-thread-id')
  const path = access.select(api + 'targets/' + encodeURIComponent(t.id), raw) + '/transcript?'
  const requests = []
  page.on('request', (q) => {
    if (q.url().startsWith(path)) requests.push(q)
  })
  await page.evaluate((v) => Object.assign(window.readerClock, v), { path, target: t.id, id: raw })
  const panel = page.locator('.chat .transcript')
  const retry = button(panel, '重试读取')
  const original = panel.getByText('alpha paired message', { exact: true })
  const state = () =>
    page.evaluate(() => {
      const { reads, ticks, snapshots } = window.readerClock
      return { reads, ticks, snapshots }
    })
  const waitFor = (fn) => page.waitForFunction(fn, undefined, { timeout: 18000 })
  await activate(row.locator('.thread-row'))
  await retry.waitFor()
  await waitFor(() => window.readerClock.snapshots > 0)
  const after = (await state()).ticks.length
  await page.waitForFunction((n) => window.readerClock.ticks.length > n, after, { timeout: 17000 })
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  const paused = await state()
  check(
    'W12-109.paused',
    paused.reads.length === 1 &&
      paused.reads[0].ok &&
      paused.reads[0].delivered === 'busy' &&
      paused.ticks.at(-1).visible &&
      paused.snapshots > 0 &&
      (await retry.isEnabled()) &&
      !(await original.count()) &&
      requests.length === 1,
    '实收 H108 成功与实时快照，仅本页拦截快照并交付长于三秒等待的 429。首次人工重试尚未发生时，真实前台十秒轮询未抢跑',
  )
  await activate(retry)
  await original.waitFor()
  const draft = page.getByLabel('会话消息输入', { exact: true })
  await draft.fill('unsubmitted note')
  await waitFor(() => !!window.readerClock.reads[2]?.done)
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  const silent = await state()
  check(
    'W12-109.silent',
    silent.reads.length === 3 &&
      silent.reads.every((r) => r.ok) &&
      silent.reads[1].delivered === 'actual' &&
      silent.reads[2].delivered === 'invalid' &&
      (await original.isVisible()) &&
      !(await panel.locator('[role=alert]').count()) &&
      (await draft.inputValue()) === 'unsubmitted note' &&
      requests.length === 3,
    '手动重试得到实际正文。首次自动核对收到成功原页，仅交付副本的轮次字段失真后，保留原文与未发草稿，阅读区未增警告',
  )
  if (!narrow) {
    await activate(button(page, '连接管理'))
    const card = page.locator('.environment-card[data-environment-id=' + JSON.stringify(t.id) + ']')
    await activate(button(card, '详情'))
    const diagnostic = page.locator('.connection-diagnostics')
    await activate(diagnostic.locator('summary'))
    const values = diagnostic.locator('dd')
    await values.nth(3).filter({ hasText: '读取失败，请返回对话重试' }).waitFor()
    check(
      'W12-109.health',
      (await values.nth(2).innerText()) === '等待快照' &&
        (await values.nth(3).innerText()) === '读取失败，请返回对话重试',
      '桌面连接详情分别标记快照等待与历史读取失败',
    )
  }
  await waitFor(() => !!window.readerClock.reads[3]?.done)
  const actual = await state()
  const { reads, ticks } = actual
  const regular = (r, i) =>
    r.tick === reads[1].tick + i + 1 && r.start >= ticks[r.tick - 1].at && ticks[r.tick - 1].visible
  check(
    'W12-243',
    reads.length === 4 &&
      reads.every((r) => r.ok) &&
      reads[3].delivered === 'actual' &&
      reads.slice(2).every(regular) &&
      ticks[reads[3].tick - 1].at - ticks[reads[2].tick - 1].at >= 9500 &&
      requests.length === 4 &&
      requests.every(
        (q) =>
          q.method() === 'GET' && q.headers()['x-rc-device'] === deviceId && q.url() === requests[0].url(),
      ) &&
      !writes.some((u) => u.endsWith('/messages')),
    '仅本页无快照交付，前台相邻两次真实十秒定时回调各触发一个同范围 H108 核对，最后一页正常交付，未发消息',
  )
  if (!narrow)
    await page.locator('.connection-diagnostics dd').nth(3).filter({ hasText: '最近读取成功' }).waitFor()
  else await original.waitFor()
  check(
    'FE5.poll.recovered',
    (await draft.inputValue()) === 'unsubmitted note' && requests.length === 4,
    narrow ? '手机保留正文和草稿' : '桌面诊断历史读取恢复，未动草稿',
  )
}
await pair(() => fixture(narrow, run, access.permit))
