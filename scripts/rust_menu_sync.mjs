// P5-09. Observe the stock workbenches without substituting HTTP replies or WSS frames.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'
import {
  assertMobileMenuPosition,
  commonSessionActions,
  openSessionMenu,
  sessionActionList,
} from '../frontend/tests/session-inspection.mjs'

const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
const { url, scope, password, digest, order } = JSON.parse((await lines.next()).value)
const { origin, host, port } = new URL(url)
assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
assert.ok(url === origin && Number(port) > 1023 && !['7002', '8001'].includes(port))
const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
const appearance = origin + '/api/v2/appearance'
const events = 'wss://' + host + '/api/v2/events'
const base = '/api/v2/targets/' + scope.target
const thread = base + '/threads/' + scope.threadId
const button = (root, name) => root.getByRole('button', { name, exact: true })
const defaults = ['plan', 'goal', 'children', 'copyResume']
const favorites = ['goal', 'children', 'copyResume', 'search']
const reordered = ['rename', 'pin', 'mute', 'search', 'copyId', ...order.slice(5)]
const blocked = []
let stage = 'launch'
let current = { revision: 0, settings: null }

async function snapshot(response) {
  assert.equal(response.status(), 200)
  assert.notEqual(response.headers()['x-rc-stub'], 'true')
  return response.json()
}

function observe(device, socket) {
  if (device.socket || socket.url() !== events) blocked.push('unexpected socket')
  device.socket = socket
  socket.on('framesent', ({ payload }) => {
    const frame = JSON.parse(payload)
    if (frame.type === 'transcript.subscribe') device.subscriptions.push(frame)
    else if (!['workbench.visibility', 'workbench.ping'].includes(frame.type))
      blocked.push('unexpected frame')
  })
  socket.on('framereceived', ({ payload }) => {
    const frame = JSON.parse(payload)
    if (frame.type === 'mutes.changed') device.notices.push(frame)
    if (frame.type !== 'transcript.live') return
    if (
      frame.targetId !== scope.target ||
      frame.epoch !== scope.epoch ||
      frame.threadId !== scope.threadId ||
      frame.subscription !== device.subscriptions[0]?.subscription
    )
      blocked.push('wrong transcript')
    if (frame.reset) device.resets++
  })
}

async function open(browser, mobile) {
  stage = mobile ? 'phone login' : 'desktop login'
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: mobile,
    viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 860 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  const device = { page, mobile, subscriptions: [], notices: [], resets: 0, writes: 0, reads: new WeakMap() }
  await context.route('**/*', (route) => {
    const request = route.request()
    const target = new URL(request.url())
    const method = request.method()
    if (target.origin === origin) {
      if (method === 'GET') {
        if (device.id && request.isNavigationRequest()) blocked.push('document reload')
        if (target.href === appearance) device.reads.set(request, device.notices.at(-1)?.revision)
        return route.continue()
      }
      if (method === 'POST' && target.pathname === '/api/v2/auth/login' && !device.id) return route.continue()
      if (method === 'PATCH' && target.pathname === thread + '/reading') return route.continue()
      if (method === 'PATCH' && target.pathname === base + '/preferences') {
        const { connectionEpoch, data } = request.postDataJSON()
        if (
          connectionEpoch === scope.epoch &&
          !data.pins.length &&
          !data.manualOrder.length &&
          Object.keys(data.seen).every((id) => id === scope.threadId)
        )
          return route.continue()
      }
      if (method === 'PUT' && target.href === appearance) {
        device.writes++
        return route.continue()
      }
    }
    blocked.push(method)
    return route.abort()
  })
  await context.routeWebSocket(
    (dest) => dest.href !== events,
    (socket) => {
      blocked.push('foreign socket')
      return socket.close()
    },
  )
  page.on('websocket', (socket) => observe(device, socket))
  page.on('pageerror', () => blocked.push('page error'))
  const landing = await page.goto(url + '/login')
  const homepage = await landing.body()
  assert.equal(createHash('sha256').update(homepage).digest('hex'), digest)
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const [initial, socket, session] = await Promise.all([
    page.waitForResponse(appearance),
    page.waitForEvent('websocket'),
    page.waitForResponse(origin + '/api/v2/auth/session'),
    page.locator('button[type=submit]').click(),
  ])
  assert.deepEqual(await snapshot(initial), current)
  const identity = await snapshot(session)
  assert.ok(identity.authenticated && identity.deviceId)
  device.id = identity.deviceId
  device.principal = [identity.user.id, identity.workspace.id]
  assert.equal(initial.request().headers()['x-rc-device'], device.id)
  stage = 'subscribe to attached thread'
  await Promise.all([
    socket.waitForEvent('framereceived', ({ payload }) => JSON.parse(payload).type === 'transcript.live'),
    page.locator('.thread-row').filter({ hasText: 'Plan fixture 0' }).click(),
  ])
  await page.getByLabel('会话消息输入', { exact: true }).waitFor()
  assert.deepEqual(device.subscriptions[0].scope, scope)
  device.menu = await openSessionMenu(page)
  device.original = await device.menu.elementHandle()
  return device
}

