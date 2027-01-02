// Observe real oversized timelines without intercepting or synthesizing any response.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'

const input = createInterface({ input: process.stdin, terminal: false })[Symbol.asyncIterator]()
const next = async () => JSON.parse((await input.next()).value)
const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
let stage = 'launch'

async function exercise(browser, { url, target, password, thread, epoch, scenario }) {
  const origin = new URL(url)
  assert.ok(url === origin.origin && origin.protocol === 'https:' && origin.hostname === '127.0.0.1')
  assert.ok(Number(origin.port) > 1023 && origin.port !== '7002')
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const base = '/api/v2/targets/' + target
  const path = (id) => base + '/threads/' + id
  const endpoint = path(thread) + '/transcript'
  const settings = [base + '/preferences', path(thread) + '/reading']
  let blocked = false,
    logins = 0
  const reads = []
  await ctx.routeWebSocket(
    (dest) => dest.href !== 'wss://' + origin.host + '/api/v2/events',
    (ws) => {
      blocked = true
      return ws.close()
    },
  )
  await ctx.route('**/*', (route) => {
    const req = route.request()
    const dest = new URL(req.url())
    const p = dest.pathname
    if (dest.origin === url) {
      if (req.method() === 'GET') {
        if (p.endsWith('/transcript')) {
          if (dest.searchParams.get('archived') !== 'false') blocked = true
          if (p === endpoint) reads.push(dest.searchParams.get('cursor'))
          else blocked = true
        }
        return route.continue()
      }
      if (req.method() === 'POST' && p === '/api/v2/auth/login' && ++logins === 1) return route.continue()
      if (req.method() === 'PATCH' && settings.includes(p)) return route.continue()
    }
    blocked = true
    return route.abort()
  })
  const page = await ctx.newPage()
  page.setDefaultTimeout(11000)
  const pane = page.locator('.transcript')
  const older = pane.getByRole('button', { name: '加载更早消息', exact: true })
  const top = pane.getByRole('button', { name: '重新加载已收起的更早消息', exact: true })
  const middle = pane.getByRole('button', { name: '重新加载已收起的记录', exact: true })
  const network = pane.getByRole('button', { name: /尚未同步/ })
  const limited = pane.getByText('历史较长，已暂停自动加载。', { exact: true })
  const marker = pane.locator('[data-message-key*="current"]')
  const rows = (n) =>
    pane.locator([n * 2, n * 2 - 1].map((id) => `[data-message-key*='"part-${id}"']`).join(','))
  const paint = () =>
    page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  const ready = () => older.and(page.locator(':enabled')).waitFor()
  const offset = () =>
    marker.evaluate(
      (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
    )
  const scrollTop = async () => {
    await pane.evaluate((el) => {
      el.scrollTop = 0
    })
    await paint()
    assert.equal(await pane.evaluate((el) => el.scrollTop), 0)
  }
  let received = false,
    updated = false
  let addedBytes = 0
  const replies = []
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const event = JSON.parse(payload)
      if (event.type !== 'transcript.live') return
      if (event.targetId !== target || event.epoch !== epoch || event.threadId !== thread) blocked = true
      for (const turn of event.turns) {
        if (turn.id === 'current') received = true
        if (turn.id === 'incoming') {
          addedBytes += Buffer.byteLength(JSON.stringify(turn))
          updated = true
        }
      }
    }),
  )
  page.on('response', (r) => {
    if (new URL(r.url()).pathname === endpoint) replies.push(r)
  })
  const cursors = [null]
  let bytes = 0
  async function pageAt(index) {
    const res = replies[index]
    assert.equal(res.status(), 200)
    const body = await res.body()
    assert.ok(body.length <= 256 * 1024)
    const data = JSON.parse(body)
    assert.ok(data.threadId === thread && data.epoch === epoch && data.targetId === target)
    assert.equal(reads[index], cursors[index])
    assert.ok(data.nextCursor)
    cursors.push(data.nextCursor)
    if (index === 0) {
      assert.equal(data.turns[0].id, 'current')
    } else {
      assert.deepEqual(
        data.turns.map((t) => t.id),
        ['part-' + index * 2, 'part-' + (index * 2 - 1)],
      )
      assert.ok(data.turns.every((t) => t.items.length === 15))
    }
    bytes += data.turns.reduce((n, t) => n + Buffer.byteLength(JSON.stringify(t)), 0)
  }
  async function press(button) {
    const response = page.waitForResponse((r) => new URL(r.url()).pathname === endpoint)
    await button.evaluate((el) => el.click())
    const reply = await response
    assert.equal(reply.status(), 200)
    await ready()
    await paint()
  }
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  stage = 'original transcript'
  await page.locator('.thread-list .thread-row').filter({ hasText: 'Live fixture' }).first().click()
  await rows(1).first().waitFor()
  await ready()
  await marker.waitFor()
  await paint()
  assert.equal(reads.length, 2)
  await pageAt(0)
  await pageAt(1)
  await marker.evaluate((el) => {
    const view = el.closest('.transcript')
    view.scrollTop += el.getBoundingClientRect().top - view.getBoundingClientRect().top - 48
  })
  await paint()
  const anchor = await offset()
  assert.ok(Math.abs(anchor - 48) < 3)
  const budget = 4 * 1024 * 1024
  const last = scenario === 'top' ? 20 : 22
  for (let i = 2; i <= last; i++) {
    stage = 'load older page ' + i
    await press(older)
    await pageAt(i)
    assert.equal(reads.length, i + 1)
    assert.equal(await rows(i).count(), 30)
    assert.ok(Math.abs((await offset()) - anchor) < 3)
    if (i === 20) {
      stage = 'below trim budget ' + bytes
      assert.ok(bytes < budget)
      assert.equal(await middle.count(), 0)
      assert.equal(await rows(20).count(), 30)
    }
  }
  stage = 'manual boundaries before native growth'
  assert.equal(await limited.count(), 0)
  assert.ok(received)
  let boundary = 20
  if (scenario === 'middle') {
    assert.ok(bytes > budget)
    assert.equal(await middle.count(), 1)
    assert.equal(await top.count(), 0)
    // The viewport and the just-requested page are both pinned. Locate
    // the cut by the missing turns, independently of the next HTTP request.
    const missing = []
    for (let n = 1; n <= last; n++) {
      const count = await rows(n).count()
      if (count === 0) missing.push(n)
      else assert.equal(count, 30)
    }
    stage = 'two consecutive pages collapsed ' + missing.join(',')
    assert.equal(missing.length, 2)
    boundary = missing[0]
    assert.ok(boundary > 1 && missing[1] === boundary + 1 && missing[1] < last)
  }
  stage = 'extend live tail'
  process.stdout.write('live\n')
  await pane.locator('[data-message-key*="incoming"]').first().waitFor()
  await paint()
  assert.ok(updated && bytes + addedBytes > budget)
  assert.equal(await network.count(), 0)
  assert.equal(await limited.count(), 0)
  assert.equal(reads.length, last + 1)
  if (scenario === 'top') {
    stage = 'scrolling to zero cannot reload the trimmed top'
    await top.waitFor()
    assert.equal(await middle.count(), 0)
    assert.equal(await rows(20).count(), 0)
    await scrollTop()
    assert.equal(reads.length, last + 1)
    stage = 'explicit reload at the top'
    await press(top)
    assert.equal(await top.count(), 0)
  } else {
    stage = 'explicit reload in the middle'
    assert.equal(await middle.count(), 1)
    await press(middle)
    assert.equal(await rows(boundary + 1).count(), 0)
    // Check this reloaded page directly. Making room for it may also create
    // a second boundary elsewhere in the window.
    assert.ok(
      await rows(boundary)
        .first()
        .evaluate((el) => el.closest('.turn')?.textContent.includes('重新加载已收起的记录')),
    )
    assert.ok(Math.abs((await offset()) - anchor) < 3)
  }
  stage = 'only the original signed continuation'
  assert.equal(await rows(boundary).count(), 30)
  assert.equal(await network.count(), 0)
  assert.equal(reads.at(-1), cursors[boundary])
  assert.equal(reads.length, last + 2)
  assert.equal(logins, 1)
  assert.equal(blocked, false)
  process.stdout.write(String(boundary) + '\n')
}
let browser
try {
  const config = await next()
  browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  await exercise(browser, config)
} catch {
  console.error('Chromium trim failed at ' + stage)
  process.exitCode = 1
} finally {
  await browser?.close()
  process.stdin.destroy()
}
