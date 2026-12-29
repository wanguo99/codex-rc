// No API stubs. Observe the stock workbench's own saves, revision frames and reads.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'
import { sessionFilter } from '../frontend/tests/session-filter.mjs'

const { url, digest, password, thread, terminal } = await json(process.stdin)
const { host, origin, port } = new URL(url)
assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
assert.ok(origin === url && Number(port) >= 1024 && !['7002', '8001'].includes(port))
const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
const appearance = origin + '/api/v2/appearance'
const labels = { plan: '工作计划按钮', terminal: 'SSH 终端按钮', planMode: 'Plan 模式开关' }
const defaults = Object.keys(labels)
const draft = 'Synthetic unsent draft'
const records = []
const blocked = []
const button = (root, name) => root.getByRole('button', { name, exact: true })
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
const header = (page) => page.locator('.chat-header')
const input = (page) => page.getByLabel('会话消息输入', { exact: true })
const row = (page, name) => page.locator('.thread-row').filter({ hasText: name })
let stage = 'launch'
let revision = 0

async function snapshot(response) {
  assert.equal(response.status(), 200)
  assert.notEqual(response.headers()['x-rc-stub'], 'true')
  const view = await response.json()
  records.push([response.request().method(), view])
  return view
}

async function open(browser, mobile) {
  stage = mobile ? 'phone login' : 'desktop login'
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: mobile,
    viewport: mobile ? { width: 375, height: 812 } : { width: 1280, height: 860 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  const device = { page, mobile, writes: 0, details: [], notices: [], afterNotice: new WeakMap() }
  await context.route('**/*', (route) => {
    const request = route.request()
    const target = new URL(request.url())
    const method = request.method()
    if (target.origin === origin) {
      if (method === 'GET') {
        if (target.href === appearance) device.afterNotice.set(request, device.notices.at(-1)?.revision)
        if (target.pathname.endsWith('/details')) device.details.push(target.pathname + target.search)
        return route.continue()
      }
      if (method === 'POST' && target.pathname === '/api/v2/auth/login') return route.continue()
      if (method === 'PATCH' && target.pathname === thread + '/reading') return route.continue()
      if (method === 'PUT' && target.href === appearance) {
        device.writes++
        return route.continue()
      }
    }
    blocked.push(method)
    return route.abort()
  })
  await context.routeWebSocket(
    (dest) => dest.href !== 'wss://' + host + '/api/v2/events',
    (socket) => {
      blocked.push('socket')
      return socket.close()
    },
  )
  page.on('pageerror', () => blocked.push('page error'))
  page.on('response', (response) => {
    if (response.url() === appearance && response.status() !== 200)
      console.error('Appearance request failed', response.request().method(), response.status())
  })
  page.on('websocket', (ws) => {
    ws.on('framesent', ({ payload }) => {
      const { type } = JSON.parse(payload)
      if (!['workbench.ping', 'workbench.visibility', 'transcript.subscribe'].includes(type))
        blocked.push('unexpected workbench frame')
    })
    ws.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'mutes.changed') device.notices.push(frame)
    })
  })
  const landing = await page.goto(origin + '/login')
  const homepage = await landing.body()
  assert.equal(createHash('sha256').update(homepage).digest('hex'), digest)
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const [initial] = await Promise.all([
    page.waitForResponse(appearance),
    page.locator('button[type=submit]').click(),
  ])
  assert.deepEqual(await snapshot(initial), { revision: 0, settings: null })
  device.id = initial.request().headers()['x-rc-device']
  assert.ok(device.id)
  await row(page, 'Chat fixture').click()
  await input(page).waitFor()
  if (mobile) {
    device.cdp = await context.newCDPSession(page)
    await input(page).fill(draft)
    await input(page).blur()
  }
  return device
}

