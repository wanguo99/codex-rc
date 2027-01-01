// Original workbench, renderer clock only. Every API response and WSS frame comes from the private service.
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { networkInterfaces } from 'node:os'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'

const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const lines = createInterface({ input: process.stdin })
const input = lines[Symbol.asyncIterator]()
async function receive() {
  const line = await input.next()
  assert.ok(!line.done)
  return JSON.parse(line.value)
}
async function exchange(event) {
  process.stdout.write(JSON.stringify(event) + '\n')
  assert.equal(await receive(), true)
}
const step = (step) => exchange({ step })
const { url, password, label, name, stable, newer, offlineRecheck } = await receive()
const actions = { cadence: ['install'], manual: ['configure', 'check'] }[name] ?? []
assert.ok(
  Object.values(networkInterfaces())
    .flat()
    .every((item) => item.internal),
)
const origin = new URL(url)
assert.equal(origin.origin, url)
assert.equal(origin.hostname, '127.0.0.1')
assert.equal(origin.protocol, 'https:')
assert.ok(Number(origin.port) > 1023 && !['7002', '8001'].includes(origin.port))
const updates = url + '/api/v2/admin/updates'
const identity = url + '/api/v2/auth/session'
const events = 'wss://' + origin.host + '/api/v2/events'
const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
const context = await browser.newContext({
  ignoreHTTPSErrors: true,
  serviceWorkers: 'block',
  reducedMotion: 'reduce',
  viewport: { width: 1360, height: 850 },
})
const page = await context.newPage()
page.setDefaultTimeout(10000)
const button = (root, name) => root.getByRole('button', { name, exact: true })
const panel = page.getByRole('dialog', { name: '系统设置' })
const floating = page.locator('.update-float')
const notice = page.locator('.service-notice')
const reads = []
const background = new Set()
const sockets = []
const periods = []
const assets = []
const capabilities = []
let stage = 'login'
let hold
let permit = false
// Keep only timing relative to the fixture steps and transport outcomes.
// HTTP rejections are responses, while cancelled reads are request failures.
const identityReads = new Map()
page.on('request', (request) => {
  if (request.url() === identity) identityReads.set(request, { stage, status: 'pending' })
})
page.on('response', (response) => {
  const read = identityReads.get(response.request())
  if (read) read.status = response.status()
})
page.on('requestfailed', (request) => {
  const read = identityReads.get(request)
  if (!read) return
  if (read.status === 'pending') read.status = 'failed'
  read.failure = request.failure()?.errorText.match(/^net::ERR_[A-Z_]+$/)?.[0] ?? 'transport'
})
let blocked = false
let posts = 0
let sequence = 0

async function until(predicate) {
  // Wall time is a watchdog for IPC and real HTTPS. It never measures UI intervals.
  const deadline = performance.now() + 10000
  while (!(await predicate())) {
    assert.ok(performance.now() < deadline)
    await delay(10)
  }
}

async function settle() {
  // Flush the renderer's fetch continuations without advancing its timers.
  await page.evaluate(
    () =>
      new Promise((resolve) => {
        const { port1, port2 } = new MessageChannel()
        port1.onmessage = () => {
          port1.close()
          port2.close()
          resolve()
        }
        port2.postMessage(null)
      }),
  )
}

async function advance(ms) {
  // A large renderer jump must not expire unrelated real HTTPS requests in
  // flight. The deliberately delayed H006 is measured separately.
  if (ms >= 1000) {
    await until(async () => {
      if (background.size) return false
      await settle()
      return !background.size
    })
  }
  await page.clock.fastForward(ms)
  await settle()
}

