// Complement browser-receipts/order-sync with Chromium touch input and observed peer reads.
import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
import { engine, launchFixtureBrowser } from '../frontend/tests/fixture-browser.mjs'

const input = createInterface({ input: process.stdin })
const lines = input[Symbol.asyncIterator]()
const { origin, password, views, baseline, thread } = JSON.parse((await lines.next()).value)
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const { host, port } = new URL(origin)
assert.ok(Number(port) > 1023 && !['7002', '8001'].includes(port))
assert.equal(engine, 'chromium')
const order = origin + '/api/v2/session-order'
const events = 'wss://' + host + '/api/v2/events'
const preferences = (view) => origin + '/api/v2/targets/' + view.targetId + '/preferences'
const rows = (page) => page.locator('.thread-list .thread-row.row-reorderable')
const blocked = []
const writes = []

async function visible(page, names, mode = 'manual') {
  await page.waitForFunction(
    ([names, mode]) => {
      const titles = document.querySelectorAll('.thread-list .thread-entry .session-title-text')
      return (
        document.querySelector('select[aria-label="会话排序"]')?.value === mode &&
        titles.length === names.length &&
        names.every((name, i) => titles[i].textContent.trim() === name)
      )
    },
    [names, mode],
  )
}

async function open(browser, mobile) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: mobile,
    viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 860 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const device = { page, reads: new WeakMap(), sockets: [], observing: false }
  await context.route('**/*', (route) => {
    const request = route.request()
    const url = request.url()
    const method = request.method()
    if (new URL(url).origin === origin) {
      if (method === 'GET') {
        if (device.observing && request.isNavigationRequest()) blocked.push('early reload')
        if (url.endsWith('/preferences')) device.reads.set(request, device.versions)
        return route.continue()
      }
      if (method === 'POST' && url === origin + '/api/v2/auth/login') return route.continue()
      if (method === 'PATCH' && url === order) {
        writes.push(mobile)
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
  page.on('pageerror', () => blocked.push('page error'))
  page.on('websocket', (socket) => {
    device.sockets.push(socket)
    socket.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'targets.changed') device.versions = frame.targets
    })
  })
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill('fixture-one')
  await page.getByLabel('密码', { exact: true }).fill(password)
  const [initial] = await Promise.all([
    page.waitForResponse(preferences(views[0])),
    page.waitForEvent('websocket'),
    page.getByRole('button', { name: '登录', exact: true }).click(),
  ])
  device.id = initial.request().headers()['x-rc-device']
  assert.ok(device.id)
  await rows(page).nth(1).waitFor()
  await visible(page, ['alpha', 'beta'], 'recent')
  device.observing = true
  return device
}

async function drag(page) {
  const source = await rows(page).first().locator('.thread-text').boundingBox()
  const dest = await rows(page).nth(1).boundingBox()
  const cdp = await page.context().newCDPSession(page)
  const touch = (type, y) =>
    cdp.send('Input.dispatchTouchEvent', { type, touchPoints: y ? [{ x: source.x + 15, y }] : [] })
  try {
    await touch('touchStart', source.y + 10)
    await page.locator('.session-dragging').waitFor()
    await touch('touchMove', dest.y + dest.height / 2)
    await page.waitForFunction(
      (y) => document.querySelector('[data-drag-slot]')?.getBoundingClientRect().y >= y,
      dest.y - 1,
    )
    await touch('touchEnd')
  } finally {
    await cdp.detach()
  }
}

async function snapshot(response, device) {
  assert.equal(response.status(), 200)
  assert.notEqual(response.headers()['x-rc-stub'], 'true')
  assert.equal(response.request().headers()['x-rc-device'], device.id)
  return response.json()
}

async function move(writer, peer, revision, action) {
  const ordered = revision === 1 ? [...views].reverse() : views
  const targets = ordered.map(({ targetId, epoch, scope }, rank) => ({
    targetId,
    connectionEpoch: epoch,
    scope,
    revision: revision - 1,
    positions: { [thread]: rank },
  }))
  // A pending GET from startup or a previous move cannot stand in for the peer's reread.
  const reread = (view) =>
    peer.page.waitForResponse((response) => {
      if (response.url() !== preferences(view)) return false
      const notice = peer.reads.get(response.request())?.[view.targetId]
      return (
        notice?.epoch === view.epoch &&
        notice.preferencesRevision === baseline[views.indexOf(view)] + revision
      )
    })
  const [patch, reads] = await Promise.all([
    writer.page.waitForResponse(order),
    Promise.all(ordered.map(reread)),
    action(),
  ])
  assert.equal(patch.request().method(), 'PATCH')
  assert.deepEqual(patch.request().postDataJSON(), { pinned: false, targets })
  const saved = await snapshot(patch, writer)
  assert.deepEqual(saved, await Promise.all(reads.map((response) => snapshot(response, peer))))
  assert.deepEqual(
    saved,
    ordered.map((view, rank) => ({
      ...view,
      revision,
      manualRanks: { [thread]: rank },
      data: { ...view.data, manualOrder: [thread] },
    })),
  )
  assert.equal(peer.sockets.length, 1)
  assert.equal(peer.sockets[0].isClosed(), false)
  assert.deepEqual(blocked, [])
  return saved
}

const browser = await launchFixtureBrowser()
try {
  const [desktop, phone] = await Promise.all([open(browser, false), open(browser, true)])
  assert.notEqual(desktop.id, phone.id)
  console.log('order-ready')
  assert.equal((await lines.next()).value, 'order-start')
  const first = await move(phone, desktop, 1, () => drag(phone.page))
  await visible(phone.page, ['beta', 'alpha'])
  // The desktop has already read both new ranks but retains its local display mode.
  await visible(desktop.page, ['alpha', 'beta'], 'recent')
  await desktop.page.getByLabel('会话排序', { exact: true }).selectOption('manual')
  await visible(desktop.page, ['beta', 'alpha'])
  const second = await move(desktop, phone, 2, () => rows(desktop.page).first().press('ArrowDown'))
  const devices = [desktop, phone]
  const aligned = () => Promise.all(devices.map(({ page }) => visible(page, ['alpha', 'beta'])))
  await aligned()
  for (const device of devices) device.observing = false
  await Promise.all(devices.map(({ page }) => page.reload()))
  await aligned()
  assert.deepEqual(writes, [true, false])
  assert.deepEqual(blocked, [])
  console.log(JSON.stringify([first, second]))
} finally {
  input.close()
  await browser.close()
}
