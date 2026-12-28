import assert from 'node:assert/strict'
import { api, origin, password, narrow, button, login, fixture, pair, check } from './registry_fixture.mjs'

let single
function permit(req) {
  if (
    !single ||
    req.method() !== 'POST' ||
    req.url() !== single.path ||
    req.headers()['x-rc-device'] !== single.device ||
    req.frame().page() !== single.peer
  )
    return false
  const body = req.postDataJSON()
  if (!body.operationId || !body.connectionEpoch || Object.keys(body).length !== 2) return false
  single = null
  return true
}

// Follow only the 12-second preflight started by this click. A background
// control read may ask for the same operations URL at the same time.
function hold(button, { target, thread, base, targets, path }) {
  const timeout = AbortSignal.timeout,
    any = AbortSignal.any,
    listen = AbortSignal.prototype.addEventListener
  const issued = new WeakSet()
  const gate = Promise.withResolvers()
  const state = (window.preflight = { seq: [], posts: 0 })
  const urls = [targets, base + '/pending', base + '/operations?' + new URLSearchParams({ threadId: thread })]
  let start = false,
    reading = false
  button.addEventListener(
    'click',
    () => {
      start = true
    },
    { capture: true, once: true },
  )
  AbortSignal.timeout = function (ms) {
    const signal = Reflect.apply(timeout, this, arguments)
    if (start && ms === 12000) {
      issued.add(signal)
      start = false
    }
    return signal
  }
  AbortSignal.any = function (signals) {
    const signal = Reflect.apply(any, this, arguments)
    if (signals.some((s) => issued.has(s))) issued.add(signal)
    return signal
  }
  AbortSignal.prototype.addEventListener = function (name, cb, options) {
    if (issued.has(this) && name === 'abort' && options?.once) {
      reading = true
      queueMicrotask(() => (reading = false))
    }
    return Reflect.apply(listen, this, arguments)
  }
  const read = window.fetch
  window.fetch = async function (input, opts) {
    const url = new URL(input, location.href).href
    if (url === path && opts?.method === 'POST') state.posts++
    const index = reading && opts?.method === 'GET' ? urls.indexOf(url) : -1
    const real = await Reflect.apply(read, this, arguments)
    if (index < 0 || !real.ok || real.headers.get('X-RC-Stub') === 'true') return real
    const data = await real.clone().json()
    if (
      index === 0 &&
      data.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online')
    )
      state.seq.push('target')
    if (index === 1 && data.targetId === target && data.complete && data.epoch) {
      state.seq.push('index')
      state.epoch = data.epoch
    }
    if (index === 2 && data.items.length === 0) {
      state.seq.push('empty')
      state.release = gate.resolve
      await gate.promise
      state.delivered = !opts.signal.aborted
    }
    return real
  }
}

async function run(page, writes, activate) {
  const root = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const session = await login(page, 'admin', password, activate)
  const target = (await (await root).json()).items[0].id
  const base = api + 'targets/' + encodeURIComponent(target)
  const peer = await page.context().newPage()
  let errors = 0
  peer.on('pageerror', () => errors++)
  const ready = peer.waitForResponse(api + 'auth/session')
  await peer.goto(origin)
  const same = await (await ready).json()
  assert.ok(same.authenticated && same.deviceId === session.deviceId)
  const open = async (p) => {
    const row = p.locator('.thread-entry').filter({ has: p.getByText('alpha history', { exact: true }) })
    const id = await row.getAttribute('data-thread-id')
    await activate(row.locator('.thread-row'))
    const resume = button(p, '恢复会话')
    await resume.waitFor()
    return { id, resume }
  }
  const { id: other, resume: restore } = await open(peer)
  const { id: thread, resume } = await open(page)
  assert.ok(thread && thread === other)
  const path = base + '/threads/' + encodeURIComponent(thread) + '/resume'
  await resume.evaluate(hold, { target, thread, base, targets: api + 'targets', path })
  await activate(resume)
  await page.waitForFunction(() => !!window.preflight.release, null, { timeout: 6000 })
  assert.ok((await resume.isDisabled()) && writes.length === 1)
  single = { device: session.deviceId, path, peer }
  // An explicit resume need not advance the advertised catalog revision.
  // Wait for the original tab's authorized read (possibly its normal 10 s poll).
  // The original preflight must still be live on release, as checked below.
  const [latest, refreshed] = await Promise.all([
    peer.waitForResponse(path),
    page.waitForResponse(
      async (r) =>
        r.ok() && r.url() === base + '/active-threads' && (await r.json()).loadedIds.includes(thread),
      { timeout: 12000 },
    ),
    activate(restore),
  ])
  const body = latest.request().postDataJSON()
  const result = await latest.json()
  const projection = await refreshed.json()
  assert.ok(
    !single &&
      latest.ok() &&
      projection.targetId === target &&
      projection.epoch === body.connectionEpoch &&
      result.targetId === target &&
      result.threadId === thread &&
      result.operationId === body.operationId &&
      result.state === 'confirmed' &&
      result.action === 'resume',
  )
  const input = page.getByLabel('会话消息输入', { exact: true })
  await input.waitFor({ timeout: 7500 })
  assert.ok(!(await resume.count()))
  const current = await page.evaluate((epoch) => {
    const r = window.preflight
    r.release()
    return r.seq.join(',') === 'target,index,empty' && r.epoch === epoch && !r.posts
  }, body.connectionEpoch)
  const alert = page.locator('.reader-lifecycle [role="alert"]')
  await alert.waitFor()
  check(
    'W21-156',
    current &&
      (await alert.innerText()) === '连接、会话或登录身份已变化。' &&
      (await input.isVisible()) &&
      !(await resume.count()) &&
      errors === 0 &&
      (await page.evaluate(() => window.preflight.delivered && !window.preflight.posts)) &&
      writes.length === 2 &&
      writes.at(-1) === path &&
      !(await page.locator('.reader-lifecycle .receipt-id').count()),
    '同一设备两标签。原页通过 H045 和 H070，H067 已返回空列表。另一标签单次真实恢复后原页已接入同会话，迟交原始列表触发操作资格复查，显示变化并阻止原页派发。未撤销目标权限',
  )
  await peer.close()
}
await pair(() => fixture(narrow, run, permit))