async function controls({ page }, buttons) {
  await header(page).getByText('Chat fixture', { exact: true }).waitFor()
  const status = page.locator('.composer-status')
  const mode = status.getByRole('checkbox', { name: 'Plan 模式', exact: true })
  for (const [key, locator] of [
    ['plan', button(header(page), '工作计划')],
    ['plan', button(status, '查看计划')],
    ['terminal', button(header(page), 'SSH 终端')],
    ['planMode', mode],
  ]) {
    const shown = buttons.includes(key) && (key !== 'terminal' || terminal)
    await locator.waitFor({ state: shown ? 'visible' : 'hidden' })
    if (shown && key === 'planMode') assert.ok(await mode.isChecked())
  }
}

const choice = (panel) => panel.getByRole('combobox', { name: '手机会话左滑' })
const toggle = (panel, key) => panel.getByRole('switch', { name: labels[key], exact: true })

async function verifyPanel(panel, swipe, buttons) {
  assert.equal(await choice(panel).inputValue(), swipe)
  for (const key of defaults) {
    const control = toggle(panel, key)
    if (key === 'terminal' && !terminal) assert.equal(await control.count(), 0)
    else assert.equal(await control.isChecked(), buttons.includes(key))
  }
}

async function settings({ page, mobile }, swipe, buttons) {
  if (mobile) {
    await button(header(page), '返回会话列表').tap()
    await button(page, '展开导航侧栏').tap()
    await button(dialog(page, '导航侧栏'), '系统设置').tap()
  } else await button(page, '系统设置').click()
  const panel = dialog(page, '系统设置')
  await panel.getByRole('tab', { name: '交互', exact: true }).click()
  await verifyPanel(panel, swipe, buttons)
  return panel
}

async function close(panel) {
  await button(panel, '关闭设置').click()
  await panel.waitFor({ state: 'detached' })
}

async function edit(panel, swipe, buttons) {
  await choice(panel).selectOption(swipe)
  for (const key of defaults) {
    if (key !== 'terminal' || terminal) await toggle(panel, key).setChecked(buttons.includes(key))
  }
  await verifyPanel(panel, swipe, buttons)
}

async function save(panel, writer, peer, swipe, buttons) {
  // A read triggered by a later focus or by opening Settings must not count as live sync.
  const next = revision + 1
  const [put, get] = await Promise.all([
    writer.page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
    peer.page.waitForResponse((r) => r.url() === appearance && peer.afterNotice.get(r.request()) === next),
    button(panel, '保存设置').click(),
  ])
  assert.equal(put.request().headers()['x-rc-device'], writer.id)
  assert.equal(get.request().headers()['x-rc-device'], peer.id)
  const body = put.request().postDataJSON()
  assert.equal(body.revision, revision)
  assert.equal(body.settings.chatSwipeLeft, swipe)
  assert.deepEqual(body.settings.chatButtons.toSorted(), buttons.toSorted())
  const saved = await snapshot(put)
  assert.equal(saved.revision, next)
  assert.equal(saved.settings.chatSwipeLeft, swipe)
  assert.deepEqual(saved.settings.chatButtons, body.settings.chatButtons)
  assert.deepEqual(peer.notices.at(-1), { type: 'mutes.changed', schemaVersion: 2, revision: next })
  assert.deepEqual(await snapshot(get), saved)
  await panel.getByRole('status').filter({ hasText: '已保存' }).waitFor()
  await close(panel)
  revision = next
  assert.equal(writer.writes + peer.writes, revision)
  assert.deepEqual(blocked, [])
}

const plan = (page) => dialog(page, '工作计划')
const menu = (page) => dialog(page, '会话管理')
const transcript = (page) => page.locator('.chat .transcript')

// Dispatch through Chromium's hit testing. Pause with the finger down to inspect the inert preview.
async function drag({ cdp }, target, start, distance) {
  await target.scrollIntoViewIfNeeded()
  const box = await target.boundingBox()
  const y = box.y + Math.min(55, box.height / 2)
  for (let i = 0; i <= 6; i++)
    await cdp.send('Input.dispatchTouchEvent', {
      type: i ? 'touchMove' : 'touchStart',
      touchPoints: [{ x: start + (distance * i) / 6, y }],
    })
}

