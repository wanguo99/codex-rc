// Real prompt library, browser keyboard and composer. Only the restore case
// simulates one failed GET and signals foreground through the browser event.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as equal } from 'node:util'
import { api, origin, password, login, narrow, fixture, pair, check, button } from './registry_fixture.mjs'
import { base, selected, permit, open, firstText, peerText, message, matches } from './delivery_fixture.mjs'

const wide = { width: 1360, height: 840 },
  phone = { width: 390, height: 844 }
const variant = process.env.RC_TASK_SCENARIO
const path = api + 'prompts'
const initial = { revision: 0, items: [] }
const saved = { revision: 2, items: [firstText, peerText] }
const draft = 'A private unsent draft'
let save,
  send = false
function allow(req) {
  if (req.method() === 'PUT') {
    if (req.url() !== path || !save || !equal(save, req.postDataJSON())) return false
    save = null
    return true
  }
  if (!permit(req)) return false
  if (req.method() === 'PATCH') return true
  if (!send || req.url() !== selected + '/messages' || !message(req.postDataJSON(), firstText, null))
    return false
  send = false
  return true
}
const library = (page) => page.getByRole('dialog', { name: '常用提示词', exact: true })
async function seed(page, click) {
  const panel = library(page)
  const [fresh] = await Promise.all([page.waitForResponse(path), click(button(page, '常用提示词'))])
  assert.ok(fresh.ok() && equal(await fresh.json(), initial))
  for (const [index, value] of saved.items.entries()) {
    await click(panel.locator('.template-add'))
    const box = panel.getByLabel('新的常用提示词')
    await box.fill(value)
    const items = saved.items.slice(0, index + 1)
    save = { revision: index, items }
    const [r] = await Promise.all([
      page.waitForResponse((r) => r.url() === path && r.request().method() === 'PUT'),
      click(button(panel, '添加')),
    ])
    await box.waitFor({ state: 'detached' })
    assert.ok(!save && r.ok() && equal(await r.json(), { revision: index + 1, items }))
  }
  const row = panel.locator('.template-choice').first()
  assert.deepEqual(await panel.locator('.template-choice').allTextContents(), saved.items)
  return row
}
async function restored(ctx) {
  const { page, session, writes } = ctx
  // Separate temporary Web device writes two revisions, while the original
  // owner never opens the library. It has no message or approval permissions here.
  await fixture(
    narrow,
    async (peer, _, click) => {
      await peer.setViewportSize(wide)
      await peer.goto(origin)
      const [initialRead, other] = await Promise.all([
        peer.waitForResponse(path),
        login(peer, 'admin', password, click),
      ])
      assert.ok(
        other.deviceId !== session.deviceId && initialRead.ok() && equal(await initialRead.json(), initial),
      )
      await seed(peer, click)
    },
    (r) => r.method() === 'PUT' && allow(r),
  )
  await page.evaluate((path) => {
    const f = window.fetch
    const trace = (window.promptTrace = [])
    window.fetch = function (url, ...args) {
      if (new URL(url, location.href).href === path) trace.push('prompt')
      return Reflect.apply(f, this, arguments)
    }
  }, path)
  let stopped = false
  await page.route(
    api + 'targets',
    async (route) => {
      if (route.request().method() !== 'GET') return route.fallback()
      stopped = true
      await route.abort('failed')
    },
    { times: 1 },
  )
  const reply = page.waitForResponse(path)
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  const refreshed = await reply
  const trace = await page.evaluate(() => window.promptTrace)
  check(
    'W15-123',
    stopped &&
      equal(trace, ['lost', 'restored', 'prompt']) &&
      refreshed.ok() &&
      refreshed.request().headers()['x-rc-device'] === session.deviceId &&
      equal(await refreshed.json(), saved) &&
      !(await library(page).count()) &&
      !writes.length,
    '另一隔离设备真实保存两次，原浏览器未打开提示词库。模拟前台事件和一次 H045 断读，应用先报告失联再恢复，H042 重新读到同账号新顺序与修订',
  )
}
async function drag(page, choice) {
  const box = await choice.boundingBox()
  await choice.evaluate((el) => {
    el.addEventListener('pointerdown', (event) => (window.dragPointer = event.pointerId), { once: true })
    el.addEventListener(
      'click',
      (event) => (window.activation = { detail: event.detail, valid: event.isTrusted }),
      { capture: true, once: true },
    )
  })
  const x = box.x + box.width / 2,
    y = box.y + box.height / 2
  await page.mouse.move(x, y)
  await page.mouse.down()
  // WebKit may blur a button on pointerdown. Focus before drag recognition.
  await choice.focus()
  await page.mouse.move(x + 10, y)
  await page.locator('.drag-preview').waitFor()
  await choice.evaluate((el) => el.releasePointerCapture(window.dragPointer))
  await page.mouse.move(2, 2)
  await page.locator('.drag-preview').waitFor({ state: 'detached' })
  assert.ok(await choice.evaluate((el) => !window.activation && document.activeElement === el))
}
async function run(page, _writes, activate) {
  const list = variant === 'list',
    reading = variant === 'reading'
  if (list || reading) await page.setViewportSize(list ? phone : wide)
  if (variant === 'restore') {
    // Attach before the app. Its own restored listener begins H042 synchronously.
    await page.addInitScript(() => {
      window.addEventListener('codex-rc:read-connection-lost', () => window.promptTrace?.push('lost'))
      window.addEventListener('codex-rc:read-connection-restored', () => window.promptTrace?.push('restored'))
    })
  }
  const initialRead = page.waitForResponse(path)
  const ctx = await open(page, activate)
  assert.deepEqual(await (await initialRead).json(), initial)
  if (variant === 'restore') return restored(ctx)
  const { input, writes, control } = ctx
  const chat = page.locator('.chat'),
    panel = library(page)
  await input.fill(draft)
  if (list) {
    await activate(button(page, '返回会话列表'))
    await chat.waitFor({ state: 'hidden' })
    await page.setViewportSize(wide)
    await input.waitFor()
  } else if (reading) {
    await activate(button(page, '窗口内全屏'))
    await page.locator('.workspace.chat-fullscreen').waitFor()
  }
  const choice = await seed(page, activate)
  if (list || reading) {
    await page.setViewportSize(phone)
    await input.waitFor({ state: 'hidden' })
    assert.equal(await chat.isVisible(), reading)
  } else await drag(page, choice)
  assert.ok(
    !writes.length && (await panel.isVisible()) && (await choice.getAttribute('aria-disabled')) === 'false',
  )
  const endpoints = [
    selected + '/control',
    base + '/operations?' + new URLSearchParams({ threadId: control.thread.id }),
    api + 'targets',
  ]
  const reads = Promise.all(
    endpoints.map((url) =>
      page.waitForResponse((r) => r.url() === url && r.request().method() === 'GET' && r.ok()),
    ),
  )
  const response = page.waitForResponse(selected + '/messages')
  send = true
  if (variant === 'drag') await page.keyboard.press('Enter')
  else await activate(choice)
  // Release outside the control after the keyboard click, so a browser-
  // synthesized nonzero-detail mouse click cannot consume the one-shot guard.
  if (variant === 'drag') await page.mouse.up()
  const result = await response
  const actual = await reads
  await panel.waitFor({ state: 'detached' })
  const id = writes[0].operationId
  assert.ok(
    !send &&
      writes.length === 1 &&
      matches(await result.json(), id) &&
      result.ok() &&
      actual.every((r) => r.request().headers()['x-rc-device'] === ctx.session.deviceId),
  )
  if (list || reading) {
    assert.ok((await chat.isVisible()) === reading && !(await input.isVisible()))
    await page.setViewportSize(wide)
    await input.waitFor()
  } else assert.deepEqual(await page.evaluate(() => window.activation), { detail: 0, valid: true })
  await ctx.sent(1).waitFor()
  const valid =
    (await input.inputValue()) === draft && writes.length === 1 && (await ctx.sent(1).count()) === 1
  if (variant === 'drag') {
    check(
      'W15-207',
      valid,
      '鼠标按下后显式聚焦，真实拖动并释放捕获取消，焦点保持，可信 Enter 产生零点击次数事件并核对三项读取，原文单发。未模拟触摸长按',
    )
  } else {
    check(
      narrow ? (list ? 'W15-216' : 'W15-218') : 'FE6.prompt.mouse.' + variant,
      valid,
      (narrow ? '模拟触摸' : '桌面鼠标辅助观察') +
        (list ? '从窄屏回列表后加宽开库，再缩回列表' : '宽屏窗口内全屏开库，再缩至全屏阅读') +
        '，原会话仍可选词单发，未改变窄屏页面，加宽后草稿保留',
    )
  }
}
await pair(() => fixture(narrow, run, allow))