async function routeRequests(route) {
  const req = route.request()
  const target = new URL(req.url())
  if (target.origin === url) {
    if (req.method() === 'GET') {
      if (/^\/assets\/[\w./-]+\.(js|css)$/.test(target.pathname)) {
        const response = await route.fetch({
          headers: { ...req.headers(), 'accept-encoding': 'identity' },
          maxRedirects: 0,
          maxRetries: 0,
        })
        const bytes = await readFile('frontend/dist' + target.pathname)
        assets.push(response.status() === 200 && (await response.body()).equals(bytes))
        return route.fulfill({ response })
      }
      if (target.href === updates) {
        assert.ok(req.headers()['x-rc-device'])
        reads.push(req)
        if (hold) {
          const barrier = hold
          hold = undefined
          const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
          assert.equal(response.status(), 200)
          barrier.request = req
          await barrier.release.promise
          return route.fulfill({ response }).catch(() => {
            assert.ok(req.failure())
          })
        }
      }
      return route.continue()
    }
    if (req.method() === 'POST') {
      if (['/api/v2/auth/login', '/api/v2/auth/logout'].includes(target.pathname)) return route.continue()
      if (target.href === updates) {
        const action = actions[posts++]
        const body = req.postDataJSON()
        if (
          permit &&
          body.action === action &&
          body.target === (action === 'install' ? stable : null) &&
          req.headers()['x-rc-device']
        ) {
          permit = false
          return route.continue()
        }
      }
    }
  }
  blocked = true
  return route.abort()
}

function observe(socket) {
  const data = { maps: 0, notices: 0, closed: false, visible: 0, pings: [], pongs: 0 }
  sockets.push(data)
  if (socket.url() !== events) blocked = true
  socket.on('close', () => {
    data.closed = true
  })
  socket.on('framesent', ({ payload }) => {
    const body = JSON.parse(payload)
    if (body.type === 'workbench.ping') {
      if (body.sequence !== ++sequence) blocked = true
      data.pings.push(body.sequence)
    } else if (body.type === 'workbench.visibility') {
      if (typeof body.visible !== 'boolean') blocked = true
      if (body.visible) data.visible++
    } else if (body.type !== 'transcript.subscribe' || body.scope !== null) {
      blocked = true
    }
  })
  socket.on('framereceived', ({ payload }) => {
    const body = JSON.parse(payload)
    if (body.schemaVersion !== 2) blocked = true
    if (body.type === 'targets.changed') {
      if (Object.keys(body.targets).length) blocked = true
      data.maps++
    }
    if (body.type === 'service.updating') {
      if (Object.keys(body).sort().join(',') !== 'schemaVersion,type') blocked = true
      data.notices++
    }
    if (body.type === 'workbench.pong' && body.sequence !== data.pings[data.pongs++]) blocked = true
  })
}

async function read(trigger, expected = 200) {
  const [r] = await Promise.all([
    page.waitForResponse((r) => r.url() === updates && r.request().method() === 'GET'),
    trigger(),
  ])
  assert.equal(r.status(), expected)
  assert.ok(!('x-rc-stub' in r.headers()))
  const body = await r.json()
  await r.finished()
  await settle()
  if (expected === 200) {
    assert.ok(body.managed && body.configurable)
    for (const key of ['schedule', 'nextCheck', 'retryAt', 'admins', 'timerEnabled'])
      assert.ok(!(key in body))
    if (name === 'manual' && posts) assert.equal(body.period, 'off')
  }
  return body
}

