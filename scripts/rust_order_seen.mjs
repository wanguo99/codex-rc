// F21-116. Hold the server's actual H114 response while the mobile workbench reads beta twice.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createInterface } from 'node:readline'
import { engine, launchFixtureBrowser } from '../frontend/tests/fixture-browser.mjs'

const input = createInterface({ input: process.stdin })
const lines = input[Symbol.asyncIterator]()
const receive = async () => JSON.parse((await lines.next()).value)
const { origin, coordinator, password, views, thread, replies, versions, outcome, first } = await receive()
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
assert.match(coordinator.path, /^\/assets\/(?:sessionPreferences|SessionWorkspace)-[\w-]+\.js$/)
const coordinatorUrl = origin + coordinator.path
const { host, port } = new URL(origin)
assert.ok(Number(port) > 1023 && !['7002', '8001'].includes(port))
assert.equal(engine, 'chromium')
const [alpha, beta] = views
const order = origin + '/api/v2/session-order'
const base = (v) => origin + '/api/v2/targets/' + v.targetId
const prefs = (v) => base(v) + '/preferences'
const key = (v) => JSON.stringify([v.targetId, v.epoch, thread])
const binding = (v) => ({ connectionEpoch: v.epoch, scope: v.scope, revision: v.revision })
const blocked = []
const patches = []
const receipts = []
const saved = outcome === 'saved'
const removed = outcome === 'removed'
const failed = outcome === 'failed'

async function list(page, ordered, mode, busy = false, seen = false) {
  await page.waitForFunction(
    ({ keys, mode, busy, read }) => {
      const rows = document.querySelectorAll('.thread-list .thread-entry')
      return (
        document.querySelector('select[aria-label="会话排序"]')?.value === mode &&
        rows.length === keys.length &&
        keys.every((id, i) => {
          const row = rows[i]
          return (
            row.dataset.sessionKey === id &&
            row.querySelector('.session-title-text')?.textContent.trim() === 'Shared thread' &&
            !!row.querySelector('.row-reorderable') === (!busy && keys.length > 1) &&
            !!row.querySelector('[aria-label="未读消息"]') === (id !== read)
          )
        })
      )
    },
    { keys: ordered.map(key), mode, busy, read: seen ? key(beta) : null },
  )
}

// Only the second visit is gated. Forward each real GET through the existing
// context route and keep the normal visibility and markSeen deadline running.
async function orderedVisit(page, read) {
  const path = base(beta) + '/threads/' + thread + '/'
  const history = path + 'transcript?archived=false'
  const control = path + 'control'
  const reading = (url) => url.startsWith(path + 'reading?')
  const matches = ({ href }) => href === history || href === control || reading(href)
  const historyFirst = first === 'history'
  const release = Promise.withResolvers()
  const afterControl = Promise.withResolvers()
  const requests = new Set()
  const gate = async (route) => {
    const request = route.request()
    if (request.method() === 'GET') {
      requests.add(request)
      const url = request.url()
      if (historyFirst && url === control) await release.promise
      if (historyFirst ? reading(url) : url === history) await afterControl.promise
    }
    await route.fallback()
  }
  async function completed(url) {
    const req = await page.waitForEvent('requestfinished', (r) => requests.has(r) && r.url() === url)
    const response = await req.response()
    assert.equal(response.status(), 200)
    assert.notEqual(response.headers()['x-rc-stub'], 'true')
  }
  async function deliver() {
    if (historyFirst) {
      // H108 has arrived and the bookmark is in flight before we permit H086.
      await Promise.all([
        completed(history),
        page.waitForRequest((r) => r.method() === 'GET' && reading(r.url())),
      ])
    }
    const delivered = completed(control)
    release.resolve()
    await delivered
    await page.evaluate(async () => {
      for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame)
    })
    afterControl.resolve()
  }
  await page.route(matches, gate)
  try {
    await Promise.all([deliver(), read()])
  } finally {
    release.resolve()
    afterControl.resolve()
    await page.unroute(matches, gate)
  }
}

