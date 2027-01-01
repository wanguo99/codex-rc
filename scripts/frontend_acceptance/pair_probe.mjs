// Called only by pair_probe.py with an isolated server and ephemeral credentials.
import assert from 'node:assert/strict'
import { json } from 'node:stream/consumers'
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'

const { engine, launchFixtureBrowser } = await import(
  pathToFileURL(resolve(process.argv[2], 'tests/fixture-browser.mjs'))
)

const { origin, password, username, mode, count } = await json(process.stdin)
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
assert.ok(['python', 'simulated-rust', 'rust'].includes(mode))
const success = mode === 'python'
const browser = await launchFixtureBrowser()
const orderPath = origin + '/api/v2/session-order'
const settingsPath = origin + '/api/v2/appearance'
const report = {
  engine,
  browserVersion: browser.version(),
  orders: [],
  moves: [],
  put: null,
  peerNotification: false,
}
const writes = []
const events = []
const checkEmpty = success && count === 2
let unexpected = false
const rows = (page) => page.locator('.thread-list .thread-row.row-reorderable')
const sort = (page) => page.getByLabel('会话排序', { exact: true })
const button = (root, name) => root.getByRole('button', { name, exact: true })
const labels = (page) =>
  rows(page)
    .locator('.session-title-text')
    .evaluateAll((items) => items.map((el) => el.textContent.trim()))
const readSettings = (page) =>
  page.waitForResponse((r) => r.url() === settingsPath && r.request().method() === 'GET')

async function login(narrow) {
  const page = await browser.newPage({
    viewport: narrow ? { width: 390, height: 844 } : { width: 1360, height: 840 },
    ignoreHTTPSErrors: true,
    hasTouch: narrow && engine === 'chromium',
    serviceWorkers: 'block',
  })
  page.setDefaultTimeout(16000)
  if (narrow) {
    page.on('websocket', (socket) => {
      if (new URL(socket.url()).pathname !== '/api/v2/events') return
      socket.on('framereceived', ({ payload }) => {
        const frame = JSON.parse(payload)
        if (frame.type === 'mutes.changed') events.push(frame)
        if (frame.type === 'mutes.changed' && frame.schemaVersion === 2 && frame.revision === 1)
          report.peerNotification = true
      })
    })
  }
  await page.route('**/*', (route) => {
    const req = route.request()
    const path = new URL(req.url())
    if (path.origin !== origin) return route.abort()
    if (/\/terminals?(?:\/|$)/.test(path.pathname)) {
      unexpected = true
      return route.abort()
    }
    if (req.method() === 'GET' || (path.pathname === '/api/v2/auth/login' && req.method() === 'POST'))
      return route.continue()
    const ordering = req.url() === orderPath && req.method() === 'PATCH'
    const setting = req.url() === settingsPath && req.method() === 'PUT'
    if (!ordering && !setting) {
      unexpected = true
      return route.abort()
    }
    writes.push(req.method())
    if (mode !== 'simulated-rust') return route.continue()
    return ordering
      ? route.fulfill({ status: 405, body: '' })
      : route.fulfill({ status: 422, json: { detail: 'fixture' } })
  })
  await page.goto(origin + '/login')
  await page.fill('#login-name', username)
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  await rows(page).nth(1).waitFor()
  return page
}

// Chromium exposes a browser input channel for a held contact. Keep the
// narrow mouse path separate and do not label other engines' taps as drags.
async function longPressMove(page, items) {
  const cdp = await page.context().newCDPSession(page)
  const source = items.first()
  const target = items.nth(1)
  const from = await source.locator('.thread-text').boundingBox()
  const to = await target.boundingBox()
  const x = from.x + 15
  const y = from.y + 10
  const endY = to.y + to.height - 8
  assert.ok(endY < page.viewportSize().height)
  const contact = await source.evaluateHandle((row) => {
    const events = []
    for (const type of ['pointerdown', 'pointerup'])
      row.addEventListener(type, (e) => events.push([e.type, e.pointerType, e.isTrusted]), {
        once: true,
        capture: true,
      })
    return events
  })
  try {
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
    await page.locator('.session-dragging').waitFor()
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x + 8, y: endY }] })
    await page.waitForFunction(
      (top) => document.querySelector('[data-drag-slot]')?.getBoundingClientRect().top > top,
      from.y,
    )
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    assert.deepEqual(await contact.jsonValue(), [
      ['pointerdown', 'touch', true],
      ['pointerup', 'touch', true],
    ])
    await page.locator('.drag-preview').waitFor({ state: 'detached' })
  } finally {
    await contact.dispose()
    await cdp.detach()
  }
}

