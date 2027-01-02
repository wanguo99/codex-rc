// Observe the public browser timer APIs only for this paired request. Keep
// credentials, status bodies, paths and user identifiers in the current page.
import assert from 'node:assert/strict'
import { api, auth, origin, button, password, login, pair, fixture, check } from './registry_fixture.mjs'

function inspect({ status, target }) {
  let generation
  const timeout = AbortSignal.timeout
  const combine = AbortSignal.any
  const listen = AbortSignal.prototype.addEventListener
  const later = window.setTimeout
  const clear = window.clearTimeout
  const request = window.fetch
  const timeouts = new WeakMap()
  let source, attempt
  const rows = []
  AbortSignal.timeout = function (ms) {
    const signal = timeout.call(AbortSignal, ms)
    timeouts.set(signal, { signal, ms, start: performance.now() })
    return signal
  }
  AbortSignal.any = function (signals) {
    const value = combine.call(AbortSignal, signals)
    if (Array.isArray(signals)) {
      const timer = signals.map((signal) => timeouts.get(signal)).find(Boolean)
      if (timer) timeouts.set(value, timer)
    }
    return value
  }
  AbortSignal.prototype.addEventListener = function (name, listener, options) {
    if (name === 'abort' && options?.once) source = timeouts.get(this)
    return listen.call(this, name, listener, options)
  }
  window.setTimeout = function (task, ms, ...args) {
    const id = later.call(window, task, ms, ...args)
    attempt = { id, ms, source }
    return id
  }
  window.clearTimeout = function (id) {
    for (const row of rows) if (row.id === id) row.cleared = true
    return clear.call(window, id)
  }
  window.fetch = async function (path, options) {
    if (new URL(path, location.href).href !== status || options.method !== 'GET')
      return request.call(window, path, options)
    const row = { ...attempt, start: performance.now() }
    rows.push(row)
    const result = await request.call(window, path, options)
    const value = await result.clone().json()
    if (rows.length === 1) generation = value.connectionEpoch
    row.ok =
      result.ok &&
      value.targetId === target &&
      value.binding?.targetId === target &&
      value.state === 'online' &&
      !!generation &&
      value.connectionEpoch === generation
    if (rows.length !== 1) return result
    // Do not manufacture an API response or alter any timeout. The temporary
    // service answers normally. Only delay the first delivery in the browser.
    const { signal } = options
    await new Promise((resolve) => {
      if (signal.aborted) resolve()
      else listen.call(signal, 'abort', resolve, { once: true })
    })
    row.aborted = signal.aborted
    row.fromCaller = !!row.source?.signal.aborted && signal.reason === row.source.signal.reason
    row.elapsed = Math.round(performance.now() - (row.source?.start ?? row.start))
    throw signal.reason
  }
  window.deadlineRows = () =>
    rows.map((r) => ({
      ok: r.ok,
      aborted: r.aborted,
      attempt: r.ms,
      caller: r.source?.ms,
      elapsed: r.elapsed,
      fromCaller: r.fromCaller,
      cleared: r.cleared,
    }))
}
async function run(page, writes, activate) {
  await page.goto(origin)
  const initial = page.waitForResponse(api + 'targets')
  const user = await login(page, 'admin', password, activate)
  const [entry] = (await (await initial).json()).items
  assert.ok(entry.manageable && entry.connectionState === 'online')
  const status = api + 'targets/' + encodeURIComponent(entry.id) + '/status'
  await activate(button(page, '连接管理'))
  const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
  const detail = page.getByRole('dialog', { name: '连接详情', exact: true })
  const card = panel.locator('.environment-card').filter({ hasText: entry.label })
  const open = async () => {
    const [reply] = await Promise.all([page.waitForResponse(status), activate(button(card, '详情'))])
    assert.ok(reply.ok() && (await reply.request().headerValue('x-rc-device')) === user.deviceId)
  }
  await page.evaluate(inspect, { status, target: entry.id })
  await open()
  await page.waitForFunction(() => window.deadlineRows()[0]?.cleared, null, { timeout: 32000 })
  await detail.locator('p.muted[role=status]:not(.small)').first().waitFor()
  const [held] = await page.evaluate(() => window.deadlineRows())
  const only = await page.evaluate(() => window.deadlineRows().length === 1)
  await activate(button(detail, '关闭连接详情'))
  await detail.waitFor({ state: 'detached' })
  await open()
  await detail.locator('.connection-detail-state[data-state="online"]').waitFor()
  const records = await page.evaluate(() => window.deadlineRows())
  check(
    'W22-149',
    held.ok &&
      held.aborted &&
      held.cleared &&
      held.caller === 12000 &&
      held.elapsed >= 11500 &&
      held.elapsed < 15500 &&
      only &&
      records.length === 2 &&
      records[1].ok &&
      records[1].cleared &&
      !records[1].aborted &&
      writes.join() === auth + 'login',
    '连接详情实际 GET H079 的调用方期限 ' +
      held.caller +
      ' ms，单次 HTTP 计时 ' +
      held.attempt +
      ' ms。仅浏览器延迟交付，原信号在 ' +
      held.elapsed +
      ' ms 撤销，' +
      (held.fromCaller ? '撤销原因来自调用方。' : '由请求控制器先撤销。') +
      '只取消当次，明确重开后同代次仍在线，无连接写入',
  )
  if (process.env.FE_H079_STRICT_ATTEMPT === '1')
    check(
      'W22-149.attempt',
      records.every((row) => row.attempt === 12000),
      '两次真实 H079 在共享 HTTP 层都记录到 12 秒单次计时器',
    )
}
await pair(() => fixture(false, run))