async function release({ cdp, page }, cancel = false) {
  await cdp.send('Input.dispatchTouchEvent', {
    type: cancel ? 'touchCancel' : 'touchEnd',
    touchPoints: [],
  })
  await page.locator('[data-swipe]').waitFor({ state: 'detached' })
}

async function left(phone, destination, { cancel = false, archived = false } = {}) {
  const { page, details } = phone
  const count = details.length
  const preview = destination === 'plan' ? '.plan-window' : '.session-menu-dialog'
  await drag(phone, archived ? header(page) : transcript(page), archived ? 205 : 275, -170)
  await page.locator('[inert] ' + preview).waitFor()
  assert.equal(await menu(page).count(), 0)
  assert.equal(await plan(page).count(), 0)
  assert.equal(details.length, count)
  await release(phone, cancel)
  if (cancel) {
    assert.equal(await page.locator('.plan-window,.session-menu-dialog').count(), 0)
    assert.equal(await input(page).inputValue(), draft)
  } else if (destination === 'plan') {
    await readPlan(phone, count)
    assert.equal(await page.locator('.session-menu-dialog').count(), 0)
    return
  } else {
    const title = archived ? 'Archived fixture' : 'Chat fixture'
    await menu(page).getByRole('heading', { name: title, exact: true }).waitFor()
    assert.equal(await plan(page).count(), 0)
  }
  assert.equal(details.length, count)
}

async function readPlan(phone, count) {
  const { page, details } = phone
  const panel = plan(page)
  const title = panel.getByRole('heading', { name: 'Fixture proposal', exact: true })
  await title.waitFor()
  await panel.getByRole('button', { name: '关闭 Plan', exact: true, disabled: false }).waitFor()
  assert.deepEqual(details.slice(count), [thread + '/details?section=plan'])
  await drag(phone, title, 75, 170)
  await release(phone)
  await panel.waitFor({ state: 'detached' })
}

async function backFromMenu(phone) {
  const panel = menu(phone.page)
  await drag(phone, panel.getByRole('heading', { level: 2 }), 85, 170)
  await release(phone)
  await panel.waitFor({ state: 'detached' })
  await header(phone.page).waitFor()
}

async function checkPlanGesture(phone) {
  const { page } = phone
  const chat = transcript(page)
  await page.evaluate(() => document.fonts.ready)
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 300)
  const top = () => chat.evaluate((el) => el.scrollTop)
  const bottom = await top()
  await chat.hover()
  await page.mouse.wheel(0, -200)
  await page.waitForFunction((y) => document.querySelector('.chat .transcript').scrollTop < y - 150, bottom)
  const position = await top()
  stage = 'cancel plan preview'
  await left(phone, 'plan', { cancel: true })
  stage = 'default swipe to plan and back'
  await left(phone, 'plan')
  assert.ok(Math.abs((await top()) - position) < 3)
  assert.equal(await input(page).inputValue(), draft)
}

async function archiveFallback(phone) {
  stage = 'archived conversation fallback'
  const { page, details } = phone
  const before = details.length
  await button(header(page), '返回会话列表').tap()
  await sessionFilter(page, 'status').selectOption('archived')
  await row(page, 'Archived fixture').tap()
  await header(page).getByText('Archived fixture', { exact: true }).waitFor()
  assert.equal(await button(header(page), '工作计划').count(), 0)
  assert.equal(await button(header(page), 'SSH 终端').count(), 0)
  await left(phone, 'menu', { archived: true })
  await button(menu(page), '恢复归档').waitFor()
  assert.equal(await button(menu(page), '工作计划').count(), 0)
  await backFromMenu(phone)
  await header(page).getByText('Archived fixture', { exact: true }).waitFor()
  assert.equal(details.length, before)
}