// Count calls in the shipped JS without replacing markSeen or injecting a store into the page.
// takePreciseCoverage resets the counters so the first visit cannot satisfy the second.
async function readTwice(page, row) {
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Profiler.enable')
  await cdp.send('Profiler.startPreciseCoverage', { callCount: true, detailed: false })
  try {
    const read = async (visit) => {
      await cdp.send('Profiler.takePreciseCoverage')
      const [response] = await Promise.all([
        page.waitForResponse(base(beta) + '/threads/' + thread + '/transcript?archived=false'),
        row.tap(),
      ])
      assert.equal(response.status(), 200)
      assert.notEqual(response.headers()['x-rc-stub'], 'true')
      const history = await response.json()
      assert.equal(history.targetId, beta.targetId)
      assert.equal(history.epoch, beta.epoch)
      assert.equal(history.threadId, thread)
      const answer = history.turns.at(-1).items.at(-1)
      assert.equal(answer.text, replies[1])
      assert.equal(answer.contentVersion, versions[1])
      await page.locator('.transcript').getByText(replies[1], { exact: true }).waitFor()
      const deadline = Date.now() + 5000
      const offsets = new Set()
      const scripts = new Set()
      for (;;) {
        const { result } = await cdp.send('Profiler.takePreciseCoverage')
        const hits = result.filter((script) => script.url === coordinatorUrl)
        for (const script of hits) {
          scripts.add(script.scriptId)
          for (const fn of script.functions) {
            if (fn.ranges[0].count) offsets.add(fn.ranges[0].startOffset)
          }
        }
        const marks = hits
          .flatMap((script) => script.functions)
          .filter((fn) => fn.functionName === 'markSeen' && fn.ranges[0].count > 0)
        if (marks.length) break
        if (Date.now() >= deadline) {
          // Inspect completed reads only after timeout. Keep URLs and object IDs out of the log.
          const diagnostic = await page.locator('.transcript').evaluate(
            (el, paths) => ({
              visible: document.visibilityState === 'visible',
              bottom: el.scrollHeight - el.clientHeight - el.scrollTop,
              reads: performance
                .getEntriesByType('resource')
                .flatMap(({ name, responseEnd, responseStatus }) => {
                  const kind = paths[name.split('?')[0]]
                  return kind ? [{ kind, end: Math.round(responseEnd), status: responseStatus }] : []
                })
                .sort((a, b) => a.end - b.end),
            }),
            {
              [origin + '/api/v2/targets']: 'targets',
              [base(beta) + '/operations']: 'operations',
              [base(beta) + '/threads/' + thread + '/control']: 'control',
              [base(beta) + '/threads/' + thread + '/transcript']: 'transcript',
              [base(beta) + '/threads/' + thread + '/reading']: 'reading',
            },
          )
          console.error({ outcome, visit, scripts: scripts.size, offsets: [...offsets], ...diagnostic })
          assert.fail('visible reply did not reach markSeen in ' + coordinator.path)
        }
        await page.evaluate(() => new Promise(requestAnimationFrame))
      }
    }
    for (let visit = 0; visit < 2; visit++) {
      if (visit === 1 && first) await orderedVisit(page, () => read(visit))
      else await read(visit)
      await page.getByRole('button', { name: '返回会话列表', exact: true }).tap()
      await row.waitFor()
      await list(page, [beta, alpha], 'manual', true)
      assert.deepEqual(patches, [order])
    }
  } finally {
    await cdp.detach()
  }
}

async function changedCatalog(page) {
  const response = await page.waitForResponse(async (r) => {
    if (![base(beta) + '/active-threads', base(beta) + '/threads'].includes(r.url().split('?')[0]))
      return false
    return (
      r.ok() && (await r.json()).threads.some((t) => t.id === thread && t.lastAgentVersion !== versions[1])
    )
  })
  const catalog = await response.json()
  assert.equal(catalog.epoch, beta.epoch)
  assert.equal(catalog.targetId, beta.targetId)
  return catalog.threads.find((t) => t.id === thread)
}

