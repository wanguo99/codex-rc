// One inconclusive synthetic input, then one explicitly approved receipt
// review. The only delay is after a genuine commit. No answers or commands.
import assert from 'node:assert/strict'
import { api, narrow, button, field, fixture, pair, check } from './registry_fixture.mjs'
import { base, selected, open, permit, firstText, message, matches, journal } from './delivery_fixture.mjs'
import { one, until } from './interaction_pair.mjs'

let writing = false,
  reviewed = false,
  path
function allow(req) {
  if (req.method() === 'PATCH') return permit(req)
  if (req.method() !== 'POST') return false
  if (
    writing &&
    req.url() === selected + '/messages' &&
    permit(req) &&
    message(req.postDataJSON(), firstText, null)
  ) {
    writing = false
    return true
  }
  if (!reviewed && path && req.url() === path + '/review' && JSON.stringify(req.postDataJSON()) === '{}') {
    reviewed = true
    return true
  }
  return false
}
function hold({ path, recent }) {
  const timeout = AbortSignal.timeout,
    native = window.fetch,
    confirm = window.confirm
  const wait = Promise.withResolvers()
  const state = (window.lateReview = { held: [], reads: 0, writes: 0, signal: null, release: wait.resolve })
  let arm = false,
    committed = false
  window.confirm = function (...args) {
    window.confirm = confirm
    arm = Reflect.apply(confirm, this, args)
    return arm
  }
  AbortSignal.timeout = function (ms) {
    const signal = Reflect.apply(timeout, this, arguments)
    if (arm && ms === 12000 && !state.signal) {
      state.signal = signal
      state.began = performance.now()
      AbortSignal.timeout = timeout
    }
    return signal
  }
  window.fetch = async function (input, options) {
    const href = new URL(input, location.href).href
    if (options.method === 'GET' && committed && (href === path || href === recent)) {
      if (href === path) state.held.push(options.signal)
      await wait.promise
    }
    if (state.signal && !committed && href === path && options.method === 'GET' && options.signal)
      state.reads++
    if (state.signal && href === path + '/review' && options.method === 'POST') {
      committed = true
      state.writes++
      state.cancellable = !!options.signal
      const reply = await Reflect.apply(native, this, arguments)
      // The service's reply has already reached the browser. Let the original
      // UI-owned timeout elapse before handing the identical response to Vue.
      await reply.clone().json()
      state.committedAt = performance.now()
      if (!state.signal.aborted)
        await new Promise((resolve) => state.signal.addEventListener('abort', resolve, { once: true }))
      state.ended = performance.now()
      return reply
    }
    return Reflect.apply(native, this, arguments)
  }
}

async function run(page, _all, activate) {
  const seen = []
  page.on('response', (r) => {
    if (r.ok() && r.request().method() === 'GET') seen.push(r)
  })
  const ctx = await open(page, activate)
  const { input, session, send, writes, control } = ctx
  const ack = page.waitForResponse(selected + '/messages')
  await input.fill(firstText)
  writing = true
  await activate(send)
  const result = await ack
  const id = one(writes).operationId
  const match = (v, done) => matches(v, id, 'message', 'unknown') && v.reviewed === done
  assert.ok(result.ok() && !writing && match(await result.json(), false))
  path = base + '/operations/' + id
  const suffix = '?' + new URLSearchParams({ threadId: control.thread.id })
  const history = base + '/operation-history' + suffix
  const recent = base + '/operations' + suffix
  const checked = async (r, done) =>
    r.ok() &&
    r.request().headers()['x-rc-device'] === session.deviceId &&
    match(one((await r.json()).items), done)
  const menu = button(page, '核对上次操作')
  const panel = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const row = panel.locator('.operation-history-item')
  const mark = button(row, '已在原终端核对')
  const alert = panel.getByRole('alert')
  const list = page.waitForResponse(history)
  await activate(menu)
  await mark.waitFor()
  assert.ok(await checked(await list, false))
  const scope = async () =>
    (await field(panel, '操作记录连接').inputValue()) === control.targetId &&
    (await field(panel, '仅当前会话').isChecked()) &&
    (await row.getByText(id, { exact: true }).isVisible())
  assert.ok((await scope()) && (await journal(page, id)))
  await page.evaluate(hold, { path, recent })
  const begin = seen.length
  page.once('dialog', async (d) => {
    if (d.type() === 'confirm' && d.message().includes('原终端') && d.message().includes('不会再次提交'))
      await d.accept()
    else await d.dismiss()
  })
  const post = page.waitForResponse(path + '/review')
  try {
    await activate(mark)
    const done = await post
    assert.ok(done.ok() && reviewed && match(await done.json(), true))
    const fresh = seen.slice(begin).find((r) => r.url() === path)
    assert.ok(fresh && match(await fresh.json(), false))
    if (narrow)
      check(
        'W21-169',
        (await scope()) &&
          seen.some((r) => r.url() === api + 'targets') &&
          seen.some((r) => r.url() === recent) &&
          seen.some((r) => r.url() === selected + '/control') &&
          writes.length === 1,
        '触屏从未决原编号打开历史，预选当前设备与会话，上下文含控制、近期记录、设备读取。人工核对前复读 H068，仅验消息动作',
      )
    await alert.filter({ hasText: '连接或登录身份已变化。' }).waitFor({ timeout: 17000 })
    const late = await page.evaluate(() => {
      const s = window.lateReview
      return (
        s.signal.reason?.name === 'TimeoutError' &&
        s.ended - s.began >= 11950 &&
        s.committedAt - s.began < 12000 &&
        s.reads === 1 &&
        s.writes === 1 &&
        !s.cancellable
      )
    })
    check(
      'W21-172',
      late &&
        (await alert.innerText()) === '连接或登录身份已变化。' &&
        (await row.getByText('结果未知', { exact: true }).isVisible()) &&
        (await mark.isEnabled()) &&
        (await journal(page, id)) &&
        writes.length === 1,
      '真实 H069 服务端已核对，暂缓原回包至浏览器 12 秒信号实际超时。原行仍未知，显示过期提示且核对按钮解锁，操作号保留',
    )
    const read = page.waitForResponse(history)
    await activate(button(panel, '刷新操作记录'))
    const restored = await checked(await read, true)
    await row.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
    await until(async () => !(await journal(page, id)))
    check(
      'W21-173',
      restored && (await scope()) && !(await mark.count()) && !(await alert.count()) && writes.length === 1,
      '主动刷新原始 H066 会话页，真实记录已核对，错误和人工核对按钮消失，无重复写入',
    )
    const aborted = await page.evaluate(() => window.lateReview.held.some((s) => s.aborted))
    check(
      'W21-159',
      aborted && !(await journal(page, id)) && writes.length === 1,
      '原编号人工核对结果由列表确认后，同号后台在途读取立即中止。只验中止信号与未决定位清理',
    )
  } finally {
    await page.evaluate(() => window.lateReview.release())
  }
}
await pair(() => fixture(narrow, run, allow))