async function move(page, action, narrow) {
  const before = await labels(page)
  assert.equal(new Set(before).size, 2)
  const prior = await sort(page).inputValue()
  const reads = []
  const onRead = (r) => {
    if (r.ok() && r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/preferences'))
      reads.push(r.url())
  }
  page.on('response', onRead)
  const items = rows(page)
  const [reply] = await Promise.all([
    page.waitForResponse(orderPath),
    action === 'touch'
      ? longPressMove(page, items)
      : action === 'drag'
        ? items.first().dragTo(items.nth(1))
        : action === 'up'
          ? items.nth(1).press('ArrowUp')
          : items.first().press('ArrowDown'),
  ])
  await reply.finished()
  assert.equal(reply.status(), success ? 200 : 405)
  const body = reply.request().postDataJSON()
  assert.equal(body.targets.length, count)
  report.orders.push({ body, before })
  if (success) {
    const saved = await reply.json()
    for (const item of body.targets) {
      const record = saved.find((x) => x.targetId === item.targetId)
      assert.equal(record.revision, item.revision + 1)
      assert.deepEqual(record.manualRanks, item.positions)
    }
  }
  await page.waitForFunction(
    ([names, mode]) => {
      const entries = [...document.querySelectorAll('.thread-list .row-reorderable .session-title-text')]
      return (
        document.querySelector('select[aria-label="会话排序"]')?.value === mode &&
        entries.length === 2 &&
        entries.every((el, i) => el.textContent.trim() === names[i])
      )
    },
    [success ? before.toReversed() : before, success ? 'manual' : prior],
  )
  page.off('response', onRead)
  const unsupported = page.getByRole('status').filter({ hasText: '当前服务不支持保存该偏好' })
  if (!success) {
    await unsupported.first().waitFor()
    assert.deepEqual(
      reads.map((s) => new URL(s).pathname).sort(),
      body.targets.map((t) => '/api/v2/targets/' + t.targetId + '/preferences').sort(),
    )
  }
  const notice = await unsupported.first().isVisible()
  assert.equal(notice, !success)
  report.moves.push({
    action,
    narrow,
    notice,
    status: reply.status(),
    rereads: reads.length,
  })
  assert.equal(writes.length, report.moves.length)
}

async function preferences(desktop, phone) {
  const panel = desktop.getByRole('dialog', { name: '系统设置' })
  const open = async () => {
    const [read] = await Promise.all([readSettings(desktop), button(desktop, '系统设置').click()])
    await panel.waitFor()
    assert.equal(read.status(), 200)
    return read.json()
  }
  const before = await open()
  assert.equal(before.revision, 0)
  await panel.getByRole('tab', { name: '交互', exact: true }).click()
  await panel.getByRole('combobox', { name: '手机会话左滑' }).selectOption('menu')
  for (const name of ['工作计划按钮', 'Plan 模式开关'])
    await panel.getByRole('switch', { name, exact: true }).uncheck()
  const editorRequests = []
  const record = (request) => {
    if (request.url() === settingsPath) editorRequests.push(request.method())
  }
  desktop.on('request', record)
  const peer = success ? readSettings(phone) : null
  const [reply] = await Promise.all([
    desktop.waitForResponse((r) => r.url() === settingsPath && r.request().method() === 'PUT'),
    button(panel, '保存设置').click(),
  ])
  report.put = reply.status()
  assert.equal(report.put, success ? 200 : 422)
  report.appearance = reply.request().postDataJSON()
  assert.deepEqual(report.appearance.settings.chatButtons, ['terminal'])
  const saved = panel.getByRole('status').filter({ hasText: '已保存' })
  const failed = panel.getByRole('alert').filter({ hasText: '个人设置未确认保存' })
  await (success ? saved : failed).waitFor()
  assert.equal(await (success ? failed : saved).count(), 0)
  await button(panel, '关闭设置').click()
  await panel.waitFor({ state: 'hidden' })
  // Count any automatic H015 read separately from the manual reopen below.
  report.beforeReopen = editorRequests.slice()
  if (!success) assert.deepEqual(report.beforeReopen, ['PUT', 'GET'])
  const after = await open()
  desktop.off('request', record)
  report.afterReopen = editorRequests.slice()
  if (success) {
    assert.equal(after.revision, 1)
    assert.deepEqual(after.settings, { popupExceptions: [], ...report.appearance.settings })
    assert.deepEqual(await (await peer).json(), after)
    assert.ok(report.peerNotification)
  } else {
    assert.deepEqual(report.afterReopen, ['PUT', 'GET', 'GET'])
    assert.deepEqual(after, before)
    assert.equal(report.peerNotification, false)
  }
  report.revision = after.revision
  if (checkEmpty) await checkEmptyButtons(desktop, phone, panel)
}

async function checkEmptyButtons(desktop, phone, panel) {
  const names = ['工作计划按钮', 'SSH 终端按钮', 'Plan 模式开关']
  const switches = (root, label) => root.getByRole('switch', { name: label, exact: true })
  const save = async (root, peer, revision, expected) => {
    const [response, remote] = await Promise.all([
      root.waitForResponse((r) => r.url() === settingsPath && r.request().method() === 'PUT'),
      readSettings(peer),
      button(root, '保存设置').click(),
    ])
    assert.equal(response.status(), 200)
    const input = response.request().postDataJSON()
    assert.equal(input.revision, revision - 1)
    assert.deepEqual(input.settings.chatButtons, expected)
    const current = await response.json()
    assert.equal(current.revision, revision)
    assert.deepEqual(current.settings.chatButtons, expected)
    assert.equal(remote.status(), 200)
    assert.deepEqual(await remote.json(), current)
    return current
  }
  await panel.getByRole('tab', { name: '交互', exact: true }).click()
  await switches(panel, names[1]).uncheck()
  const empty = await save(desktop, phone, 2, [])
  assert.deepEqual(
    events,
    [1, 2].map((revision) => ({ type: 'mutes.changed', schemaVersion: 2, revision })),
  )
  await phone.close()
  // Never seed this new browser context with local storage from either page.
  const fresh = await login(false)
  const dialog = fresh.getByRole('dialog', { name: '系统设置' })
  const [initial] = await Promise.all([readSettings(fresh), button(fresh, '系统设置').click()])
  assert.deepEqual(await initial.json(), empty)
  await dialog.getByRole('tab', { name: '交互', exact: true }).click()
  for (const name of names) assert.equal(await switches(dialog, name).isChecked(), false)
  await button(dialog, '恢复默认').click()
  for (const name of names) assert.ok(await switches(dialog, name).isChecked())
  const reset = await save(fresh, desktop, 3, ['plan', 'terminal', 'planMode'])
  report.emptyButtons = {
    peer: empty.revision,
    fresh: (await initial.json()).revision,
    reset: reset.revision,
  }
}

try {
  const [desktop, phone] = await Promise.all([login(false), login(true)])
  await move(desktop, 'down', false)
  await move(desktop, 'up', false)
  await move(desktop, 'drag', false)
  // Ensure the next device starts from its authoritative order and revision.
  await phone.reload()
  await rows(phone).nth(1).waitFor()
  await move(phone, 'drag', true)
  if (engine === 'chromium') await move(phone, 'touch', true)
  await preferences(desktop, phone)
  assert.equal(unexpected, false)
  assert.deepEqual(writes, [
    ...Array(engine === 'chromium' ? 5 : 4).fill('PATCH'),
    'PUT',
    ...(checkEmpty ? ['PUT', 'PUT'] : []),
  ])
  process.stdout.write(JSON.stringify(report))
} finally {
  await browser.close()
}