async function login() {
  await context.routeWebSocket(
    (dest) => dest.href !== events,
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  await context.route('**/*', async (route) => {
    try {
      await routeRequests(route)
    } catch {
      blocked = true
      await route.abort().catch(() => {})
    }
  })
  page.on('pageerror', () => {
    blocked = true
  })
  page.on('request', (req) => {
    if (req.url().startsWith(url + '/api/v2/') && req.url() !== updates) background.add(req)
  })
  for (const event of ['requestfinished', 'requestfailed']) page.on(event, (req) => background.delete(req))
  page.on('websocket', observe)
  page.on('response', async (r) => {
    if (r.url() === identity && r.status() === 200) {
      const result = await r.json().catch(() => null)
      if (result) capabilities.push(result.authenticated ? result.manageUpdates === true : null)
    }
  })
  await page.clock.install()
  await page.clock.pauseAt(new Date(Date.now() + 60000))
  const response = await page.goto(url + '/login')
  assert.ok((await response.body()).equals(await readFile('frontend/dist/index.html')))
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const status = await read(() => page.locator('button[type=submit]').click())
  assert.equal(status.latest, stable)
  assert.equal(status.state, 'idle')
  await button(page, '系统设置').waitFor()
  await until(() => sockets[0]?.maps && capabilities.includes(true))
  assert.equal(reads.length, 1)
  await step('stream')
}

async function settings() {
  await button(page, '系统设置').click()
  await panel.getByRole('tab', { name: '更新', exact: true }).click()
  await panel.getByRole('group', { name: '项目与反馈' }).waitFor()
}

async function quiet(ms) {
  const count = reads.length
  await advance(ms)
  assert.equal(reads.length, count)
}

async function next(ms, expected = 200) {
  stage = 'GET after ' + ms + 'ms'
  const count = reads.length
  await quiet(ms - 1)
  const status = await read(() => advance(1), expected)
  assert.equal(reads.length, count + 1)
  periods.push(ms)
  return status
}

async function pending(ms) {
  stage = 'hold GET after ' + ms + 'ms'
  const barrier = { release: Promise.withResolvers() }
  hold = barrier
  const count = reads.length
  await quiet(ms - 1)
  await advance(1)
  await until(() => barrier.request)
  assert.equal(reads.length, count + 1)
  periods.push(ms)
  return { request: barrier.request, release: barrier.release.resolve }
}

async function submit() {
  const action = actions[posts]
  const title = { install: '开始更新', configure: '保存更新策略', check: '立即检查' }
  stage = 'submit ' + action
  permit = true
  const posted = page.waitForResponse((r) => r.url() === updates && r.request().method() === 'POST')
  const [reply] = await Promise.all([posted, button(panel, title[action]).click()])
  assert.equal(reply.status(), 202)
  assert.ok(!('x-rc-stub' in reply.headers()))
  const request = reply.request().postDataJSON()
  await exchange({ request, status: reply.status(), text: await reply.text() })
  return request.operationId
}

async function manual() {
  stage = 'automatic checks disabled'
  await settings()
  const period = panel.getByLabel('版本检测周期')
  assert.equal(await period.inputValue(), 'daily')
  await period.selectOption('off')
  const revision = await submit()
  await panel.getByText('更新策略已保存', { exact: true }).waitFor()
  assert.equal(await period.inputValue(), 'off')
  const idle = await next(300000)
  assert.equal(idle.state, 'idle')
  assert.equal(idle.revision, revision)
  await step('stream')
  const late = await pending(300000)
  const id = await submit()
  late.release()
  await until(() => late.request.failure())
  await panel.getByText(/正在检查更新/).waitFor()
  const check = button(panel, '立即检查')
  assert.ok(await check.isDisabled())
  await step('checking')
  for (const ms of [500, 500, 500, 3000]) {
    const result = await next(ms)
    assert.equal(result.operationId, id)
    assert.equal(result.state, 'checking')
    assert.equal(await floating.count(), 0)
  }
  await step('completed')
  const done = await next(3000)
  assert.equal(done.operationId, id)
  assert.equal(done.state, 'completed')
  assert.equal(done.latest, newer)
  await panel
    .getByRole('link')
    .filter({ hasText: 'v' + newer })
    .waitFor()
  assert.ok(await check.isEnabled())
  assert.equal((await next(300000)).operationId, id)
}

async function cadence() {
  stage = 'idle survives panel changes'
  await settings()
  await button(panel, '关闭设置').click()
  assert.equal((await next(300000)).state, 'idle')
  await step('stream')
  await settings()
  const id = await submit()
  await floating.getByText(/正在准备更新/).waitFor()
  const poll = async (ms, phase) => {
    const result = await next(ms)
    assert.equal(result.operationId, id)
    assert.equal(result.installPhase, phase)
  }
  await step('downloading')
  for (let i = 0; i < 3; i++) await poll(500, 'downloading')
  await floating.getByText(/25%/).waitFor()
  const slow = await pending(1200)
  // A stream outage does not own the install. Keep the progress window
  // visible, suppress the second notice and do not issue an extra read.
  stage = 'reconnect with progress open and H006 outstanding'
  const before = reads.length
  await interrupt()
  await quiet(700)
  assert.equal(await notice.count(), 0)
  await floating.getByText(/25%/).waitFor()
  await reconnect(() => advance(1300))
  await quiet(7000)
  assert.equal(reads.length, before)
  await step('stream')
  const held = await read(() => slow.release())
  assert.equal(held.operationId, id)
  await button(floating, '收起更新进度').click()
  await floating.waitFor({ state: 'hidden' })
  // A change in layout affects the next scheduling decision, not the existing deadline.
  await poll(1200, 'downloading')
  await button(panel, '关闭设置').click()
  await poll(3000, 'downloading')
  await settings()
  await button(panel, '更新中').click()
  await floating.waitFor()
  await poll(3000, 'downloading')
  for (const phase of ['verifying', 'installing', 'restarting']) {
    await step(phase)
    await poll(1200, phase)
  }
  await step('completed')
  await poll(1200, null)
  await floating.getByText('升级成功', { exact: true }).waitFor()
  assert.equal((await next(300000)).state, 'completed')
  assert.equal(posts, 1)
}

// Attach a passive close observer to the workbench's own authenticated socket.
// Only the network and policy cases close the client end. No synthetic frames.
async function watchClose(disconnect = false) {
  const session = await context.newCDPSession(page)
  const objectGroup = 'fixture'
  try {
    const { result } = await session.send('Runtime.evaluate', {
      expression: 'WebSocket.prototype',
      objectGroup,
    })
    const { objects } = await session.send('Runtime.queryObjects', {
      prototypeObjectId: result.objectId,
      objectGroup,
    })
    const armed = await session.send('Runtime.callFunctionOn', {
      objectId: objects.objectId,
      arguments: [{ value: events }, { value: disconnect }],
      functionDeclaration: function (url, close) {
        const matches = Array.from(this).filter(
          (ws) => ws.url === url && ws.readyState === 1 && ws.protocol === 'codex-rc-v2',
        )
        if (matches.length !== 1) return false
        const [ws] = matches
        window.fixtureClose = new Promise((resolve) => {
          ws.addEventListener('close', (event) => resolve(event.code), { once: true })
        })
        if (close) ws.close(4001)
        return true
      }.toString(),
    })
    assert.ok(armed.result.value)
  } finally {
    await session.send('Runtime.releaseObjectGroup', { objectGroup })
    await session.detach()
  }
}

async function interrupt() {
  const before = sockets.at(-1)
  await watchClose(true)
  await until(() => before.closed)
  before.code = await page.evaluate(() => window.fixtureClose)
  assert.equal(before.code, 4001)
  await settle()
}

const online = () => page.evaluate(() => window.dispatchEvent(new Event('online')))
async function reconnect(trigger) {
  const count = sockets.length
  await trigger()
  await until(() => sockets[count]?.maps)
  await settle()
  assert.equal(sockets.length, count + 1)
}

async function show(state) {
  const text = {
    network: '正在恢复连接…',
    restart: '服务重启中，正在自动重连…',
    update: '服务更新中，正在自动重连…',
    restored: '服务已恢复，已自动重连',
  }
  await page.locator('.service-notice[data-state="' + state + '"]').waitFor()
  assert.equal(await notice.count(), 1)
  assert.equal(await notice.textContent(), text[state])
  assert.equal(await notice.getAttribute('role'), 'status')
  assert.equal(await notice.getAttribute('aria-live'), 'polite')
}

async function traceNotices() {
  // The HTTP identity read and the authenticated WSS map can recover in either
  // order. Record when the component actually changes state in renderer time.
  await page.evaluate(() => {
    const log = (window.fixtureNotices = [])
    const watch = new MutationObserver(() => {
      const state = document.querySelector('.service-notice')?.dataset.state ?? null
      if (state !== (log.at(-1)?.state ?? null)) log.push({ state, at: Date.now() })
    })
    watch.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['data-state'],
    })
  })
}

