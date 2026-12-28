// Observe native browser timers and abort signals, without advancing the clock.
// The 401 is genuine. Only 403/429 cases replace a scoped GET result.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { api, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import { open, base, selected, permit, message, matches, firstText, journal } from './delivery_fixture.mjs'

const variant = process.env.RC_TASK_SCENARIO
const fault = { expired: 401, denied: 403, rate: 429, overflow: 429 }
const effects = { denied: 'W21-109', rate: 'W21-110', overflow: 'W21-111' }
let armed = false
function allow(req) {
  if (!permit(req)) return false
  if (req.method() === 'PATCH') return true
  if (
    !armed ||
    req.method() !== 'POST' ||
    req.url() !== selected + '/messages' ||
    !message(req.postDataJSON(), firstText, null)
  )
    return false
  armed = false
  return true
}
function track({ variant, code, base, path }) {
  const native = window.setTimeout,
    read = window.fetch,
    timeout = AbortSignal.timeout,
    any = AbortSignal.any
  const state = (window.receiptSchedule = { calls: [], active: 0, concurrent: false, hidden: false })
  // Capture the actual timer's visibility wake-up. Calling that listener
  // alone avoids conflating a separately scheduled full workspace refresh.
  const listen = document.addEventListener
  document.addEventListener = function (type, cb, ...rest) {
    if (type === 'visibilitychange' && inside === 1000) state.wake = cb
    return Reflect.apply(listen, this, arguments)
  }
  const times = new WeakMap()
  let inside, owner
  window.setTimeout = function (cb, delay, ...args) {
    if (typeof cb !== 'function' || ![1000, 3000, 4000, 8000, 20000].includes(delay))
      return Reflect.apply(native, this, arguments)
    return native(
      function (...values) {
        inside = delay
        if (variant === 'visibility' && state.post && delay === 1000 && !state.hidden) {
          state.hidden = true
          Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
        }
        try {
          return Reflect.apply(cb, this, values)
        } finally {
          inside = undefined
        }
      },
      delay,
      ...args,
    )
  }
  AbortSignal.timeout = function (ms) {
    const signal = Reflect.apply(timeout, this, arguments)
    times.set(signal, ms)
    return signal
  }
  AbortSignal.any = function (signals) {
    const signal = Reflect.apply(any, this, arguments)
    if (Array.from(signals).some((s) => times.get(s) === 12000)) times.set(signal, 12000)
    return signal
  }
  // Each read makes a short-lived fetch controller. Observe its upstream
  // 12-second parent when the HTTP adapter synchronously wires cancellation.
  const add = AbortSignal.prototype.addEventListener
  AbortSignal.prototype.addEventListener = function (type, listener, options) {
    if (type === 'abort' && options?.once && times.get(this) === 12000) {
      owner = this
      queueMicrotask(() => {
        if (owner === this) owner = undefined
      })
    }
    return Reflect.apply(add, this, arguments)
  }
  window.fetch = async function (input, options) {
    const href = new URL(input, location.href).href
    if (options?.method === 'POST' && href === path) {
      const result = await Reflect.apply(read, this, arguments)
      state.post = performance.now()
      return result
    }
    if (options?.method !== 'GET' || !href.startsWith(base + '/operations/'))
      return Reflect.apply(read, this, arguments)
    const signal = owner ?? options.signal
    const entry = { signal, limit: times.get(signal), began: performance.now(), inside }
    const number = state.calls.push(entry)
    if (++state.active > 1) state.concurrent = true
    try {
      if (variant === 'expired') await window.expireReceiptDevice()
      const result = await Reflect.apply(read, this, arguments)
      if (variant === 'expired') {
        entry.ok = result.status === 401
        return result
      }
      entry.ok = result.ok
      if (variant === 'serial' && number === 1) await new Promise((r) => native(r, 3350))
      if (!code && variant !== 'retry') return result
      // Consume the real response before returning a controlled error.
      await result.arrayBuffer()
      const headers = { 'Content-Type': 'application/json' }
      if (variant === 'overflow') headers['Retry-After'] = '2147484'
      if (variant === 'retry' && number < 3) headers['Retry-After'] = number === 1 ? '4' : '1'
      return new Response(JSON.stringify({ detail: 'fixture read withheld' }), {
        headers,
        status: code || (number < 3 ? 429 : 403),
      })
    } finally {
      state.active--
      entry.end = performance.now()
    }
  }
}