async function exercise(desktop, phone) {
  const { page } = phone
  stage = 'default shortcuts'
  assert.notEqual(desktop.id, phone.id)
  await Promise.all([controls(desktop, defaults), controls(phone, defaults)])
  stage = 'discard unsaved changes'
  const initial = await settings(desktop, 'plan', defaults)
  await edit(initial, 'menu', terminal ? [] : ['terminal'])
  await close(initial)
  assert.equal(desktop.writes, 0)
  if (terminal) await checkPlanGesture(phone)

  // Consecutive choices change exactly one switch and cover all eight subsets.
  const subsets = terminal
    ? [
        ['terminal', 'planMode'],
        ['terminal'],
        ['plan', 'terminal'],
        ['plan'],
        ['plan', 'planMode'],
        ['planMode'],
        [],
      ]
    : [['terminal']]
  let previous = defaults
  for (const buttons of subsets) {
    stage = 'save buttons ' + (buttons.join(',') || 'none')
    const panel = await settings(desktop, 'plan', previous)
    await edit(panel, 'plan', buttons)
    await save(panel, desktop, phone, 'plan', buttons)
    stage = 'render buttons ' + (buttons.join(',') || 'none')
    await Promise.all([controls(desktop, buttons), controls(phone, buttons)])
    assert.equal(await input(page).inputValue(), draft)
    previous = buttons
  }
  if (terminal) {
    stage = 'swipe with all shortcuts hidden'
    await left(phone, 'plan')
    assert.equal(await input(page).inputValue(), draft)
  }
  stage = 'phone reads saved switches and changes only the swipe target'
  const stale = await settings(desktop, 'plan', previous)
  await button(stale, '恢复默认').click()
  const editor = await settings(phone, 'plan', previous)
  await edit(editor, 'menu', previous)
  await save(editor, phone, desktop, 'menu', previous)
  stage = 'stale desktop draft'
  await button(stale, '保存设置').click()
  await stale.getByRole('alert').filter({ hasText: '其他设备已修改设置' }).waitFor()
  await close(stale)
  assert.equal(desktop.writes + phone.writes, revision)
  await row(page, 'Chat fixture').tap()
  await controls(phone, previous)
  stage = 'cancel menu preview'
  await left(phone, 'menu', { cancel: true })
  stage = 'menu to plan and back to the same menu'
  await left(phone, 'menu')
  const before = phone.details.length
  await button(menu(page).getByRole('region', { name: '常用操作' }), '工作计划').tap()
  await readPlan(phone, before)
  await menu(page).getByRole('heading', { name: 'Chat fixture', exact: true }).waitFor()
  await backFromMenu(phone)
  assert.equal(await input(page).inputValue(), draft)

  stage = 'restore and save defaults'
  const reset = await settings(desktop, 'menu', previous)
  await button(reset, '恢复默认').click()
  await verifyPanel(reset, 'plan', defaults)
  await save(reset, desktop, phone, 'plan', defaults)
  await Promise.all([controls(desktop, defaults), controls(phone, defaults)])
  stage = 'restored plan gesture'
  await left(phone, 'plan')
  assert.equal(await input(page).inputValue(), draft)
  if (terminal) await archiveFallback(phone)
  stage = 'unchanged preferences after navigation'
  await close(await settings(desktop, 'plan', defaults))
  assert.equal(desktop.writes + phone.writes, revision)
  assert.equal(desktop.details.length, 0)
  // One read per confirmed plan opening. Previews, cancelled gestures and the archive add none.
  assert.equal(phone.details.length, terminal ? 4 : 2)
  assert.deepEqual(blocked, [])
}

const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
try {
  const desktop = await open(browser, false)
  const phone = await open(browser, true)
  await exercise(desktop, phone)
  console.log(JSON.stringify(records))
} catch (error) {
  // The workbench contains device and session identifiers. Report only the failed step and source line.
  const line = error.stack?.match(/rust_chat_controls\.mjs:(\d+)/)?.[1]
  console.error('Chromium chat controls failed at', stage, error.name, 'line', line, 'blocked', blocked)
  process.exitCode = 1
} finally {
  await browser.close()
}