const transitions = () => page.evaluate(() => window.fixtureNotices.map((item) => item.state))

async function network() {
  await traceNotices()
  stage = 'visible lease renewal'
  assert.equal(sockets[0].visible, 1)
  await advance(19999)
  assert.equal(sockets[0].visible, 1)
  await advance(1)
  await until(() => sockets[0].visible === 2)
  stage = 'foreground ping and authenticated pong'
  await online()
  await until(() => sockets[0].pongs === 1)
  await advance(2000)
  assert.equal(sockets.length, 1)
  stage = 'brief outage'
  await interrupt()
  await step('detached')
  await advance(699)
  assert.equal(await notice.count(), 0)
  await reconnect(online)
  await step('stream')
  await advance(701)
  assert.equal(await notice.count(), 0)
  stage = 'normal outage and automatic retry'
  await interrupt()
  await step('detached')
  await advance(699)
  assert.equal(await notice.count(), 0)
  await advance(1)
  await show('network')
  await advance(1299)
  assert.equal(sockets.length, 2)
  await reconnect(() => advance(1))
  await notice.waitFor({ state: 'detached' })
  await online()
  await until(() => sockets[2].pongs === 1)
  await advance(2000)
  assert.equal(sockets.length, 3)
  assert.deepEqual(
    sockets.flatMap((s) => s.pings),
    [1, 2],
  )
  assert.ok(sockets.every((s) => s.visible && !s.notices))
  assert.deepEqual(await transitions(), ['network', null])
  assert.equal(reads.length, 1)
}

