// Synthetic D0 benchmark. Run after build with node frontend/tests/timeline-performance.mjs.
// RC_TIMELINE_SENDS controls the normal sends per viewport. RC_TIMELINE_BASELINE=1
// reports budget misses on older builds; protocol/fixture failures are always fatal.
// RC_TIMELINE_HEAP=1 samples Chromium after three passes over the same 20 sessions.
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { sendLiveFrame } from './live-transcript.mjs'
import { engine } from './fixture-browser.mjs'

const count = Number(process.env.RC_TIMELINE_SENDS ?? 100)
const baseline = process.env.RC_TIMELINE_BASELINE === '1'
const measureHeap = process.env.RC_TIMELINE_HEAP === '1'
const assets = process.env.RC_TIMELINE_ASSETS
const round = (n) => Math.round(n * 10) / 10
const p95 = (values) => round(values.toSorted((a, b) => a - b)[Math.ceil(values.length * 0.95) - 1])
const frames = (page, n = 2) =>
  page.evaluate(async (n) => {
    while (n-- > 0) await new Promise(requestAnimationFrame)
  }, n)
let phase = 'setup'
// Playwright route handlers may reject outside the awaited test. Never emit their raw payloads.
process.once('uncaughtException', () => {
  console.error(JSON.stringify({ phase, failed: true }))
  process.exit(1)
})
function check(value) {
  if (!value) throw new Error('fixture')
}

async function open(ctx) {
  const { page, sessionRow, controls } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  phase = 'open'
  await sessionRow('项目 A').locator('.thread-row').click()
  await controls.waitForLiveSelection('east', 'shared')
  await page.locator('.message').first().waitFor()
  await page.locator('.attach-button:enabled').waitFor()
  await frames(page)
}

// Collect after Vue's mutation batch and at every paint opportunity. Only
// the latest input is pinned, so old virtualized messages may unmount.
function installProbe() {
  const root = document.querySelector('.transcript')
  const data = { missing: 0, duplicates: 0, replaced: 0, blank: 0, unread: 0, longTasks: null, frames: 0 }
  let input
  function inspect(frame) {
    if (!input) return
    if (frame) data.frames++
    if (!root.isConnected || !root.querySelector('.message')) data.blank++
    const rows = [...root.querySelectorAll('.message.user .bubble')].filter(
      (el) => el.textContent === input.text,
    )
    if (rows.length > 1) input.duplicates = true
    if (!rows.length) {
      if (input.first) input.missing = true
      return
    }
    const row = rows[0].closest('.message')
    if (!input.first) input.first = row
    if (row !== input.first) input.replaced = true
    if (frame && !input.paint) {
      const rect = row.getBoundingClientRect(),
        pane = root.getBoundingClientRect()
      if (rect.bottom > pane.top && rect.top < pane.bottom) input.paint = performance.now() - input.start
    }
    if (!input.echo && row.hasAttribute('data-message-key') && !row.querySelector('.message-delivery'))
      input.echo = performance.now() - input.start
  }
  new MutationObserver(() => {
    if (input && document.querySelector('.thread-row.selected .unread-dot')) input.unread = true
  }).observe(document.querySelector('aside.sessions'), { childList: true, subtree: true })
  new MutationObserver(() => inspect(false)).observe(root, {
    childList: true,
    subtree: true,
    characterData: true,
    attributes: true,
  })
  function tick() {
    inspect(true)
    requestAnimationFrame(tick)
  }
  requestAnimationFrame(tick)
  if (PerformanceObserver.supportedEntryTypes.includes('longtask')) {
    data.longTasks = 0
    new PerformanceObserver((list) => (data.longTasks += list.getEntries().length)).observe({
      type: 'longtask',
    })
  }
  window.probe = {
    data,
    start(text) {
      input = { text, start: performance.now() }
      document.querySelector('button.send').click()
    },
    get painted() {
      return !!input?.paint
    },
    get confirmed() {
      return !!input?.echo
    },
    finish() {
      for (const key of ['missing', 'duplicates', 'replaced', 'unread']) if (input[key]) data[key]++
      const { paint, echo } = input
      input = null
      return { paint, echo }
    },
  }
}

