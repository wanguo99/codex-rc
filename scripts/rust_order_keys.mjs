// Exercise the stock row key handlers against a disposable HTTPS service.
import assert from 'node:assert/strict'
import { json } from 'node:stream/consumers'
import { engine, launchFixtureBrowser } from '../frontend/tests/fixture-browser.mjs'

const { origin, username, password, views, threads, title } = await json(process.stdin)
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const { host, port } = new URL(origin)
assert.ok(Number(port) > 1023 && !['7002', '8001'].includes(port))
assert.equal(engine, 'chromium')
const order = origin + '/api/v2/session-order'
const events = 'wss://' + host + '/api/v2/events'
const preferences = (view) => origin + '/api/v2/targets/' + view.targetId + '/preferences'
const single = views.length === 1
assert.equal(threads[0] === threads[1], !single)
const recent = [
  [views[0], threads[0]],
  [views.at(-1), threads[1]],
]
const oldest = [...recent].reverse()
const blocked = []
const receipts = []
let device
let writes = 0
let orderGate

async function snapshot(response) {
  assert.equal(response.status(), 200)
  assert.notEqual(response.headers()['x-rc-stub'], 'true')
  const id = response.request().headers()['x-rc-device']
  assert.ok(id)
  device ??= id
  assert.equal(id, device)
  return response.json()
}

async function load(page, expected, action) {
  const [reads] = await Promise.all([
    Promise.all(expected.map((view) => page.waitForResponse(preferences(view)))),
    page.waitForEvent('websocket'),
    action(),
  ])
  assert.deepEqual(await Promise.all(reads.map(snapshot)), expected)
}

const rows = (page) => page.locator('.thread-list .thread-row.row-reorderable')
const sort = (page) => page.getByLabel('会话排序', { exact: true })

async function visible(page, expected, mode = 'manual') {
  // Saving removes row-reorderable. Wait for both rows to be usable again.
  await rows(page).nth(1).waitFor()
  assert.equal(await sort(page).inputValue(), mode)
  const entries = await page.locator('.thread-list .thread-entry').evaluateAll((items) =>
    items.map((item) => ({
      title: item.querySelector('.session-title-text').textContent.trim(),
      thread: item.dataset.threadId,
      key: JSON.parse(item.dataset.sessionKey),
    })),
  )
  assert.deepEqual(
    entries,
    expected.map(([view, thread]) => ({ title, thread, key: [view.targetId, view.epoch, thread] })),
  )
  assert.deepEqual(blocked, [])
  assert.equal(writes, receipts.length)
}

async function boundaries(page, expected, mode) {
  // A fresh WSS snapshot can cause a second catalog and preference read after reload.
  await page.waitForLoadState('networkidle')
  const requests = []
  const observe = (request) => requests.push(request.method())
  page.on('request', observe)
  try {
    for (const [index, key] of ['ArrowUp', 'ArrowDown'].entries()) {
      await rows(page).nth(index).press(key)
      await visible(page, expected, mode)
      assert.deepEqual(requests, [], key + ' past the edge must not issue a request')
    }
  } finally {
    page.off('request', observe)
  }
}

async function press(page, key) {
  if (key === 'ArrowDown') return rows(page).first().press(key)

  // Hold the first cross-account request until a reverse key has been pressed
  // on the preview. It must not queue a second save. Forward the original unchanged.
  let release
  orderGate = new Promise((resolve) => {
    release = resolve
  })
  try {
    await Promise.all([page.waitForRequest(order), rows(page).last().press(key)])
    await rows(page).first().waitFor({ state: 'detached' })
    await page.locator('.thread-list .thread-row').first().press('ArrowDown')
  } finally {
    release()
    orderGate = undefined
  }
}

async function move(page, key, after, alternate) {
  const revision = receipts.length
  const groups = single
    ? [[views[0], { [threads[1]]: 0, [threads[0]]: 1 }]]
    : after.map(([view, thread], rank) => [view, { [thread]: rank }])
  const targets = groups.map(([{ targetId, epoch, scope }, positions]) => ({
    targetId,
    connectionEpoch: epoch,
    scope,
    revision,
    positions,
  }))
  const [patch] = await Promise.all([page.waitForResponse(order), press(page, key)])
  assert.equal(patch.request().method(), 'PATCH')
  assert.equal(writes, revision + 1)
  assert.deepEqual(patch.request().postDataJSON(), { pinned: false, targets })
  const saved = await snapshot(patch)
  assert.deepEqual(
    saved,
    groups.map(([view, manualRanks]) => ({
      ...view,
      revision: revision + 1,
      manualRanks,
      data: { ...view.data, manualOrder: Object.keys(manualRanks) },
    })),
  )
  receipts.push(saved)
  await visible(page, after)
  // The alternative mode must actually reverse the displayed order.
  await sort(page).selectOption(alternate)
  await visible(page, [...after].reverse(), alternate)
  await sort(page).selectOption('manual')
  await visible(page, after)
  await load(page, saved, () => page.reload())
  await visible(page, after)
}

const browser = await launchFixtureBrowser()
try {
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  await context.route('**/*', async (route) => {
    const request = route.request()
    const url = request.url()
    const method = request.method()
    if (new URL(url).origin === origin) {
      if (method === 'GET' && url !== order) return route.continue()
      if (!device && method === 'POST' && url === origin + '/api/v2/auth/login') return route.continue()
      if (method === 'PATCH' && url === order) {
        writes++
        if (orderGate) await orderGate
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
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  page.on('pageerror', () => blocked.push('page error'))
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await load(page, views, () => page.getByRole('button', { name: '登录', exact: true }).click())
  await visible(page, recent, 'recent')
  await boundaries(page, recent, 'recent')
  await move(page, single ? 'ArrowDown' : 'ArrowUp', oldest, 'recent')
  await boundaries(page, oldest, 'manual')
  if (!single) await move(page, 'ArrowDown', recent, 'oldest')
  await context.close()
  assert.deepEqual(blocked, [])
  assert.equal(writes, single ? 1 : 2)
  console.log(JSON.stringify(receipts))
} finally {
  await browser.close()
}
