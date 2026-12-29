// Exercise the stock Chromium UI against the synthetic two-account service.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { engine, launchFixtureBrowser } from '../frontend/tests/fixture-browser.mjs'

const { origin, user, password, views, threads, titles, touch } = JSON.parse(readFileSync(0, 'utf8'))
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const { host, port } = new URL(origin)
assert.ok(Number(port) > 1023 && !['7002', '8001'].includes(port))
assert.equal(engine, 'chromium')
const order = origin + '/api/v2/session-order'
const events = 'wss://' + host + '/api/v2/events'
const preferences = (view) => origin + '/api/v2/targets/' + view.targetId + '/preferences'
const selected = views[touch ? 1 : 0]
const { targetId, epoch, scope, revision } = selected
const [first, hidden, second, third, other, last] = threads
const pinned = selected.data.pins.includes(first)
assert.equal(pinned, touch)
const blocked = []
const writes = []
let acceptingDrop = false

async function visible(page, { single = false, search = false, moved = false, mode = 'manual' } = {}) {
  // Interleave the two accounts even where their thread IDs coincide. Only
  // the selected account exchanges its first and second matching slots.
  const slots = pinned ? threads : [other, last, first, hidden, second, third]
  const expected = slots.flatMap((slot) => {
    if (search && slot === hidden) return []
    return (single ? [selected] : views).map((view) => {
      let id = slot
      if (moved && view === selected) {
        if (slot === first) id = second
        if (slot === second) id = first
      }
      const key = JSON.stringify([view.targetId, view.epoch, id])
      return [key, id, view.data.pins.includes(id), titles[view.targetId][id]]
    })
  })
  await page.waitForFunction(
    ([expected, mode]) => {
      const rows = document.querySelectorAll('.thread-list .thread-entry')
      return (
        document.querySelector('select[aria-label="会话排序"]')?.value === mode &&
        rows.length === expected.length &&
        expected.every(([key, id, pin, title], i) => {
          const row = rows[i]
          return (
            row.dataset.sessionKey === key &&
            row.dataset.threadId === id &&
            row.classList.contains('pinned') === pin &&
            row.querySelector('.session-title-text')?.textContent.trim() === title &&
            row.querySelector('.thread-row.row-reorderable')
          )
        })
      )
    },
    [expected, mode],
  )
}

async function drag(page, from, to, across) {
  const row = (id) => page.locator('.thread-list .thread-entry[data-thread-id="' + id + '"]')
  const source = await row(from).boundingBox()
  const target = await row(to).boundingBox()
  const outside = across && (await row(across).boundingBox())
  const text = await row(from).locator('.thread-text').boundingBox()
  const x = text.x + 15
  const start = text.y + 10
  const cdp = touch && (await page.context().newCDPSession(page))
  const dispatch = (type, y) =>
    cdp.send('Input.dispatchTouchEvent', { type, touchPoints: y === undefined ? [] : [{ x, y }] })
  const move = (box) => {
    const y = box.y + box.height / 2
    return touch ? dispatch('touchMove', y) : page.mouse.move(x, y, { steps: 5 })
  }
  const slotAt = (box) =>
    page.waitForFunction((top) => {
      const slot = document.querySelector('.thread-list .session-dragging[data-drag-slot]')
      return slot && Math.abs(slot.getBoundingClientRect().top - top) < 2
    }, box.y)
  try {
    if (touch) {
      await dispatch('touchStart', start)
      await page.locator('.session-dragging').waitFor()
    } else {
      await page.mouse.move(x, start)
      await page.mouse.down()
    }
    await move(target)
    await slotAt(target)
    if (outside) {
      // Leave a valid preview before crossing. Releasing outside must discard
      // that destination even though the original row still owns the pointer.
      await move(outside)
      await slotAt(source)
      const ghost = await page.locator('.drag-preview').boundingBox()
      const y = ghost.y + start - source.y
      assert.ok(y > outside.y && y < outside.y + outside.height, 'pointer over opposite tier')
      const hit = await page.evaluate(
        ([x, y]) => document.elementFromPoint(x, y)?.closest('.thread-entry')?.dataset.threadId,
        [x, y],
      )
      assert.equal(hit, across)
    }
    acceptingDrop = !outside
    if (touch) await dispatch('touchEnd')
    else await page.mouse.up()
    await page.locator('.session-dragging, .drag-preview, [data-drag-slot]').waitFor({ state: 'detached' })
  } finally {
    if (cdp) await cdp.detach()
  }
}