async function sends(ctx) {
  const { page, controls } = ctx
  phase = 'login'
  // Only suppress independent workspace polling during the send benchmark.
  // Keep real performance.now, animation frames and preflight timers.
  await page.addInitScript(() => {
    const interval = window.setInterval
    window.pollsSuppressed = 0
    window.setInterval = (fn, ms, ...args) =>
      interval(
        ms === 10000
          ? () => {
              window.pollsSuppressed++
            }
          : fn,
        ms,
        ...args,
      )
  })
  const turns = [
    { id: 'seed', status: 'completed', items: [{ id: 'seed', type: 'agentMessage', text: 'seed' }] },
  ]
  const gets = { transcript: 0, catalog: 0, control: 0, pending: 0, operations: 0, other: 0 }
  let bytes = 0,
    tracking = false
  await page.route('**/east/threads/shared/transcript*', (route) => {
    const body = JSON.stringify({
      targetId: 'east',
      epoch: 'east-epoch',
      threadId: 'shared',
      turns: turns.slice(-2),
      nextCursor: null,
    })
    if (tracking) bytes += Buffer.byteLength(body)
    return route.fulfill({ contentType: 'application/json', body })
  })
  await open(ctx)
  sendLiveFrame(controls, true, turns)
  await frames(page, 4)
  // The first targets.changed can arrive just after the initial catalog read.
  // Let its 250 ms reconciliation run before any click. Count every request
  // during the send loop and through the final receipt settling period.
  await page.waitForTimeout(350)
  await page.evaluate(installProbe)
  tracking = true
  let writes = 0
  page.on('request', (r) => {
    const path = new URL(r.url()).pathname
    if (path.endsWith('/messages') && r.method() === 'POST') writes++
    if (!tracking || r.method() !== 'GET' || !path.includes('/api/')) return
    const kind = path.split('/').at(-1)
    if (kind === 'threads') gets.catalog++
    else if (['transcript', 'control', 'pending', 'operations'].includes(kind)) gets[kind]++
    else gets.other++
  })
  const times = [],
    echoes = []
  const input = page.getByLabel('会话消息输入')
  const ids = new Set()
  const endpoint = '**/east/threads/shared/messages'
  for (let i = 0; i < count; i++) {
    const early = !!(i % 2)
    phase = early ? 'live-first' : 'http-first'
    const text = 'sample-' + String(i).padStart(5, '0')
    await input.fill(text)
    await page.locator('button.send:enabled').waitFor()
    const gate = Promise.withResolvers()
    const received = page.waitForRequest(endpoint)
    const response = page.waitForResponse(endpoint)
    await page.route(
      endpoint,
      async (route) => {
        const { operationId } = route.request().postDataJSON()
        await gate.promise
        return route.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            operationId,
            action: 'message',
            state: 'confirmed',
            reviewed: false,
            updatedAt: 1,
            accepted: true,
          },
        })
      },
      { times: 1 },
    )
    try {
      await page.evaluate((t) => window.probe.start(t), text)
      const body = (await received).postDataJSON()
      check(
        body.text === text && body.operationId && !ids.has(body.operationId) && body.expectedTurnId == null,
      )
      ids.add(body.operationId)
      await page.waitForFunction(() => window.probe.painted)
      const turn = {
        id: 't' + i,
        status: 'completed',
        items: [{ id: 'i' + i, type: 'userMessage', text, clientId: body.operationId }],
      }
      if (!early) {
        gate.resolve()
        await response
        await frames(page)
      }
      turns.push(turn)
      const echo = () => sendLiveFrame(controls, true, turns.slice(-2))
      echo()
      await page.waitForFunction(() => window.probe.confirmed)
      echo()
      await frames(page)
    } finally {
      gate.resolve()
    }
    await response
    await frames(page)
    const { paint, echo } = await page.evaluate(() => window.probe.finish())
    times.push(paint)
    echoes.push(echo)
  }
  await page.waitForTimeout(650)
  tracking = false
  check(writes === count)
  phase = 'lost'
  controls.loseNext = true
  await input.fill('uncertain')
  await page.locator('button.send:enabled').click()
  await page.getByRole('button', { name: '发送结果待核对', exact: true }).waitFor()
  await page.waitForTimeout(650)
  check(writes === count + 1)
  return {
    count,
    writes,
    pollsSuppressed: await page.evaluate(() => window.pollsSuppressed),
    paintP95: p95(times),
    echoP95: p95(echoes),
    gets,
    bytes,
    ...(await page.evaluate(() => window.probe.data)),
  }
}

