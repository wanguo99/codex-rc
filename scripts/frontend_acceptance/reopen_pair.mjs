// Use the existing isolated reader. Delay only H080 delivery when a prior
// locator exists. All response bodies and reading writes remain unmodified.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const reader = readerAccess()
function install() {
  const fetch = window.fetch,
    later = window.setTimeout
  const previous = history.state?.codexRcOpenSession
  const log = (window.rowAudit = { seen: [], hold: false })
  let timer,
    order = 0
  const gate = new Promise((resolve) => {
    window.finishHistory = resolve
  })
  window.setTimeout = function (callback, ms, ...args) {
    const id = later.call(this, callback, ms, ...args)
    timer = ms
    queueMicrotask(() => (timer = undefined))
    return id
  }
  window.fetch = async function (input, init) {
    const path = new URL(input, location.href).pathname
    const match = path.match(
      /^\/api\/v2\/targets\/[^/]+\/(?:threads\/[^/]+\/)?(active-threads|pending|threads|transcript|reading|preferences)$/,
    )
    if (!match) return fetch(input, init)
    const kind = match[1]
    const event = { start: ++order, kind, method: init.method, ms: timer, keepalive: init.keepalive === true }
    log.seen.push(event)
    const reply = await fetch(input, init)
    event.ok = reply.ok
    event.done = ++order
    if (kind === 'threads' && init.method === 'GET' && previous && reply.ok) {
      const data = await reply.clone().json()
      if (data.targetId === previous.target && data.epoch === previous.epoch) {
        log.hold = true
        await gate
        log.released = true
      }
    }
    return reply
  }
}
async function run(page, writes, activate) {
  await page.addInitScript(install)
  await page.goto(origin)
  const targets = page.waitForResponse(api + 'targets')
  const who = await login(page, 'admin', password, activate)
  const [target] = (await (await targets).json()).items
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  assert.ok(target.manageable && thread && who.deviceId)
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const url = reader.select(base, thread)
  const read = (method) =>
    page.waitForResponse((r) => r.url().startsWith(url + '/reading?') && r.request().method() === method)
  const visible = () =>
    page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollHeight > 2200)
  const open = () => activate(row.locator('.thread-row'))
  const move = async (top, leaving = false) => {
    const ack = read('PATCH')
    await page.locator('.chat .transcript').evaluate(
      (view, { top, touch, leaving }) => {
        view.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
        view.scrollTop = top
        view.dispatchEvent(new Event('scroll'))
        if (leaving) window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }))
      },
      { top, touch: narrow, leaving },
    )
    return { ack }
  }
  const first = read('GET')
  await open()
  const state = await (await first).json()
  await visible()
  await page.waitForFunction(
    () => document.querySelector('.chat .transcript')?.scrollTop > 1000 && history.state?.codexRcOpenSession,
  )
  const { ack } = await move(420, true)
  const reply = await ack
  const sent = reply.request().postDataJSON(),
    saved = await reply.json()
  const position = (a, b) =>
    !!a &&
    !!b &&
    ['block', 'pages', 'width', 'turn', 'item'].every((k) => a[k] === b[k]) &&
    Math.abs(a.offset - b.offset) < 1e-7 &&
    Math.abs(a.fraction - b.fraction) < 1e-7
  const trace = () => page.evaluate(() => window.rowAudit)
  const start = await trace()
  check(
    'W22-142',
    state.revision === 0 &&
      reply.ok() &&
      sent.revision === 0 &&
      sent.mark?.item === 'answer' &&
      saved.revision === 1 &&
      position(saved.mark, sent.mark) &&
      (await reply.request().headerValue('x-rc-device')) === who.deviceId &&
      start.seen.filter((r) => r.keepalive).length === 1 &&
      start.seen.some((r) => r.method === 'PATCH' && r.kind === 'reading' && r.keepalive),
    '在已滚动的真实阅读页派发 pagehide，只有当前阅读位置 PATCH 开启 keepalive。同设备真实写入一次并返回下一修订。未关闭浏览器进程',
  )
  const restored = read('GET')
  const text = page.waitForResponse((r) => r.url().startsWith(url + '/transcript?'))
  const active = page.waitForResponse(base + '/active-threads')
  const pending = page.waitForResponse(base + '/pending')
  await page.reload()
  await visible()
  const [book, historyPage, loaded, index] = await Promise.all([restored, text, active, pending])
  const answer = await book.json()
  await page.waitForFunction(() => window.rowAudit.hold)
  const locator = await page.evaluate(() => history.state.codexRcOpenSession)
  const observed = await trace()
  const listed = await loaded.json(),
    activity = await index.json()
  const at = (name) => observed.seen.findIndex((e) => e.kind === name && e.method === 'GET' && e.ok)
  const earlier = (name) =>
    at(name) >= 0 &&
    at('transcript') >= 0 &&
    observed.seen[at(name)].done < observed.seen[at('transcript')].start
  const same = async (r) => r.ok() && (await r.request().headerValue('x-rc-device')) === who.deviceId
  check(
    'W07-074',
    (await same(book)) &&
      (await same(historyPage)) &&
      (await same(loaded)) &&
      (await same(index)) &&
      earlier('active-threads') &&
      earlier('pending') &&
      observed.hold &&
      !observed.released &&
      locator.target === target.id &&
      locator.threadId === thread &&
      !locator.archived &&
      listed.targetId === target.id &&
      listed.epoch === locator.epoch &&
      listed.loadedIds.includes(thread) &&
      activity.targetId === target.id &&
      activity.epoch === locator.epoch &&
      (await historyPage.json()).epoch === locator.epoch &&
      answer.revision === saved.revision &&
      position(answer.mark, saved.mark) &&
      (await page.getByLabel('会话消息输入', { exact: true }).isVisible()),
    '保留本页原会话后重载，真实活跃目录和待办读取已核实，常规历史目录仍延迟交付时已打开原会话。正文同代次，书签修订与原位置匹配',
  )
  await page.evaluate(() => window.finishHistory())
  await page.waitForFunction(() => window.rowAudit.released)
  const duration = (name) => observed.seen[at(name)].ms
  check(
    'W22-150',
    duration('transcript') === 30000,
    '原会话实际 H108 GET 请求前分配 30 秒单次计时，不外推到调用方总期限',
  )
  check('W22-151', duration('threads') === 25000, '实际 H080 GET 请求前分配 25 秒单次计时，读取成功后放行')
  if (!narrow) return
  let revision = saved.revision
  for (const click of [true, false]) {
    const back = button(page, '返回会话列表')
    await back.waitFor()
    await visible()
    await page.evaluate(() => document.fonts.ready)
    const { ack } = await move(click ? 710 : 260)
    if (click) await back.click()
    else await back.tap()
    await row.waitFor()
    const write = await ack
    const current = await write.json()
    const prior = write.request().postDataJSON()
    const before = await page.evaluate(() => history.state.codexRcOpenSession)
    const recent = page.waitForResponse((r) => r.url().startsWith(base + '/threads?'))
    await page.reload()
    await row.waitFor()
    await page.getByText('alpha history', { exact: true }).first().waitFor()
    const clean = await trace()
    check(
      click ? 'W07-034' : 'W07-097',
      !before &&
        (await same(write)) &&
        prior.revision === revision &&
        current.revision === revision + 1 &&
        prior.mark?.item === 'answer' &&
        position(current.mark, prior.mark) &&
        (await same(await recent)) &&
        !(await back.isVisible()) &&
        !(await page.evaluate(() => history.state.codexRcOpenSession)) &&
        !clean.seen.some((r) => ['reading', 'transcript'].includes(r.kind)) &&
        writes.every((v) => v === auth + 'login' || v.startsWith(base + '/')),
      (click ? '在手机布局点按标题栏' : '使用模拟触屏轻点标题栏') +
        '返回列表，真实位置写入返回下一修订。本页定位已清除，重载完整目录后仍在列表，未恢复聊天或加载正文',
    )
    revision = current.revision
    if (click) {
      const readback = read('GET')
      await open()
      assert.equal((await (await readback).json()).revision, current.revision)
    }
  }
}
await pair(() => fixture(narrow, run, reader.permit))
