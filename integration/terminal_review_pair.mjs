// Local test only. Delay one unmodified asset and observe actual service frames.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'
import { stdin } from 'node:process'
import { setTimeout as delay } from 'node:timers/promises'

const lines = createInterface({ input: stdin })[Symbol.asyncIterator]()
async function read() {
  return JSON.parse((await lines.next()).value)
}
const send = (step, fields) => console.log(JSON.stringify({ step, ...fields }))
async function action(step) {
  send(step)
  return await read()
}

const { url, password, scope, engine, view, condition } = await read()
const { origin, host, port } = new URL(url)
assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
assert.ok(url === origin && Number(port) >= 1024 && !['7002', '8001'].includes(port))
const browsers = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const terminal = 'wss://' + host + '/api/v2/terminal'
const events = 'wss://' + host + '/api/v2/events'
const touch = view === 'touch'
const activate = (item) => touch ? item.tap() : item.click()
const gate = Promise.withResolvers()
let browser

async function exercise() {
  browser = await browsers[engine].launch(
    engine === 'firefox' ? { firefoxUserPrefs: { 'network.proxy.type': 0 } } : {},
  )
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: touch,
    viewport: touch ? { width: 375, height: 812 } : { width: 1280, height: 800 },
  })
  let blocked = 0
  await context.route('**/*', (route) => {
    const target = new URL(route.request().url())
    if (target.origin === origin && !/\/(messages|resume|project-files)$/.test(target.pathname))
      return route.continue()
    blocked++
    return route.abort()
  })
  await context.routeWebSocket(
    (target) => target.href !== events && target.href !== terminal,
    (socket) => {
      blocked++
      return socket.close()
    },
  )
  const page = await context.newPage()
  page.setDefaultTimeout(13000)
  const button = (name) => page.getByRole('button', { name, exact: true })
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const region = menu.getByRole('region', { name: '常用操作', exact: true })
  const summary = region.locator('.terminal-summary')
  const unknown = page.getByText('终端状态未知，已保留上次记录。', { exact: true })
  const pane = page.getByRole('region', { name: 'SSH 终端', includeHidden: true })
  const chunk = '**/assets/inspect-*.js'
  const controls = [], replies = [], sockets = [], order = []
  let terminalPaneLoads = 0, inputBytes = 0, imports = 0, eventSockets = 0, errors = 0
  page.on('pageerror', () => errors++)
  page.on('request', (req) => {
    if (/\/assets\/SshTerminal-[^/]+\.js$/.test(req.url())) terminalPaneLoads++
  })
  page.on('websocket', (ws) => {
    if (ws.url() === events) eventSockets++
    if (ws.url() !== terminal) return
    const socketNumber = sockets.push(ws)
    ws.on('framesent', ({ payload }) => {
      if (Buffer.isBuffer(payload)) inputBytes += payload.length
      else controls.push(JSON.parse(payload))
    })
    ws.on('framereceived', ({ payload }) => {
      if (Buffer.isBuffer(payload)) blocked++
      else {
        order.push(socketNumber)
        replies.push(JSON.parse(payload))
      }
    })
  })
  // Observe native close calls before allowing the in-flight synthetic read to finish.
  await page.addInitScript(() => {
    const original = WebSocket.prototype.close
    window.fixtureInventoryCloses = 0
    window.fixtureInventoryClosed = 0
    window.fixtureLateMessages = 0
    WebSocket.prototype.close = function (...args) {
      if (this.url === 'wss://' + location.host + '/api/v2/terminal' && this.readyState === 1) {
        window.fixtureInventoryCloses++
        this.addEventListener('message', () => window.fixtureLateMessages++)
        this.addEventListener('close', () => window.fixtureInventoryClosed++, { once: true })
      }
      return Reflect.apply(original, this, args)
    }
  })
  await page.route(chunk, async (route) => {
    imports++
    await gate.promise
    await route.continue()
  })

  async function close() {
    if (await menu.isVisible()) await activate(button('关闭会话管理'))
    await menu.waitFor({ state: 'hidden' })
  }
  async function select(title, epoch) {
    await close()
    if (touch && await button('返回会话列表').isVisible()) await activate(button('返回会话列表'))
    const row = page.locator('.thread-row').filter({ hasText: title })
    await activate(row)
    await page.waitForFunction(({ title, epoch }) => {
      const state = history.state?.codexRcOpenSession
      return state?.epoch === epoch && document.querySelector('.chat-header')?.innerText.includes(title)
    }, { title, epoch })
    await activate(button('当前会话更多操作'))
    await region.waitFor()
  }
  async function empty() {
    await region.waitFor()
    assert.equal(await summary.count(), 0)
    assert.equal(await unknown.count(), 0)
  }
  async function active() {
    await summary.filter({ hasText: /终端 ×1 · 运行中 · 上次确认/ }).waitFor()
    assert.equal(await summary.getAttribute('aria-busy'), 'false')
    assert.ok(await summary.isEnabled())
  }
  async function busy() {
    await summary.filter({ hasText: '正在核对终端' }).waitFor()
    assert.equal(await summary.getAttribute('aria-busy'), 'true')
    assert.ok(await summary.isDisabled())
    await summary.evaluate((el) => el.click())
  }
  function signals(n) {
    assert.equal(sockets.length, n)
    assert.equal(controls.length, n)
    assert.equal(new Set(controls.map((frame) => frame.pageId)).size, n)
    for (const frame of controls) {
      assert.deepEqual(Object.keys(frame).sort(), ['epoch', 'pageId', 'targetId', 'threadId', 'type'])
      assert.equal(frame.type, 'inspect')
      assert.match(frame.pageId, /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/)
      for (const key of ['epoch', 'targetId', 'threadId']) assert.equal(frame[key], scope[key])
    }
    assert.equal(inputBytes, 0)
  }
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await activate(page.locator('button[type=submit]'))
  await select('History fixture', scope.epoch)
  await active()
  assert.ok(eventSockets >= 1)
  assert.equal(imports, 0)
  signals(0)
  send('visible')

  const loading = page.waitForRequest(chunk)
  await activate(summary)
  await loading
  await busy()
  signals(0)
  send('loading')
  if (condition === 'switch') {
    await select('Live fixture', scope.epoch)
    await empty()
    send('other')
  } else {
    assert.equal(await action('disconnect'), true)
    await summary.waitFor({ state: 'detached' })
    await close()
    send('cleared')
    const fresh = await action('reconnect')
    assert.ok(fresh && fresh !== scope.epoch)
    scope.epoch = fresh
    // On a phone the application restores the prior session automatically.
    // Wait for its new identity before navigating back to the list.
    if (touch) {
      await page.waitForFunction(
        (epoch) => history.state?.codexRcOpenSession?.epoch === epoch &&
          document.querySelector('.chat-header .back')?.getBoundingClientRect().height,
        fresh,
      )
    }
  }
  const response = page.waitForResponse(chunk)
  gate.resolve()
  const asset = await response
  assert.equal(asset.status(), 200)
  const inspectSha256 = createHash('sha256').update(await asset.body()).digest('hex')
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
  signals(0)
  assert.equal(await unknown.count(), 0)
  send('discard', { inspectSha256, terminalSockets: sockets.length })

  await select('History fixture', scope.epoch)
  await active()
  signals(0)
  send('reselected')
  await activate(summary)
  await summary.filter({ hasText: /终端 ×1 · 前台空闲 · 上次确认/ }).waitFor()
  assert.equal(await summary.getAttribute('aria-busy'), 'false')
  signals(1)
  assert.equal(replies.length, 1)
  assert.deepEqual(order, [1])
  assert.equal(replies[0].type, 'inventory')
  const slots = replies[0].slots
  assert.equal(slots.length, 1)
  assert.equal(slots[0].slot, 2)
  assert.equal(slots[0].state, 'idle')
  assert.equal(slots[0].instance, 'b'.repeat(32))
  send('inventory', { inspections: controls.length, matchedScope: true, replacement: true })

  if (condition === 'switch') {
    const closed = await page.evaluate(() => window.fixtureInventoryCloses)
    await activate(summary)
    await busy()
    assert.equal(await action('hold'), true)
    signals(2)
    await select('Live fixture', scope.epoch)
    await empty()
    await page.waitForFunction((before) => window.fixtureInventoryCloses === before + 1, closed)
    assert.equal(replies.length, 1)
    send('cancel')
    assert.equal(await action('release'), true)
    await page.waitForFunction(() => window.fixtureInventoryClosed === 2)
    await delay(250)
    await empty()
    signals(2)
    // Report transport and page observations separately. The outer driver
    // still treats any post-cancellation inventory on the wire as non-quiet.
    const lateMessages = await page.evaluate(() => window.fixtureLateMessages)
    assert.equal(lateMessages, 0)
    assert.ok(replies.length === 1 || replies.length === 2)
    if (replies.length === 2) {
      assert.deepEqual(order, [1, 2])
      assert.equal(replies[1].type, 'inventory')
      assert.equal(replies[1].slots.length, 1)
      for (const field of ['slot', 'instance', 'state'])
        assert.equal(replies[1].slots[0][field], slots[0][field])
    }
    send('settled', { lateMessages, lateInventoryFrames: replies.length - 1 })
  }
  assert.equal(await pane.count(), 0)
  assert.equal(imports, 1)
  assert.equal(terminalPaneLoads, 0)
  assert.equal(blocked + errors, 0)
  assert.equal(await unknown.count(), 0)
  await context.close()
  send('done', { inspections: controls.filter((x) => x.type === 'inspect').length,
    terminalSockets: sockets.length, opens: controls.filter((x) => x.type === 'open').length,
    inputBytes, terminalPaneLoads })
}

try {
  await exercise()
} catch (error) {
  const nodeLine = Number(error.stack?.match(/terminal_review_pair\.mjs:(\d+):\d+/)?.[1] || 0)
  console.log(JSON.stringify({ failure: 'browser', nodeLine }))
  process.exitCode = 1
} finally {
  gate.resolve()
  if (browser) await browser.close()
  stdin.destroy()
}
