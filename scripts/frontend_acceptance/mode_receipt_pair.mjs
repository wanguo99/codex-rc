import assert from 'node:assert/strict'
import { api, mode, origin, password, login, fixture, check, pair } from './registry_fixture.mjs'
import { step, until } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

function install(supplement) {
  const open = window.WebSocket,
    send = window.fetch
  let ready
  const snapshot = new Promise((done) => (ready = done))
  const held = new Promise((done) => (window.release = done))
  const audit = (window.modeAudit = { operations: 0, control: 0 })
  window.WebSocket = class extends open {
    constructor(...args) {
      super(...args)
      this.addEventListener('message', (event) => {
        const f = JSON.parse(event.data)
        if (f.type === 'targets.changed') requestAnimationFrame(() => ready(f.targets))
        if (f.type !== 'transcript.live' || !event.isTrusted) return
        if (f.reset) audit.reset = true
        if (!audit.active) return
        if (f.collaboration?.mode === 'plan') audit.native = true
        // Rust has no collaboration field. Add only the optional prompt to
        // its own real body delta, preserving all scope and stream fields.
        if (supplement && !audit.added && !f.reset && f.turns.length && !Object.hasOwn(f, 'collaboration')) {
          audit.added = true
          event.stopImmediatePropagation()
          f.collaboration = { mode: 'plan', revision: null }
          this.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(f) }))
        }
      })
    }
  }
  window.fetch = async function (input, init) {
    const path = new URL(input, location.href).pathname
    const answer = send(input, init)
    if (init.method !== 'GET') return answer
    if (path === '/api/v2/targets' && !audit.list) {
      audit.list = true
      const r = await answer
      const { items } = await r.clone().json()
      if (!(await snapshot)[items[0].id]?.epoch) throw new Error('Missing enrolled target')
      return r
    }
    if (path.endsWith('/operations')) audit.operations++
    if (path.endsWith('/control') && ++audit.control === 1) {
      const r = await answer
      const data = await r.clone().json()
      audit.held = r.ok && !data.thread?.collaborationMode
      await held
      return r
    }
    return answer
  }
}

const reader = readerAccess()
async function run(page, writes, activate) {
  const rust = mode === 'rust'
  const requests = new Set()
  page.on('request', (r) => requests.add(r))
  for (const event of ['requestfailed', 'requestfinished']) page.on(event, (r) => requests.delete(r))
  await page.goto(origin)
  const initial = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await initial).json()).items
  const base = api + 'targets/' + encodeURIComponent(target)
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const thread = await row('current').getAttribute('data-thread-id')
  const other = await row('history').getAttribute('data-thread-id')
  assert.ok(thread && other && other !== thread)
  const url = reader.select(base, thread)
  await activate(row('current').locator('.thread-row'))
  await page.waitForFunction(() => !!history.state?.codexRcOpenSession?.account)
  const text = (suffix) =>
    page.locator('.chat .transcript').getByText('alpha paired message' + suffix, { exact: true })
  await text('').waitFor()
  await page.waitForLoadState('networkidle')
  await until(() => !requests.size)
  // A locator without an epoch does not start the automatic background
  // poller. This isolates the exact-ID reads caused by forced control refresh.
  const [wanted, ignored] = await page.evaluate(
    ({ target, thread, other }) => {
      const [namespace, device, principal, workspace] = JSON.parse(history.state.codexRcOpenSession.owner)
      if (namespace !== 'central' || !device || !principal || !workspace) throw new Error('Unexpected owner')
      const key = 'codex-rc.unified.operations.' + JSON.stringify([namespace, principal, workspace, device])
      if (sessionStorage.getItem(key)) throw new Error('Expected a fresh temporary profile')
      const entries = [thread, other].map((threadId) => ({
        target,
        threadId,
        id: crypto.randomUUID(),
        action: 'message',
      }))
      sessionStorage.setItem(key, JSON.stringify(entries))
      return entries.map((e) => e.id)
    },
    { target, thread, other },
  )
  const reads = []
  page.on('request', (r) => {
    if (r.method() === 'GET' && r.url().startsWith(api + 'targets')) reads.push(r.url())
  })
  const exact = () => reads.filter((s) => s.includes('/operations/'))
  await page.addInitScript(install, rust)
  await page.reload()
  await page.waitForFunction(
    () => window.modeAudit.held && window.modeAudit.reset && window.modeAudit.operations === 1,
  )
  await text('').waitFor()
  await page.evaluate(() => (window.modeAudit.active = true))
  await step('mode')
  if (!rust) await page.waitForFunction(() => window.modeAudit.native)
  await step('text')
  await text(' live').waitFor()
  const status = await page.evaluate(() => window.modeAudit)
  assert.ok(
    status.control === 1 &&
      status.operations === 1 &&
      !exact().length &&
      (rust ? status.added && !status.native : status.native && !status.added),
  )
  const operations = base + '/operations?' + new URLSearchParams({ threadId: thread })
  const control = url + '/control'
  const receipt = base + '/operations/' + wanted
  const paths = [api + 'targets', operations, control, receipt]
  const reread = Promise.all(
    paths.map((path) => page.waitForResponse((r) => r.request().method() === 'GET' && r.url() === path)),
  )
  await page.evaluate(() => window.release())
  const replies = await reread
  const [list, recent, value, missing] = await Promise.all(replies.map((r) => r.json()))
  await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
  const again = await page.evaluate(() => window.modeAudit)
  const retained = await page.evaluate(
    ([wanted, ignored]) => {
      const key = Object.keys(sessionStorage).find((k) => k.startsWith('codex-rc.unified.operations.'))
      const data = JSON.parse(sessionStorage.getItem(key))
      return data.length === 2 && data.some((r) => r.id === wanted) && data.some((r) => r.id === ignored)
    },
    [wanted, ignored],
  )
  for (const r of replies) assert.equal(await r.request().headerValue('x-rc-device'), deviceId)
  const safe =
    retained &&
    replies.slice(0, 3).every((r) => r.ok()) &&
    value.targetId === target &&
    !!value.epoch &&
    list.items.some((i) => i.id === target) &&
    recent.items.length === 0 &&
    value.thread.id === thread &&
    exact().length === 1 &&
    exact()[0] === receipt &&
    again.control === 2 &&
    again.operations === 2 &&
    replies[3].status() === 404 &&
    !missing.state &&
    !writes.some((u) => u.endsWith('/messages'))
  if (rust)
    check(
      'W22-111.hint.blocked',
      safe && !value.thread.collaborationMode,
      'Rust 真 E05 无模式字段，仅在浏览器给当前正文帧加提示以验读取链。真实 H045/H067/H086 后仅按当前未决号 H068，404 保留两个定位，不验证原生提示',
    )
  else
    check(
      'W22-111.pending',
      safe && value.thread.collaborationMode === 'plan',
      '两个会话各预置一个无代次本地定位。真实 E05 模式提示触发 H045/H067/H086 后，仅对当前未决号 H068。404 不冒充已确认，两条定位均在',
    )
}
await pair(() => fixture(false, run, reader.permit))
