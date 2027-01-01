// Two original workbenches. No synthetic HTTP responses, WSS frames or client clock.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'

const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
const input = createInterface({ input: process.stdin, terminal: false })[Symbol.asyncIterator]()
const { url, password, target, epoch, active, other } = JSON.parse((await input.next()).value)
const origin = new URL(url)
const websocket = 'wss://' + origin.host + '/api/v2/events'
const base = '/api/v2/targets/' + target
const thread = (id) => base + '/threads/' + id
const draft = '未发送的合成草稿'
const browsers = []
let stage = 'setup'

async function signal(name) {
  process.stdout.write(name + '\n')
  assert.equal((await input.next()).value, 'ok')
}
async function until(test) {
  const end = Date.now() + 8000
  while (!(await test())) {
    assert.ok(Date.now() < end)
    await delay(30)
  }
}

async function client() {
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  browsers.push(browser)
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const device = { sockets: [], reads: [], selected: active, blocked: false, logins: 0 }
  const allowed = [base + '/preferences', thread(active) + '/reading', thread(other) + '/reading']
  await ctx.route('**/*', (route) => {
    const req = route.request()
    const dest = new URL(req.url())
    const path = dest.pathname
    if (dest.origin === url) {
      if (req.method() === 'GET') {
        if (path.endsWith('/transcript')) {
          if (
            path !== thread(device.selected) + '/transcript' ||
            dest.searchParams.get('archived') !== 'false'
          )
            device.blocked = true
          if (device.selected === active) device.reads.push(dest.searchParams.get('cursor'))
        }
        return route.continue()
      }
      if (req.method() === 'PATCH' && allowed.includes(path)) return route.continue()
      if (req.method() === 'POST' && path === '/api/v2/auth/login' && ++device.logins === 1)
        return route.continue()
    }
    device.blocked = true
    return route.abort()
  })
  await ctx.routeWebSocket(
    (dest) => dest.href !== websocket,
    (ws) => {
      device.blocked = true
      return ws.close()
    },
  )
  const page = await ctx.newPage()
  page.setDefaultTimeout(10000)
  page.on('websocket', (socket) => {
    const stream = { subscriptions: [], starts: [], closed: false }
    device.sockets.push(stream)
    socket.on('close', () => {
      stream.closed = true
    })
    socket.on('framesent', ({ payload }) => {
      const msg = JSON.parse(payload)
      if (msg.type === 'transcript.subscribe' && msg.scope) {
        stream.subscriptions.push(msg)
        if (
          msg.scope.threadId !== device.selected ||
          msg.scope.target !== target ||
          msg.scope.epoch !== epoch
        )
          device.blocked = true
      }
    })
    socket.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'targets.changed' && stream.map === undefined) {
        stream.map = frame.targets[target]?.epoch === epoch && frame.transcriptRecoveryV1 === true
      }
      if (frame.type !== 'transcript.live') return
      if (
        frame.threadId !== device.selected ||
        frame.epoch !== epoch ||
        frame.targetId !== target ||
        payload.includes(device.selected === active ? 'Private message' : 'Live message')
      )
        device.blocked = true
      if (!stream.starts.some((s) => s.subscription === frame.subscription)) {
        stream.starts.push({
          subscription: frame.subscription,
          id: frame.streamId,
          keys: frame.turns.flatMap((turn) => turn.items.map((item) => [turn.id, item.id])),
          initial:
            frame.reset &&
            frame.seq === 1 &&
            frame.resetReason === 'initial' &&
            !('baseSeq' in frame) &&
            frame.turns.length <= 2,
        })
      }
    })
  })
  const pane = page.locator('.transcript')
  const row = (n) => pane.getByText('Live message ' + n, { exact: true })
  const select = (name) => page.locator('.thread-list .thread-row').filter({ hasText: name }).first().click()
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  await select('Live fixture')
  await row(0).waitFor()
  await until(() => device.sockets[0]?.starts.length)
  return Object.assign(device, { page, pane, row, select })
}

function first(device, index) {
  const stream = device.sockets[index]
  stage = 'targets.changed advertises transcriptRecoveryV1 for current epoch'
  assert.ok(stream.map)
  stage = 'recovery opt-in and bounded seq 1 reset'
  assert.equal(stream.subscriptions.length, 1)
  const sub = stream.subscriptions[0]
  assert.ok(sub.transcriptRecoveryV1)
  assert.equal(stream.starts.length, 1)
  const [start] = stream.starts
  assert.equal(start.subscription, sub.subscription)
  assert.ok(start.initial)
  assert.match(start.id, /^[0-9a-f]{32}$/)
  return start.id
}

// Find the one existing native socket and close it. Freeze just this renderer
// until the missed turns have reached the other browser, then let the
// application's own reconnect timer run.
async function disconnect(device) {
  const session = await device.page.context().newCDPSession(device.page)
  const group = 'fixture'
  const { result } = await session.send('Runtime.evaluate', {
    expression: 'WebSocket.prototype',
    objectGroup: group,
  })
  const { objects } = await session.send('Runtime.queryObjects', {
    prototypeObjectId: result.objectId,
    objectGroup: group,
  })
  const closed = await session.send('Runtime.callFunctionOn', {
    objectId: objects.objectId,
    arguments: [{ value: websocket }],
    functionDeclaration:
      'function(url){const found=Array.from(this).filter(ws=>ws.url===url&&ws.readyState===1); if(found.length!==1)return false;found[0].close(4001);return true}',
  })
  assert.ok(closed.result.value)
  await session.send('Runtime.releaseObjectGroup', { objectGroup: group })
  await session.send('Page.setWebLifecycleState', { state: 'frozen' })
  return async () => {
    await session.send('Page.setWebLifecycleState', { state: 'active' })
    await session.detach()
  }
}