async function unchanged(device, dialog) {
  assert.ok(await dialog.evaluate((node, original) => node === original, device.original))
  assert.ok(await dialog.isVisible())
  assert.equal(device.socket.isClosed(), false)
  assert.equal(device.subscriptions.length, 1)
  assert.equal(device.resets, 1)
  assert.deepEqual(blocked, [])
}

async function menus(devices, actions, shortcuts) {
  // The attached, non-archived fixture exposes every action except unarchive.
  const all = actions.filter((id) => id !== 'unarchive')
  const ids = (section) =>
    section.locator('button[data-action]').evaluateAll((rows) => rows.map((row) => row.dataset.action))
  for (const device of devices) {
    const { menu, mobile } = device
    await menu.getByRole('heading', { name: 'Plan fixture 0', exact: true }).waitFor()
    const list = sessionActionList(menu)
    const common = commonSessionActions(menu)
    await list.locator('[data-action="' + all[0] + '"]:first-child').waitFor()
    await common.locator('[data-action="' + shortcuts.at(-1) + '"]:last-child').waitFor()
    if (mobile) await assertMobileMenuPosition(menu)
    else await button(list, '展开全部操作').waitFor()
    assert.deepEqual(await ids(list), mobile ? all : all.slice(0, 4))
    assert.deepEqual(await ids(common), shortcuts)
    await unchanged(device, menu)
  }
}

async function openPlan(device) {
  const { page, menu } = device
  await button(menu, '关闭会话管理').click()
  await button(page.locator('.chat-header'), '工作计划').click()
  device.plan = page.getByRole('dialog', { name: '工作计划', exact: true })
  device.sort = device.plan.getByLabel('计划阶段顺序')
  await device.sort.waitFor()
  device.original = await device.plan.elementHandle()
  await device.plan.locator('summary').filter({ hasText: '上次阶段' }).click()
}

async function plans(devices, value, active, prior) {
  for (const device of devices) {
    const { plan, sort } = device
    for (const [name, expected] of [
      ['本轮阶段', active],
      ['上次阶段', prior],
    ]) {
      const list = plan.getByRole('list', { name, exact: true })
      await list.locator('li[value="' + expected[0] + '"]:first-child').waitFor()
      assert.deepEqual(await list.locator('li').evaluateAll((rows) => rows.map((row) => row.value)), expected)
    }
    assert.equal(await sort.inputValue(), value)
    await plan.getByText('已完成 1 / 3', { exact: true }).waitFor()
    await plan.locator('li[aria-current="step"][value="2"]').waitFor()
    await unchanged(device, plan)
  }
}

async function liveDelta(device, revision) {
  await device.socket.waitForEvent('framereceived', ({ payload }) => {
    const frame = JSON.parse(payload)
    if (frame.type !== 'transcript.live' || frame.reset) return false
    const active = frame.turns.find((turn) => turn.id === 'active')
    return active?.items.some((item) => item.id === 'witness' && item.delta === ' revision-' + revision)
  })
  const text = revision === 2 ? 'Live marker revision-2' : 'Live marker revision-2 revision-5'
  await device.page
    .locator('.chat .transcript')
    .getByText(text, { exact: true })
    .waitFor({ state: 'attached' })
  await unchanged(device, revision === 2 ? device.menu : device.plan)
}