async function snapshot(response, device) {
  assert.equal(response.status(), 200)
  assert.notEqual(response.headers()['x-rc-stub'], 'true')
  assert.equal(response.request().headers()['x-rc-device'], device)
  return response.json()
}

const browser = await launchFixtureBrowser()
try {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: touch,
    viewport: touch ? { width: 390, height: 900 } : { width: 1280, height: 960 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  await context.route('**/*', (route) => {
    const request = route.request()
    const url = request.url()
    const method = request.method()
    if (new URL(url).origin === origin) {
      if (method === 'GET') return route.continue()
      if (method === 'POST' && url === origin + '/api/v2/auth/login') return route.continue()
      if (method === 'PATCH' && url === order) {
        writes.push(request)
        if (acceptingDrop && writes.length === 1) return route.continue()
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
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill(user)
  await page.getByLabel('密码', { exact: true }).fill(password)
  const reads = () => Promise.all(views.map((view) => page.waitForResponse(preferences(view))))
  const [initial] = await Promise.all([
    reads(),
    page.waitForEvent('websocket'),
    page.getByRole('button', { name: '登录', exact: true }).click(),
  ])
  const device = initial[0].request().headers()['x-rc-device']
  assert.ok(device)
  assert.deepEqual(await Promise.all(initial.map((r) => snapshot(r, device))), views)
  const sort = page.getByLabel('会话排序', { exact: true })
  const filter = page.getByLabel('筛选值', { exact: true })
  await sort.selectOption('manual')
  await visible(page)
  assert.equal(await page.getByLabel('筛选类型', { exact: true }).inputValue(), 'device')
  await filter.selectOption(targetId)
  await visible(page, { single: true })
  if (!touch) await page.getByRole('button', { name: '搜索会话', exact: true }).click()
  const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
  const indexed = page.waitForResponse((response) => {
    const url = new URL(response.url())
    return (
      url.pathname === '/api/v2/targets/' + targetId + '/threads' &&
      url.searchParams.get('search') === 'match'
    )
  })
  await search.fill('match')
  await search.press('Enter')
  const matches = await snapshot(await indexed, device)
  assert.deepEqual(matches.threads.map((row) => row.id).sort(), [first, second, third, other, last].sort())
  await sort.selectOption('title-asc')
  const filtered = { single: true, search: true, mode: 'title-asc' }
  await visible(page, filtered)
  for (const path of [
    [first, second, other],
    [other, last, first],
  ]) {
    await drag(page, ...path)
    await visible(page, filtered)
    assert.equal(writes.length, 0, 'cross-tier drop wrote an order')
    assert.deepEqual(blocked, [])
  }

  const [patch] = await Promise.all([page.waitForResponse(order), drag(page, first, second)])
  acceptingDrop = false
  assert.equal(writes.length, 1)
  assert.equal(patch.request(), writes[0])
  assert.equal(patch.request().method(), 'PATCH')
  assert.deepEqual(patch.request().postDataJSON(), {
    pinned,
    targets: [
      {
        targetId,
        connectionEpoch: epoch,
        scope,
        revision,
        positions: { [second]: 0, [first]: 1, [third]: 2 },
      },
    ],
  })
  const saved = await snapshot(patch, device)
  assert.equal(saved.length, 1)
  await visible(page, { single: true, search: true, moved: true })
  await page.getByTitle('清空搜索', { exact: true }).click()
  await visible(page, { single: true, moved: true })
  await filter.selectOption('')
  await visible(page, { moved: true })
  const [reloaded] = await Promise.all([reads(), page.reload()])
  assert.deepEqual(
    await Promise.all(reloaded.map((r) => snapshot(r, device))),
    views.map((view) => (view === selected ? saved[0] : view)),
  )
  await visible(page, { moved: true })
  assert.equal(await filter.inputValue(), '')
  assert.equal(writes.length, 1, 'one dedicated write through reload')
  assert.deepEqual(blocked, [])
  console.log(JSON.stringify(saved))
} finally {
  await browser.close()
}