async function run(browser) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: true,
    viewport: { width: 390, height: 844 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  const captured = Promise.withResolvers()
  const events = 'wss://' + host + '/api/v2/events'
  let delivered = false
  page.on('pageerror', () => blocked.push('page error'))
  page.on('response', (response) => {
    if (response.url() === order) delivered = true
  })
  await context.routeWebSocket(
    (url) => url.href !== events,
    (socket) => {
      blocked.push('foreign socket')
      return socket.close()
    },
  )
  await context.route('**/*', (route) => {
    const request = route.request()
    const url = request.url()
    const method = request.method()
    if (new URL(url).origin === origin) {
      if (method === 'GET') return route.continue()
      if (method === 'POST' && url === origin + '/api/v2/auth/login') return route.continue()
      if (method === 'PATCH') {
        patches.push(url)
        if (url === order && patches.length === 1) return captured.resolve(route)
        if (url === prefs(beta) && delivered && saved && patches.length === 2) return route.continue()
      }
    }
    blocked.push(method)
    return route.abort()
  })
  const scriptResponse = page.waitForResponse(coordinatorUrl)
  await page.goto(origin + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const [initial, socket] = await Promise.all([
    page.waitForResponse(prefs(beta)),
    page.waitForEvent('websocket'),
    page.locator('button[type=submit]').click(),
  ])
  assert.equal(socket.url(), events)
  const device = initial.request().headers()['x-rc-device']
  assert.ok(device)
  assert.deepEqual(await initial.json(), beta)
  await list(page, views, 'recent')
  const script = await scriptResponse
  assert.equal(script.status(), 200)
  assert.notEqual(script.headers()['x-rc-stub'], 'true')
  assert.equal(
    createHash('sha256')
      .update(await script.body())
      .digest('hex'),
    coordinator.sha256,
  )
  const rows = page.locator('.thread-list .thread-entry')
  const [left, right] = replies.map((text) => rows.filter({ hasText: text }).locator('.thread-row'))
  await left.dragTo(right)
  await list(page, [beta, alpha], 'manual', true)
  const route = await captured.promise
  assert.equal(route.request().headers()['x-rc-device'], device)
  const targets = [beta, alpha].map((v, i) => ({
    targetId: v.targetId,
    ...binding(v),
    positions: { [thread]: i },
  }))
  assert.deepEqual(route.request().postDataJSON(), { pinned: false, targets })
  if (failed) {
    console.log('ordering')
    assert.ok((await receive()).ready)
  }
  const response = await route.fetch({ maxRedirects: 0 })
  assert.equal(response.status(), failed ? 409 : 200)
  assert.notEqual(response.headers()['x-rc-stub'], 'true')
  const result = await response.json()
  if (failed) {
    assert.equal(result.code, 'HTTP_409')
    assert.equal(result.detail, '其他设备已更新偏好，请刷新后重试。')
  } else {
    assert.deepEqual(
      result,
      [beta, alpha].map((v, i) => ({
        ...v,
        revision: 1,
        manualRanks: { [thread]: i },
        data: { ...v.data, manualOrder: [thread] },
      })),
    )
    receipts.push(result)
  }
  await readTwice(page, right)
  const changed = outcome === 'newer' && changedCatalog(page)
  console.log('read-twice')
  const [next, row] = await Promise.all([receive(), changed])
  if (outcome === 'newer') {
    assert.notEqual(next.version, versions[1])
    assert.equal(row.lastAgentVersion, next.version)
    assert.equal(row.lastMessage.preview, next.preview)
    await rows.first().getByText(next.preview, { exact: true }).waitFor()
    await list(page, [beta, alpha], 'manual', true)
  } else if (removed) {
    assert.ok(next.removed)
    await list(page, [alpha], 'manual', true)
  } else assert.ok(next.ready)
  assert.equal(socket.isClosed(), false)
  assert.equal(delivered, false)
  assert.deepEqual(patches, [order])
  const [reply, mark] = await Promise.all([
    page.waitForResponse(order),
    saved && page.waitForResponse((r) => r.url() === prefs(beta) && r.request().method() === 'PATCH'),
    route.fulfill({ response }),
  ])
  assert.equal(reply.status(), response.status())
  assert.deepEqual(await reply.json(), result)
  if (saved) {
    const seen = { [thread]: versions[1] }
    const data = { ...result[0].data, seen }
    assert.equal(mark.request().headers()['x-rc-device'], device)
    assert.deepEqual(mark.request().postDataJSON(), { ...binding(result[0]), data })
    assert.equal(mark.status(), 200)
    assert.notEqual(mark.headers()['x-rc-stub'], 'true')
    const receipt = await mark.json()
    assert.deepEqual(receipt, { ...result[0], revision: 2, data })
    receipts.push(receipt)
  }
  const finalRows = removed ? [alpha] : failed ? views : [beta, alpha]
  const settled = () => list(page, finalRows, failed || removed ? 'recent' : 'manual', false, saved)
  await settled()
  await page.reload()
  await settled()
  if (outcome === 'newer') await rows.first().getByText(next.preview, { exact: true }).waitFor()
  assert.deepEqual(patches, saved ? [order, prefs(beta)] : [order])
  assert.deepEqual(blocked, [])
  console.log(JSON.stringify(receipts))
}

const browser = await launchFixtureBrowser()
try {
  await run(browser)
} finally {
  input.close()
  await browser.close()
}