async function access() {
  stage = 'read permission withdrawn'
  await settings()
  const check = button(panel, '立即检查')
  const error = panel.locator('.policy [role=alert]')
  await check.waitFor()
  await step('withdraw')
  await next(300000, 403)
  await error.waitFor()
  await step('grant')
  assert.equal((await next(30000)).latest, stable)
  await error.waitFor({ state: 'detached' })

  // Hold a real successful read across a policy change. An old response must
  // never bring the controls back after H027 withdraws manageUpdates.
  const late = await pending(300000)
  stage = 'capability refresh on reconnect'
  await step('withdraw')
  await interrupt()
  await reconnect(() => advance(2000))
  await advance(10000)
  await until(() => capabilities.at(-1) === false)
  await check.waitFor({ state: 'detached' })
  await step('stream')
  stage = 'abort stale read'
  late.release()
  await until(() => late.request.failure())
  await quiet(310000)
  assert.equal(await check.count(), 0)
  stage = 'restore capability'
  await step('grant')
  assert.equal((await read(() => page.reload())).latest, stable)
  await settings()
  await check.waitFor()
  stage = 'workspace disposal'
  await button(panel, '关闭设置').click()
  await page.getByRole('button', { name: /用户账户菜单$/ }).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await page.getByRole('heading', { name: '登录工作台' }).waitFor()
  await quiet(310000)
}

async function relocate() {
  const original = await notice.elementHandle()
  for (const [width, height, selector] of [
    [375, 812, '.list-header .service-notice'],
    [1360, 850, '.workspace > .service-notice'],
  ]) {
    await page.setViewportSize({ width, height })
    await page.clock.runFor(40)
    await page.locator(selector).waitFor()
    assert.ok(await original.evaluate((el) => el === document.querySelector('.service-notice')))
    await show('update')
  }
  await original.dispose()
}

// Separate from the automatic recovery checks. Force a real identity read
// while offline, then use the visible login overlay after service startup.
const offlineShell = page.locator('body > .login-shell')
async function loseIdentityRead() {
  stage = 'offline H027 on foreground check'
  const failed = page.waitForEvent('requestfailed', (req) => req.url() === identity)
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  assert.equal((await failed).failure().errorText, 'net::ERR_CONNECTION_REFUSED')
  await offlineShell.getByRole('heading', { name: '暂时无法核验登录' }).waitFor()
}

async function coveredNotice(state) {
  await button(offlineShell, '重新连接').waitFor()
  assert.ok(await page.locator('#app').evaluate((el) => el.inert))
  assert.equal(await notice.count(), 1)
  assert.equal(await notice.getAttribute('data-state'), state)
  assert.equal(await notice.isVisible(), false)
}

async function recheckLogin() {
  stage = 'explicit H027 after private restart'
  const [reply] = await Promise.all([
    page.waitForResponse(identity),
    button(offlineShell, '重新连接').click(),
  ])
  assert.equal(reply.status(), 200)
  assert.equal((await reply.json()).authenticated, name !== 'revoked')
  await offlineShell.waitFor({ state: 'detached' })
  assert.equal(await page.locator('#app').evaluate((el) => el.inert), false)
}