async function run(page, _changes, activate) {
  const { input, send, writes, session, receipts } = await open(page, activate)
  const path = selected + '/messages'
  const actual = []
  page.on('response', (r) => {
    if (r.url().startsWith(base + '/operations/') && r.request().method() === 'GET') actual.push(r)
  })
  const identity = variant === 'expired' ? page.waitForResponse(api + 'auth/session') : null
  if (variant === 'expired')
    await page.exposeFunction('expireReceiptDevice', () =>
      page.context().clearCookies({ name: '__Host-rc-login-' + new URL(api).port }),
    )
  await page.evaluate(track, { variant, code: fault[variant], base, path })
  const answer = page.waitForResponse(path)
  await input.fill(firstText)
  armed = true
  await activate(send)
  const accepted = await answer
  const id = writes[0].operationId
  const pending = (data) => matches(data, id, 'message', 'unknown') && !data.reviewed
  assert.ok(!armed && accepted.ok() && pending(await accepted.json()))
  if (variant === 'visibility') {
    await page.waitForFunction(() => !!window.receiptSchedule.wake, null, { timeout: 5000 })
    assert.ok(
      !receipts.length &&
        (await page.evaluate(() => window.receiptSchedule.hidden && document.visibilityState === 'hidden')),
    )
    await page.evaluate(() => {
      window.receiptSchedule.back = performance.now()
      delete document.visibilityState
      Reflect.apply(window.receiptSchedule.wake, document, [new Event('visibilitychange')])
    })
  }
  const count = variant === 'serial' ? 4 : variant === 'retry' ? 3 : 1
  await page.waitForFunction(
    (count) => {
      const q = window.receiptSchedule
      return q.calls.length >= count && q.calls[count - 1].end
    },
    count,
    { timeout: 46000 },
  )
  if (variant !== 'visibility')
    await page.waitForFunction(() => window.receiptSchedule.calls.every((c) => c.signal.aborted), null, {
      timeout: 1800,
    })
  if (fault[variant]) await wait(3300)
  const { serial, delays, gaps, active, resumed, closed } = await page.evaluate(() => {
    const s = window.receiptSchedule
    return {
      serial: !s.concurrent && s.active === 0 && s.calls.every((r) => r.ok && r.limit === 12000),
      delays: s.calls.map((r) => r.inside),
      gaps: s.calls.map((c, i) => c.began - (i ? s.calls[i - 1].end : s.post)),
      active: s.calls.length,
      resumed: s.back && s.calls[0].began - s.back,
      closed: s.calls.every((c) => c.signal.aborted),
    }
  })
  assert.ok(
    serial &&
      active === count &&
      writes.length === 1 &&
      receipts.length === count &&
      receipts.every((r) => r === id) &&
      actual.length === count,
  )
  for (const response of actual) {
    assert.ok(
      (variant === 'expired' ? response.status() === 401 : response.ok()) &&
        response.request().headers()['x-rc-device'] === session.deviceId &&
        (variant === 'expired' || pending(await response.json())),
    )
  }
  if (variant === 'expired') {
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    check(
      'W21-108',
      closed &&
        delays[0] === 1000 &&
        (await (await identity).json()).authenticated === false &&
        !(await page.locator('.workspace').count()),
      '真实 H068 临发前仅删除合成设备登录 Cookie，服务端返回 401，H027 核实匿名并撤下工作台，跨下一轮无重读与重发。未测 H054',
    )
  } else if (variant === 'serial') {
    assert.deepEqual(delays, [1000, 3000, 8000, 20000])
    check(
      'W21-102',
      closed &&
        delays.every((d, i) => gaps[i] >= d - 20) &&
        (await journal(page, id)) &&
        (await button(page, '发送结果待核对').isVisible()),
      '真实浏览器定时参数依次为 1、3、8、20 秒，实耗时按 20 毫秒采样误差核对。首读暂缓 3.35 秒，四次同号串行，各继承 12 秒信号，最后任务中止且仍未知。未盘点未触发的隐藏定时器',
    )
  } else if (variant === 'visibility') {
    check(
      'W21-106',
      resumed >= 0 && resumed < 1500 && (await journal(page, id)),
      '仅模拟隐藏并触发真实计时器注册的唤醒监听，消息 H068 在隐藏时不读，恢复后按未决原编号单读。未测完整页面可见性流程、H054 或失效资格',
    )
  } else if (variant === 'retry') {
    assert.deepEqual(delays, [1000, 4000, 8000])
    check(
      'W21-107',
      closed && gaps[1] >= 3980 && gaps[2] >= 7980 && (await journal(page, id)),
      '真实 H068 后受控 429 指示 4 秒和 1 秒，分别等待 4 秒、8 秒，第三次受控 403 停止。未测 H054',
    )
  } else {
    check(
      effects[variant],
      closed && delays[0] === 1000 && writes.length === 1,
      '真实 H068 后受控 ' +
        { denied: '403', rate: '429 无等待', overflow: '429 等待超出浏览器计时范围' }[variant] +
        '，同任务信号立即撤销，跨下一轮无额外读取与发送。未测 H054',
    )
  }
}
await pair(() => fixture(narrow, run, allow))
