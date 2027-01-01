// Use real key events on both viewport sizes. Narrow covers an external keyboard.
import assert from 'node:assert/strict'
import { api, narrow, fixture, pair, check } from './registry_fixture.mjs'
import {
  base,
  selected,
  epoch,
  turn,
  firstText,
  peerText,
  permit,
  open,
  message,
  matches,
  journal,
} from './delivery_fixture.mjs'

const [chord, start, steer] = {
  enter: ['Enter', 'W17-025', 'W17-029'],
  control: ['Control+Enter', 'W17-026', 'W17-030'],
  meta: ['Meta+Enter', 'W17-027', 'W17-031'],
  alt: ['Alt+Enter', 'W17-028', 'W17-032'],
}[process.env.RC_TASK_SCENARIO]
let allowed
function protect(req) {
  if (!permit(req)) return false
  if (req.method() !== 'POST') return true
  if (req.url() !== selected + '/messages' || !allowed || allowed !== req.postDataJSON().text) return false
  allowed = undefined
  return true
}

// Gate only the three reads after the Enter keydown, excluding older
// background reads cancelled by the application. Release unmodified fetches
// together. Keep the native timeout and do not retain payloads or credentials.
function observe() {
  const durations = new WeakMap()
  const timeout = AbortSignal.timeout
  const fetch = window.fetch
  window.messageDurations = []
  AbortSignal.timeout = function (ms) {
    const signal = Reflect.apply(timeout, this, [ms])
    durations.set(signal, ms)
    if (window.keyReads?.active && ms === 15000) window.keyReads.timed = true
    return signal
  }
  window.fetch = function (input, options) {
    if (options?.method === 'POST' && typeof input === 'string' && input.endsWith('/messages'))
      window.messageDurations.push(durations.get(options.signal))
    const pending = window.keyReads
    if (pending?.active && options?.method === 'GET' && typeof input === 'string') {
      const index = pending.urls.indexOf(new URL(input, location.href).href)
      if (index !== -1) {
        pending.started.add(index)
        return pending.gate.then(() => Reflect.apply(fetch, this, arguments))
      }
    }
    return Reflect.apply(fetch, this, arguments)
  }
}
async function deliver(ctx, initial, number) {
  const { page, input, writes, send, stop, sent } = ctx
  const controlUrl = selected + '/control'
  const messages = selected + '/messages'
  const operations = base + '/operations?' + new URLSearchParams({ threadId: ctx.control.thread.id })
  const text = number === 1 ? firstText : peerText
  const expected = number === 1 ? null : turn
  await input.fill(text)
  await send.waitFor()
  const urls = [controlUrl, operations, api + 'targets']
  await input.evaluate((el, urls) => {
    let release
    const gate = new Promise((done) => {
      release = done
    })
    window.keyReads = { urls, gate, release, started: new Set() }
    el.addEventListener(
      'keydown',
      function before(event) {
        if (event.key !== 'Enter') return
        el.removeEventListener('keydown', before, true)
        window.keyReads.active = true
      },
      true,
    )
    el.addEventListener('keydown', function onKey(event) {
      if (event.key !== 'Enter') return
      el.removeEventListener('keydown', onKey)
      el.dataset.testKey = [
        event.ctrlKey ? 'Control' : '',
        event.altKey ? 'Alt' : '',
        event.shiftKey ? 'Shift' : '',
        event.metaKey ? 'Meta' : '',
        event.key,
      ]
        .filter(Boolean)
        .join('+')
      el.dataset.testPrevented = String(event.defaultPrevented)
    })
  }, urls)
  let saved = false
  await page.route(
    messages,
    async (route) => {
      saved = await journal(page, route.request().postDataJSON().operationId)
      if (!protect(route.request())) return route.abort()
      await route.continue()
    },
    { times: 1 },
  )
  allowed = text
  await input.press(chord)
  // A global device refresh may overlap a delayed thread-control GET. Require
  // all three distinct reads to have started before releasing any of them.
  await page.waitForFunction(() => window.keyReads.started.size === 3)
  const concurrent = await page.evaluate(
    () => window.keyReads.timed && [...window.keyReads.started].sort().join() === '0,1,2',
  )
  assert.ok(concurrent)
  assert.equal(writes.length, number - 1)
  assert.equal(await send.count(), 0)
  const requests = new Set()
  const track = (req) => {
    if (urls.includes(req.url())) requests.add(req)
  }
  page.on('request', track)
  const responses = Promise.all(
    urls.map((url) =>
      page.waitForResponse((row) => row.url() === url && requests.has(row.request()) && row.ok()),
    ),
  )
  const delivered = page.waitForResponse(messages)
  const refresh = page.waitForResponse(
    (row) => row.url() === controlUrl && writes.length === number && row.ok() && requests.has(row.request()),
  )
  await page.evaluate(() => {
    window.keyReads.active = false
    window.keyReads.release()
  })
  const replies = await responses
  const [control, recent, targets] = await Promise.all(replies.map((row) => row.json()))
  const ack = await delivered
  const record = await ack.json()
  const data = writes[number - 1]
  const target = targets.items.find((item) => item.id === initial.id)
  await stop.waitFor()
  await sent(number).waitFor()
  const fresh = await (await refresh).json()
  page.off('request', track)
  assert.ok(
    fresh.epoch === epoch &&
      fresh.targetId === initial.id &&
      fresh.thread.id === control.thread.id &&
      fresh.thread.activeTurnId === turn,
  )
  if (number === 1) {
    check(
      'W17-002',
      concurrent &&
        replies.every((row) => row.ok() && requests.has(row.request()) && row.request().method() === 'GET') &&
        target.manageable &&
        target.connectionState === 'online' &&
        !!target.configRevision &&
        target.configRevision === initial.configRevision &&
        control.epoch === epoch &&
        control.targetId === target.id &&
        control.thread.id === ctx.control.thread.id &&
        control.thread.attached &&
        recent.items.length === 0 &&
        control.inputVersion === data.inputVersion,
      '同次按键预检中并行调用控制、近期操作与设备读取，暂缓三次 fetch 前无写入，实读目标配置、会话和代次一致',
    )
    check(
      'W17-074',
      saved &&
        message(data, text, expected) &&
        control.inputVersion === data.inputVersion &&
        (await page.evaluate(() => window.messageDurations.join())) === '60000',
      '消息派发前仅登记定位字段，实发请求带相同编号、输入版本、代次和预期轮次，浏览器原生信号超时为 60 秒',
    )
  }
  check(
    number === 1 ? start : steer,
    (await input.getAttribute('data-test-key')) === chord &&
      (await input.getAttribute('data-test-prevented')) === 'true' &&
      ack.ok() &&
      saved &&
      writes.length === number &&
      message(data, text, expected) &&
      control.inputVersion === data.inputVersion &&
      (control.thread.activeTurnId ?? null) === expected &&
      matches(record, data.operationId) &&
      (number === 1 ||
        (writes[0].operationId !== data.operationId &&
          recent.items.some((item) => matches(item, writes[0].operationId)))) &&
      (await input.inputValue()) === '' &&
      (await sent(number).count()) === 1,
    chord +
      (number === 1
        ? ' 阻止换行，空轮次新发一次，获得原编号确认和单条真实回显'
        : ' 阻止换行，核对活动轮次和上一回执后追加一次，独立编号确认与回显一致'),
  )
  if (number === 2) {
    await input.fill('unsent')
    await send.waitFor()
    check(
      'W17-079',
      fresh.epoch === epoch &&
        fresh.targetId === initial.id &&
        fresh.thread.id === control.thread.id &&
        fresh.thread.activeTurnId === turn &&
        (await sent(1).count()) === 1 &&
        (await sent(2).count()) === 1 &&
        writes.length === 2 &&
        (await input.inputValue()) === 'unsent',
      '两次已确认后分别重新读取当前会话控制，两条原生回显各一，新的草稿可发但未自动发送，未覆盖未确认分支',
    )
  }
}
async function run(page, _writes, activate, requireSerial = false) {
  await page.addInitScript(observe)
  const initial = page.waitForResponse(api + 'targets')
  const ctx = await open(page, activate, requireSerial)
  const [target] = (await (await initial).json()).items
  await deliver(ctx, target, 1)
  await deliver(ctx, target, 2)
  await page.waitForLoadState('networkidle')
  assert.equal(ctx.writes.length, 2)
  assert.equal(allowed, undefined)
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, protect))
export { run, protect as authorize }