async function exercise() {
  assert.equal(origin.origin, url)
  assert.equal(origin.hostname, '127.0.0.1')
  assert.equal(origin.protocol, 'https:')
  assert.ok(Number(origin.port) > 1023 && origin.port !== '7002')
  stage = 'two authenticated subscriptions'
  const a = await client()
  const b = await client()
  const ids = new Set([first(a, 0), first(b, 0)])
  stage = 'independent streams'
  assert.equal(ids.size, 2)
  stage = 'shared live turn'
  await signal('both')
  await Promise.all([a.row(1).waitFor(), b.row(1).waitFor()])
  stage = 'reader anchor and draft'
  const input = b.page.getByLabel('会话消息输入')
  await input.fill(draft)
  await b.pane.hover()
  await b.page.mouse.wheel(0, -460)
  await until(() =>
    b.pane.evaluate((el) => el.scrollTop > 100 && el.scrollHeight - el.scrollTop - el.clientHeight > 300),
  )
  const original = await b.row(0).elementHandle()
  const anchor = () => original.evaluate((el) => (el.isConnected ? el.getBoundingClientRect().top : null))
  const top = await anchor()
  const gap = b.pane.getByRole('button', { name: /加载中间记录/ })
  async function miss(begin, end) {
    stage = 'interrupt only the second WSS'
    const index = b.sockets.length
    const unfreeze = await disconnect(b)
    await signal('offline')
    for (let i = begin; i <= end; i++) {
      stage = 'uninterrupted turn ' + i
      await signal('advance')
      await a.row(i).waitFor()
    }
    stage = 'automatic reconnect'
    await unfreeze()
    await until(() => b.sockets[index]?.starts.length)
    await signal('online')
    ids.add(first(b, index))
    assert.ok(b.sockets[index - 1].closed)
    assert.equal(ids.size, index + 2)
    stage = 'reconnected snapshot turn and item identities'
    assert.deepEqual(
      b.sockets[index].starts[0].keys,
      [end - 1, end].map((n) => ['turn-' + n, 'answer-' + n]),
    )
  }
  async function checkAnchor() {
    stage = 'position preserved'
    const restored = await anchor()
    assert.ok(Number.isFinite(top) && Number.isFinite(restored) && Math.abs(restored - top) < 3)
    assert.equal(await input.inputValue(), draft)
  }
  await miss(2, 2)
  stage = 'one overlapping turn joins without a history request'
  await b.row(2).waitFor()
  await b.page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  )
  assert.deepEqual(a.reads, [null])
  assert.deepEqual(b.reads, [null])
  assert.equal(await gap.count(), 0)
  assert.equal(await b.row(1).count(), 1)
  assert.equal(await b.row(2).count(), 1)
  await checkAnchor()

  await miss(3, 8)
  stage = 'two automatic gap reads'
  await b.row(6).waitFor()
  await gap.waitFor()
  assert.equal(await b.row(5).count(), 0)
  assert.deepEqual(b.reads.map(Boolean), [false, false, true])
  assert.deepEqual(a.reads, [null])
  await checkAnchor()
  stage = 'manual gap closure'
  await gap.click()
  await b.row(4).waitFor()
  await gap.click()
  await gap.waitFor({ state: 'detached' })
  await b.row(3).waitFor()
  assert.deepEqual(b.reads.map(Boolean), [false, false, true, true, true])
  assert.equal(new Set(b.reads.slice(2)).size, 3)
  assert.ok(await original.evaluate((el) => el.isConnected))
  stage = 'old and new messages occur once'
  for (const device of [a, b]) for (let i = 0; i <= 8; i++) assert.equal(await device.row(i).count(), 1)
  stage = 'independent second thread'
  a.selected = other
  await a.select('History fixture')
  await a.pane.getByText('Private message 0', { exact: true }).waitFor()
  await until(() => a.sockets[0].starts.length === 2)
  await signal('private')
  await a.pane.getByText('Private message 1', { exact: true }).waitFor()
  await signal('advance')
  await b.row(9).waitFor()
  stage = 'no mixed payloads, no replay'
  assert.equal(await a.pane.getByText(/Live message/).count(), 0)
  assert.equal(await b.pane.getByText(/Private message/).count(), 0)
  assert.equal(await input.inputValue(), draft)
  assert.ok(!a.sockets[0].closed && !b.sockets[2].closed)
  assert.equal(a.sockets.length, 1)
  assert.equal(b.sockets.length, 3)
  assert.equal(a.sockets[0].starts.length, 2)
  assert.equal(b.sockets[1].starts.length, 1)
  assert.equal(b.sockets[2].starts.length, 1)
  assert.equal(a.reads.length, 1)
  assert.equal(b.reads.length, 5)
  assert.ok(!a.blocked && !b.blocked)
  await signal('done')
}
try {
  await exercise()
} catch {
  console.error('Chromium failed at ' + stage)
  process.exitCode = 1
} finally {
  await Promise.all(browsers.map((browser) => browser.close()))
  process.stdin.destroy()
}
