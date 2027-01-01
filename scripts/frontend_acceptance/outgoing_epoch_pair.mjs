import assert from 'node:assert/strict'
import { api, origin, password, login, fixture, check, pair } from './registry_fixture.mjs'
import { step } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

// Only a previous, authenticated E04 from this same browser socket can
// be replayed. Nothing is ever sent to a target through this test hook.
function install() {
  const send = window.fetch,
    open = window.WebSocket
  const audit = (window.outgoingAudit = { failures: 0, replays: 0, writes: 0 })
  let channel, first, empty
  window.WebSocket = class extends open {
    constructor(...args) {
      super(...args)
      channel = this
      this.addEventListener('message', (e) => {
        if (!e.isTrusted) return
        const f = JSON.parse(e.data)
        if (f.type !== 'targets.changed') return
        const versions = Object.values(f.targets)
        if (versions.length === 1) first ??= e.data
        else if (!versions.length) empty ??= e.data
        audit.revision = versions[0]?.revision
        audit.epoch = versions[0]?.epoch
      })
    }
  }
  window.replayVersion = function (gap) {
    if (!first || !empty || channel.readyState !== 1) throw new Error('Missing prior envelope')
    channel.dispatchEvent(new MessageEvent('message', { data: gap ? empty : first }))
    audit.replays++
  }
  // Exercise an explicitly failed browser preflight. No message operation
  // reaches even the isolated server. All subsequent GETs remain genuine.
  window.fetch = function (input, init) {
    const path = new URL(input, location.href).pathname
    if (path.endsWith('/messages')) {
      audit.writes++
      throw new Error('Dispatch was not expected')
    }
    const answer = send(input, init)
    if (audit.fail && init.method === 'GET' && path.endsWith('/control')) {
      audit.fail = false
      return answer.then(async (r) => {
        await r.clone().arrayBuffer()
        if (!r.ok) throw new Error('Control read unavailable')
        audit.failures++
        return new Response(JSON.stringify({ detail: '受控首读拒绝' }), {
          status: 400,
          headers: { 'Content-Type': 'application/json' },
        })
      })
    }
    return answer
  }
}

const reader = readerAccess()
async function run(page, writes, activate) {
  await page.addInitScript(install)
  const subscriptions = []
  page.on('websocket', (ws) =>
    ws.on('framesent', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'transcript.subscribe') subscriptions.push(frame.scope)
    }),
  )
  await page.goto(origin)
  const initial = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await initial).json()).items
  const base = api + 'targets/' + encodeURIComponent(target)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const url = reader.select(base, thread)
  const content = page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
  await activate(row.locator('.thread-row'))
  await content.waitFor()
  await page.waitForFunction(() => !!history.state?.codexRcOpenSession?.account)
  const selected = () => page.evaluate(() => history.state.codexRcOpenSession)
  const old = await selected()
  const input = page.getByLabel('会话消息输入', { exact: true })
  const text = '仅在浏览器内的预检失败项'
  const failed = page
    .locator('.chat .message.user')
    .filter({ hasText: text })
    .locator('[role="status"][aria-label="发送失败"]')
  const wait = (endpoint) =>
    page.waitForResponse(
      (r) => r.request().method() === 'GET' && new URL(r.url()).pathname === new URL(endpoint).pathname,
    )
  const state = () => page.evaluate(() => window.outgoingAudit)
  const idle = async () => {
    await page.waitForLoadState('networkidle')
    await page.waitForFunction(() => document.querySelector('.attach-button:enabled') !== null)
  }
  async function rejectPreview(n) {
    await idle()
    await input.fill(text)
    await page.evaluate(() => (window.outgoingAudit.fail = true))
    const control = wait(url + '/control')
    await activate(page.locator('button.send:enabled'))
    assert.ok((await control).ok())
    await failed.waitFor()
    await idle()
    const audit = await state()
    assert.ok(audit.failures === n && !audit.writes && (await input.inputValue()) === '')
  }
  async function restore(name) {
    const views = Promise.all(
      [api + 'targets', base + '/active-threads', url + '/transcript', url + '/control'].map(wait),
    )
    await step(name)
    const replies = await views
    for (const r of replies) assert.ok(r.ok() && (await r.request().headerValue('x-rc-device')) === deviceId)
    const [list, active, body, control] = await Promise.all(replies.map((r) => r.json()))
    await content.waitFor()
    await idle()
    const current = await selected()
    assert.ok(
      list.items.some((r) => r.id === target) &&
        current.target === target &&
        current.threadId === thread &&
        current.account === old.account &&
        current.revision === old.revision &&
        current.epoch === active.epoch &&
        active.epoch === body.epoch &&
        control.epoch === body.epoch &&
        body.threadId === thread,
    )
    return current.epoch
  }
  async function reconnect() {
    const offline = wait(api + 'targets')
    await step('offline')
    assert.ok((await offline).ok())
    await content.waitFor({ state: 'detached' })
    await row.waitFor({ state: 'detached' })
    await page.waitForLoadState('networkidle')
    return restore('online')
  }
  await idle()
  const active = await reconnect()
  assert.notEqual(active, old.epoch)
  await rejectPreview(1)
  async function revisit(gap) {
    const before = await state()
    assert.ok(before.epoch === active)
    subscriptions.length = 0
    await page.evaluate((gap) => window.replayVersion(gap), gap)
    await content.waitFor({ state: 'detached' })
    const epoch = await restore(gap ? 'gap' : 'prior')
    const after = await state()
    assert.ok(epoch === active && after.epoch === active && after.revision > before.revision)
    assert.ok(subscriptions.some((s) => !s) && subscriptions.at(-1)?.epoch === active)
  }
  await revisit(true)
  await failed.waitFor()
  check(
    'W22-092.gap',
    (await failed.count()) === 1 && (await state()).failures === 1,
    '浏览器仅拒绝真实 H086 的预检交付，无消息派发。回放本连接先前的空 E04，再由真 E04、H045/H052/H108 恢复同一代次，失败项保留一次',
  )
  await revisit(false)
  check(
    'W22-092.prior',
    !(await failed.count()) &&
      !(await page.getByText(text, { exact: true }).count()) &&
      (await state()).replays === 2,
    '对照回放同目标旧代次 E04，真实服务仍为原代次，再读回同会话后失败项已清。排除仅因视图代次变化而隐藏',
  )
  await rejectPreview(2)
  const latest = await reconnect()
  const audit = await state()
  check(
    'W22-092',
    latest !== active &&
      latest !== old.epoch &&
      !(await failed.count()) &&
      !(await page.getByText(text, { exact: true }).count()) &&
      !audit.writes &&
      audit.failures === 2 &&
      !writes.some((u) => u.endsWith('/messages')),
    '第二个受控预检失败项经真实断开、重连和 E04 换代后清除，重新核对同号会话，无消息发送或重放',
  )
}
await pair(() => fixture(false, run, reader.permit))