async function sync(writer, peer, patch, action, verify) {
  const revision = current.revision + 1
  // Only a GET initiated after the new WSS notice can satisfy the peer check.
  const [put, get] = await Promise.all([
    writer.page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
    peer.page.waitForResponse((r) => r.url() === appearance && peer.reads.get(r.request()) === revision),
    action(),
  ])
  assert.equal(put.request().headers()['x-rc-device'], writer.id)
  assert.equal(get.request().headers()['x-rc-device'], peer.id)
  const body = put.request().postDataJSON()
  assert.equal(body.revision, current.revision)
  // The workbench omits the legacy popupExceptions field returned by H015 and H016.
  const settings = { ...body.settings, popupExceptions: [] }
  if (current.settings) assert.deepEqual(settings, { ...current.settings, ...patch })
  else {
    assert.deepEqual(body.settings.sessionMenuActions, favorites)
    assert.deepEqual(body.settings.sessionMenuOrder, order)
    assert.equal(body.settings.planStageOrder, 'reverse')
    assert.deepEqual(body.settings.mutedSessions, [])
  }
  const saved = await snapshot(put)
  const reread = await snapshot(get)
  assert.deepEqual(saved, { revision, settings })
  assert.deepEqual(reread, saved)
  assert.deepEqual(peer.notices.at(-1), { type: 'mutes.changed', schemaVersion: 2, revision })
  assert.equal(writer.writes + peer.writes, revision)
  await verify()
  current = saved
  // Arm both listeners before asking the fixture to append a real native delta.
  const deltas =
    revision === 2 || revision === 5 ? [liveDelta(writer, revision), liveDelta(peer, revision)] : []
  console.log(JSON.stringify([saved, reread]))
  const [ack] = await Promise.all([lines.next(), ...deltas])
  assert.equal(ack.value, 'ok')
  assert.deepEqual(blocked, [])
}

async function exercise(desktop, phone) {
  assert.notEqual(desktop.id, phone.id)
  assert.deepEqual(desktop.principal, phone.principal)
  const devices = [desktop, phone]
  stage = 'initial menus'
  await menus(devices, order, defaults)
  stage = 'phone favorites'
  await button(phone.menu, '编辑常用操作').tap()
  await button(phone.menu, '添加查找消息').tap()
  await button(phone.menu, '移除工作计划').tap()
  await sync(
    phone,
    desktop,
    { sessionMenuActions: favorites },
    () => button(phone.menu, '保存').tap(),
    () => menus(devices, order, favorites),
  )
  stage = 'desktop reorders across preview boundary'
  await button(desktop.menu, '排序全部操作').click()
  await button(desktop.menu, '下移置顶会话').click()
  await button(desktop.menu, '下移复制会话 ID').click()
  await sync(
    desktop,
    phone,
    { sessionMenuOrder: reordered },
    () => button(desktop.menu, '保存').click(),
    () => menus(devices, reordered, favorites),
  )
  stage = 'both plan windows'
  await Promise.all(devices.map(openPlan))
  await plans(devices, 'reverse', [3, 2, 1], [4, 3, 2, 1])
  for (const [writer, peer, value, active, prior] of [
    [phone, desktop, 'forward', [1, 2, 3], [1, 2, 3, 4]],
    [desktop, phone, 'unfinished', [2, 3, 1], [2, 3, 1, 4]],
    [phone, desktop, 'reverse', [3, 2, 1], [4, 3, 2, 1]],
  ]) {
    stage = 'plan ' + value
    await sync(
      writer,
      peer,
      { planStageOrder: value },
      () => writer.sort.selectOption(value),
      () => plans(devices, value, active, prior),
    )
  }
  assert.deepEqual([desktop.writes, phone.writes], [2, 3])
  for (const device of devices) {
    await unchanged(device, device.plan)
    assert.deepEqual(
      device.notices,
      [1, 2, 3, 4, 5].map((revision) => ({ type: 'mutes.changed', schemaVersion: 2, revision })),
    )
  }
}

const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
try {
  const desktop = await open(browser, false)
  const phone = await open(browser, true)
  await exercise(desktop, phone)
} catch (error) {
  const line = error.stack?.match(/rust_menu_sync\.mjs:(\d+)/)?.[1]
  console.error('Menu sync failed at', stage, error.name, 'line', line, 'blocked', blocked)
  process.exitCode = 1
} finally {
  await browser.close()
  await lines.return()
  process.stdin.unref()
}
