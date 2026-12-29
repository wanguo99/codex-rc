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
const clockReads = new WeakMap()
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
  const key = JSON.stringify([targetId, epoch, from])
  const text = await row(from).locator('.thread-text').boundingBox()
  const x = text.x + 15
  const start = text.y + 10
  const cdp = touch && (await page.context().newCDPSession(page))
  const dispatch = (type, y) =>
    cdp.send('Input.dispatchTouchEvent', { type, touchPoints: y === undefined ? [] : [{ x, y }] })
  const move = async (box, destination = box) => {
    const y = box.y + box.height / 2
    if (touch) await dispatch('touchMove', y)
    else await page.mouse.move(x, y, { steps: 5 })
    await page.waitForFunction(
      ([key, destination, dy]) => {
        const slot = document.querySelector('.thread-list .session-dragging[data-drag-slot]')
        const ghost = document.querySelector('.drag-preview')
        if (slot?.dataset.sessionKey !== key || !ghost) return false
        const parent = slot.parentElement
        const top = parent.getBoundingClientRect().top - parent.scrollTop + destination.offset
        return (
          slot.style.order === String(destination.order) &&
          Math.abs(slot.getBoundingClientRect().top - top) < 2 &&
          Math.abs(ghost.getBoundingClientRect().top - parseFloat(ghost.style.top) - dy) < 2
        )
      },
      [key, destination, y - start],
    )
  }
  try {
    if (touch) {
      await dispatch('touchStart', start)
      // Keep the polling predicate synchronous. An unresolved Promise is
      // truthy in the polling loop and can release the drag before long press.
      const sample = await page.evaluateHandle(() => ({}))
      try {
        await page.waitForFunction(
          ([key, sample]) => {
            const slots = document.querySelectorAll('.session-dragging')
            const slot = slots[0]
            if (slots.length !== 1 || slot.dataset.sessionKey !== key) return false
            const ghost = document.querySelector('.drag-preview')
            if (!slot.matches('.thread-list [data-drag-slot]') || !ghost) return false
            const { width, height } = slot.getBoundingClientRect()
            if (!width || !height || getComputedStyle(slot).visibility !== 'visible') return false
            const parent = slot.parentElement
            const top = parent.getBoundingClientRect().top
            const scroll = parent.scrollTop
            const stable =
              sample.slot === slot && sample.ghost === ghost && sample.top === top && sample.scroll === scroll
            Object.assign(sample, { slot, ghost, top, scroll })
            return stable
          },
          [key, sample],
          { polling: 'raf' },
        )
      } finally {
        await sample.dispose()
      }
    } else {
      await page.mouse.move(x, start)
      await page.mouse.down()
    }
    // Match rowDrag's resting slots before neighbours animate. The group can
    // move with its outer scroller while the preview stays fixed to the viewport.
    const { source, target } = await row(from).evaluate((el, to) => {
      const parent = el.parentElement
      const rows = [...parent.querySelectorAll(':scope > .thread-entry')]
      const origin = parent.getBoundingClientRect().top - parent.scrollTop
      const box = (row) => {
        const { y, height } = row.getBoundingClientRect()
        return { y, height, offset: y - origin, order: rows.indexOf(row) }
      }
      const matches = rows.filter((row) => row.dataset.threadId === to)
      if (matches.length !== 1) throw new Error('Expected one same-tier drag target')
      return { source: box(el), target: box(matches[0]) }
    }, to)
    await move(target)
    const outside = across && (await row(across).boundingBox())
    if (across) {
      // Leave a valid preview before crossing. Releasing outside must discard
      // that destination even though the original row still owns the pointer.
      assert.ok(outside, 'opposite tier is visible')
      await move(outside, source)
      const y = await page
        .locator('.drag-preview')
        .evaluate((el, start) => el.getBoundingClientRect().top + start - parseFloat(el.style.top), start)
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

// Changing the filter or unloading the page can cancel a row's first
// message-time read while the server is still opening its SSH history
// channel. Check one complete clock per target before leaving each view.
function firstClocks(page, current = () => true) {
  return Promise.all(
    views.map((view) => {
      const prefix = origin + '/api/v2/targets/' + view.targetId + '/threads/'
      return page.waitForResponse(
        (r) =>
          r.url().startsWith(prefix) &&
          r.url().endsWith('/message-time?archived=false') &&
          current(r.request()),
      )
    }),
  )
}

async function checkClocks(responses, device) {
  for (const [i, response] of responses.entries()) {
    const value = await snapshot(response, device)
    assert.equal(response.request().method(), 'GET')
    assert.equal(value.targetId, views[i].targetId)
    assert.equal(value.epoch, views[i].epoch)
    assert.ok(threads.includes(value.threadId))
    assert.ok(response.url().endsWith('/threads/' + value.threadId + '/message-time?archived=false'))
  }
}

async function reloadPreferences(page, device) {
  // A GET from the outgoing document can finish during reload. Bind each
  // response to the first matching request issued by the new document.
  const urls = views.map(preferences)
  // When the second account arrives, some of the first account's rows
  // can leave the viewport. Wait for the restored manual order before
  // forwarding clock reads so a layout change cannot truncate a response.
  const rows = Promise.withResolvers()
  const current = new WeakSet()
  const requests = new Map()
  let navigation
  let received
  let committed
  const onDocument = (response) => {
    if (response.request() === navigation) received = navigation
  }
  const onRequest = (request) => {
    if (request.frame() !== page.mainFrame()) return
    if (request.isNavigationRequest()) {
      navigation = request
    } else if (committed && committed === navigation && request.method() === 'GET') {
      current.add(request)
      const url = request.url()
      if (urls.includes(url) && !requests.has(url)) requests.set(url, request)
      if (url.endsWith('/message-time?archived=false')) {
        clockReads.set(request, { ready: rows.promise, forwarded: false })
      }
    }
  }
  const onNavigation = (frame) => {
    if (frame === page.mainFrame()) committed ??= received
  }
  page.on('response', onDocument)
  page.on('request', onRequest)
  page.on('framenavigated', onNavigation)
  try {
    const reads = urls.map(async (url) => {
      const response = await page.waitForResponse((r) => r.request() === requests.get(url))
      return snapshot(response, device)
    })
    const reload = async () => {
      const document = await page.reload()
      assert.ok(document && document.request() === committed && committed === navigation, 'main frame reload')
      await visible(page, { moved: true })
      rows.resolve()
    }
    const [results, clocks] = await Promise.all([
      Promise.all(reads),
      firstClocks(page, (request) => current.has(request)),
      reload(),
    ])
    for (const response of clocks) assert.equal(clockReads.get(response.request())?.forwarded, true)
    await checkClocks(clocks, device)
    assert.ok(committed === navigation, 'no further navigation during clock reads')
    return results
  } finally {
    rows.resolve()
    page.off('response', onDocument)
    page.off('request', onRequest)
    page.off('framenavigated', onNavigation)
  }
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
  await context.route('**/*', async (route) => {
    const request = route.request()
    const url = request.url()
    const method = request.method()
    if (new URL(url).origin === origin) {
      if (method === 'GET') {
        const read = clockReads.get(request)
        if (read) {
          await read.ready
          read.forwarded = true
        }
        return route.continue()
      }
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
  const [initial, clocks] = await Promise.all([
    Promise.all(views.map((view) => page.waitForResponse(preferences(view)))),
    firstClocks(page),
    page.waitForEvent('websocket'),
    page.getByRole('button', { name: '登录', exact: true }).click(),
  ])
  const device = initial[0].request().headers()['x-rc-device']
  assert.ok(device)
  assert.deepEqual(await Promise.all(initial.map((r) => snapshot(r, device))), views)
  await checkClocks(clocks, device)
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
  assert.deepEqual(
    await reloadPreferences(page, device),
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