async function serviceSwitch() {
  const duringOutage = offlineRecheck ? coveredNotice : show
  const old = sockets.at(-1)
  await traceNotices()
  stage = 'stop private service'
  await watchClose()
  await step('stop')
  await until(() => old.closed)
  old.code = await page.evaluate(() => window.fixtureClose)
  await settle()
  stage = 'wire announcement and close'
  assert.equal(old.notices, Number(name !== 'restart' && name !== 'revoked'))
  assert.equal(old.code, name === 'revoked' ? 1008 : 1012)
  if (name === 'revoked') {
    stage = 'revoked device stays signed out'
    assert.equal(await notice.count(), 0)
    if (offlineRecheck) await loseIdentityRead()
    await advance(700)
    await duringOutage('network')
    await step('start')
    if (offlineRecheck) await recheckLogin()
    await advance(1300)
    await advance(10000)
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    await quiet(310000)
    assert.ok(!sockets.slice(1).some((s) => s.maps || s.notices))
    assert.equal(reads.length, 1)
    return
  }
  stage = 'immediate planned notice'
  const expected = name === 'restart' ? 'restart' : 'update'
  await show(expected)
  if (name === 'planned') await relocate()
  if (offlineRecheck) await loseIdentityRead()
  stage = 'failed retry preserves planned notice'
  await advance(2000)
  await until(() => sockets[1]?.closed)
  await settle()
  assert.equal(sockets[1].maps, 0)
  await duringOutage(expected)
  if (name === 'expired') {
    stage = 'planned window expires'
    await advance(42999)
    await until(() => sockets[2]?.closed)
    await duringOutage('update')
    await advance(1)
    await duringOutage('network')
  }
  stage = 'same origin and database restart'
  await step('start')
  if (offlineRecheck) {
    await recheckLogin()
    await show(name === 'expired' ? 'network' : expected)
  }
  await reconnect(() => advance(2000))
  await advance(250)
  if (name !== 'expired') {
    stage = 'recovery acknowledgment'
    await show('restored')
    const elapsed = await page.evaluate(() => Date.now() - window.fixtureNotices.at(-1).at)
    assert.ok(elapsed >= 0 && elapsed <= 250)
    stage = 'recovery duration'
    await advance(2399 - elapsed)
    await show('restored')
    await advance(1)
  }
  await notice.waitFor({ state: 'detached' })
  assert.deepEqual(await transitions(), [expected, name === 'expired' ? 'network' : 'restored', null])
  assert.equal(reads.length, 1)
  assert.equal(sockets.filter((s) => s.maps).length, 2)
}

async function exercise() {
  await login()
  const cases = {
    cadence,
    manual,
    access,
    network,
    restart: serviceSwitch,
    planned: serviceSwitch,
    expired: serviceSwitch,
    revoked: serviceSwitch,
  }
  await cases[name]()
  stage = 'authenticated stream count'
  await step(name === 'access' || name === 'revoked' ? 'detached' : 'stream')
  stage = 'origin, assets and method audit'
  assert.ok(!blocked && !permit && !hold && assets.length && assets.every(Boolean))
  assert.equal(posts, actions.length)
  const summary = {
    gets: reads.length,
    posts,
    periods,
    maps: sockets.filter((s) => s.maps).length,
    notices: sockets.reduce((n, s) => n + s.notices, 0),
    pongs: sockets.reduce((n, s) => n + s.pongs, 0),
    closes: sockets.flatMap((s) => (s.code ? [s.code] : [])),
  }
  if (['network', 'restart', 'planned', 'expired'].includes(name)) summary.states = await transitions()
  if (offlineRecheck) summary.identity = [...identityReads.values()]
  process.stdout.write(JSON.stringify({ summary }) + '\n')
}

try {
  await exercise()
} catch (error) {
  const line = error.stack?.match(/rust_update_polling\.mjs:(\d+)/)?.[1]
  const states = await transitions().catch(() => [])
  const display = await page
    .evaluate(() => ({
      covered: document.getElementById('app')?.inert,
      notice: document.querySelector('.service-notice')?.dataset.state,
      visibility: document.querySelector('.service-notice')
        ? getComputedStyle(document.querySelector('.service-notice')).visibility
        : null,
      offline: !!document.querySelector('body > .login-shell button'),
    }))
    .catch(() => null)
  console.error(
    'Recovery state',
    label,
    name,
    JSON.stringify([...identityReads.values()]),
    JSON.stringify(display),
  )
  const blockedWrite = await page
    .getByText(/连接状态待核对/)
    .count()
    .catch(() => 0)
  if (blockedWrite) console.error('Workspace read recovery prevented dispatch')
  console.error(
    'FAIL',
    label,
    name,
    stage,
    error.name,
    line,
    'GETs',
    reads.length,
    'POSTs',
    posts,
    'states',
    JSON.stringify(states),
    'streams',
    JSON.stringify(sockets),
  )
  process.exitCode = 1
} finally {
  lines.close()
  await browser.close()
}