try {
  check(Number.isInteger(count) && count > 0 && count <= 1000)
  check(!measureHeap || engine === 'chromium')
  for (const [device, viewport] of Object.entries({
    desktop: { width: 1280, height: 800 },
    mobile: { width: 390, height: 844 },
  })) {
    const options = { assets, viewport, hasTouch: device === 'mobile' }
    await withWorkspaceFixture(async (ctx) => {
      const r = await switching(ctx, options.hasTouch)
      console.log(JSON.stringify({ engine, device, switching: r }))
      if (!baseline && (r.reopened || r.growth > 0 || r.sockets > 1 || r.subscribed !== r.switches))
        process.exitCode = 1
      // Allow a little runtime and fixture noise after the initial warm-up.
      if (!baseline && r.heap && r.heap.at(-1) - r.heap[0] > 1024 * 1024) process.exitCode = 1
      if (!baseline && r.dom && r.dom.at(-1).jsEventListeners > r.dom[0].jsEventListeners + 5)
        process.exitCode = 1
    }, options)
    await withWorkspaceFixture(async (ctx) => {
      const r = await reading(ctx)
      console.log(JSON.stringify({ engine, device, reading: r }))
      if (
        !baseline &&
        (r.drift > 3 ||
          r.jumped ||
          !r.followed ||
          !r.ordered ||
          r.getCount > 3 ||
          r.beforeJump !== 2 ||
          !r.cursor ||
          r.gaps ||
          r.duplicates)
      )
        process.exitCode = 1
    }, options)
    await withWorkspaceFixture(async (ctx) => {
      const report = await sends(ctx)
      console.log(JSON.stringify({ engine, device, ...report }))
      if (
        !baseline &&
        (report.paintP95 > 100 ||
          report.missing ||
          report.blank ||
          report.unread ||
          report.replaced ||
          report.duplicates ||
          report.gets.transcript ||
          report.gets.catalog)
      )
        process.exitCode = 1
    }, options)
  }
} catch (error) {
  console.error(JSON.stringify({ phase, timeout: error.name === 'TimeoutError' }))
  process.exitCode = 1
}

async function reading(ctx) {
  const { page, controls } = ctx
  const turns = Array.from({ length: 14 }, (_, i) => {
    const n = 54 + i
    return {
      id: 't' + n,
      status: 'completed',
      items: [{ id: 'm' + n, type: 'agentMessage', text: 'anchor' + n + '\n\n' + 'line\n\n'.repeat(4) }],
    }
  })
  const resume = Promise.withResolvers()
  const requests = []
  let bytes = 0
  await page.route('**/east/threads/shared/transcript*', async (route) => {
    const cursor = new URL(route.request().url()).searchParams.get('cursor')
    requests.push(cursor)
    if (cursor) {
      await resume.promise
    }
    const body = JSON.stringify({
      targetId: 'east',
      threadId: 'shared',
      epoch: 'east-epoch',
      turns: cursor ? turns.slice(0, 2) : requests.length > 1 ? turns.slice(11, 13) : turns.slice(2, 7),
      nextCursor: cursor ? null : requests.length > 1 ? 'tail' : 'older',
    })
    bytes += Buffer.byteLength(body)
    await route.fulfill({ contentType: 'application/json', body })
  })
  await open(ctx)
  phase = 'rolling'
  const pane = page.locator('.transcript')
  const row = (n) => pane.getByText('anchor' + n, { exact: true })
  await row(60).waitFor()
  await pane.evaluate((el) => {
    const issues = { gaps: 0, duplicates: 0 }
    let previous = 60
    function sample() {
      const markers = [...el.querySelectorAll('p')]
        .map((p) => p.textContent)
        .filter((t) => /^anchor\d+$/.test(t))
        .map((t) => Number(t.slice(6)))
      if (new Set(markers).size !== markers.length) issues.duplicates++
      for (let n = 56; n <= previous; n++) if (!markers.includes(n)) issues.gaps++
      previous = Math.max(previous, ...markers)
    }
    const observer = new MutationObserver(sample)
    observer.observe(el, { childList: true, subtree: true, characterData: true })
    window.historyIssues = issues
  })
  for (let n = 61; n <= 65; n++) {
    sendLiveFrame(controls, true, turns.slice(n - 55, n - 53))
    await row(n).waitFor()
  }
  phase = 'rich'
  await page.route('**/turns/*/activity?*', (route) =>
    route.fulfill({ json: { items: [], nextCursor: null } }),
  )
  const preview = await page.evaluate(() => document.createElement('canvas').toDataURL('image/jpeg'))
  await page.route('**/items/photo?*', (r) =>
    r.fulfill({ json: { text: '', totalLength: 0, nextOffset: null, images: [preview] } }),
  )
  await page.getByRole('switch', { name: '实时执行记录' }).click()
  for (let i = 0; i < 60 && !controls.liveSelection.activity; i++) await frames(page, 1)
  check(controls.liveSelection.activity)
  phase = 'anchor'
  await row(60).evaluate(async (el) => {
    await document.fonts.ready
    const pane = el.closest('.transcript')
    pane.dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))
    pane.scrollTop += el.getBoundingClientRect().top - pane.getBoundingClientRect().top - 74
    pane.dispatchEvent(new Event('scroll'))
  })
  await frames(page, 4)
  const offset = () =>
    row(60).evaluate(
      (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
    )
  const start = await offset()
  check(Math.abs(start - 74) < 3)
  const older = pane.getByRole('button', { name: '加载更早消息' })
  const latest = page.getByRole('button', { name: '跳到最新消息' })
  phase = 'prepend'
  try {
    const request = page.waitForRequest(
      (r) => r.url().includes('/transcript?') && new URL(r.url()).searchParams.has('cursor'),
    )
    await older.evaluate((el) => el.click())
    await request

    const rich = turns[12]
    rich.items.push({ id: 'math', type: 'agentMessage', text: '$x^2$\n\n~~~js\nlet x = 1\n~~~' })
    rich.items.push({ id: 'photo', type: 'userMessage', text: '[image]', imageLines: [0] })
    sendLiveFrame(controls, true, turns.slice(11, 13), {
      turnId: rich.id,
      items: [
        { id: 'cmd', type: 'commandExecution', status: 'completed', text: 'fixture', output: 'output' },
      ],
    })
    await row(66).waitFor()
    phase = 'detail'
    await pane.locator('.tool-item').filter({ hasText: 'output' }).waitFor()
    phase = 'markdown'
    await pane.locator('.code-block').first().waitFor({ state: 'attached' })
    await pane.locator('[data-math-formula]').first().waitFor({ state: 'attached' })
  } finally {
    resume.resolve()
  }
  await row(54).waitFor()
  await frames(page, 6)
  const drift = round(Math.abs((await offset()) - start))
  const tail = () => pane.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight)
  const jumped = (await tail()) < 4
  const beforeJump = requests.length
  const markers = await pane.locator('p').evaluateAll((els) =>
    els
      .map((el) => el.textContent)
      .filter((t) => /^anchor\d+$/.test(t))
      .map((t) => Number(t.slice(6))),
  )
  const ordered = markers.length === 13 && markers.every((n, i) => n === 54 + i)
  phase = 'jump'
  if (!jumped) await latest.click()
  await frames(page, 3)
  phase = 'image'
  await pane.locator('.message.user img').first().waitFor()
  sendLiveFrame(controls, true, turns.slice(-2))
  await row(67).waitFor()
  await frames(page, 5)
  const followed = (await tail()) < 4
  return {
    drift,
    jumped,
    followed,
    ordered,
    getCount: requests.length,
    beforeJump,
    bytes,
    cursor: requests[1] === 'older',
    ...(await page.evaluate(() => window.historyIssues)),
  }
}

async function switching(ctx, mobile) {
  const { page, row, created, controls, sessionRow, showSessionList } = ctx
  page.setDefaultTimeout(6000)
  phase = 'sessions'
  const rows = Array.from({ length: 20 }, (_, i) => row('swap' + i, 'case ' + i))
  created.push(...rows.map((thread) => ({ target: 'west', thread })))
  await page.addInitScript(() => {
    const intervals = new Set()
    const start = window.setInterval,
      clear = window.clearInterval
    window.setInterval = (...args) => {
      const timer = start(...args)
      intervals.add(timer)
      return timer
    }
    window.clearInterval = (timer) => {
      intervals.delete(timer)
      clear(timer)
    }
    window.sessionProbe = { subscribed: 0, intervals: () => intervals.size }
    const send = WebSocket.prototype.send
    WebSocket.prototype.send = function (value) {
      if (typeof value === 'string') {
        const event = JSON.parse(value)
        if (event.type === 'transcript.subscribe' && event.scope) window.sessionProbe.subscribed++
      }
      return send.call(this, value)
    }
  })
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx, { expectedRows: 23 })
  const subscriptions = []
  const cdp = measureHeap && (await page.context().newCDPSession(page))
  const heap = []
  const dom = []
  for (let pass = 0; pass < (cdp ? 3 : 1); ++pass) {
    for (const thread of rows) {
      phase = 'switch'
      if (mobile) await showSessionList()
      await sessionRow(thread.title).locator('.thread-row').click()
      await controls.waitForLiveSelection('west', thread.id)
      await page.locator('.attach-button:enabled').waitFor()
      await frames(page)
      subscriptions.push(await page.evaluate(() => window.sessionProbe.intervals()))
    }
    if (cdp) {
      phase = 'heap'
      await frames(page, 3)
      await cdp.send('HeapProfiler.collectGarbage')
      heap.push((await cdp.send('Runtime.getHeapUsage')).usedSize)
      dom.push(await cdp.send('Memory.getDOMCounters'))
    }
  }
  if (cdp) await cdp.detach()
  phase = 'return'
  if (mobile) await showSessionList()
  await frames(page, 3)
  const subscribed = await page.evaluate(() => window.sessionProbe.subscribed)
  const sockets = controls.mostSockets
  const growth = subscriptions.at(-1) - subscriptions[0]
  let reopened = null
  if (mobile) {
    phase = 'reload'
    await page.reload()
    await sessionRow(rows[0].title).waitFor({ state: 'attached' })
    await frames(page, 6)
    reopened = await page.evaluate(() => window.sessionProbe.subscribed > 0)
  }
  return {
    switches: subscriptions.length,
    subscribed,
    sockets,
    growth,
    reopened,
    ...(cdp && { heap, dom }),
  }
}
