import assert from 'node:assert/strict'
import { createConnection } from 'node:net'
import { fileURLToPath } from 'node:url'
import { setTimeout as delay } from 'node:timers/promises'
import { api, origin, narrow, password, login, fixture, check, pair } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

export async function step(name) {
  const socket = createConnection({ path: process.env.RC_READER_SOCKET })
  socket.setTimeout(15000, () => socket.destroy(new Error('Reader fixture timeout')))
  socket.write(name + '\n')
  let result = ''
  for await (const block of socket) result += block
  assert.equal(result, 'ok')
}
export async function until(test) {
  const end = performance.now() + 10000
  while (!test()) {
    assert.ok(performance.now() < end)
    await delay(25)
  }
}
function pause() {
  if (!history.state?.codexRcOpenSession) return
  const fetch = window.fetch
  const ready = new Promise((done) => (window.openIdentity = done))
  const verify = new Promise((done) => (window.openPreferences = done))
  window.fetch = function (input, init) {
    const path = new URL(input, location.href).pathname
    if (path === '/api/v2/auth/session') {
      window.waitingForIdentity = true
      return ready.then(() => fetch(input, init))
    }
    const reply = fetch(input, init)
    if (path.endsWith('/preferences') && init.method === 'GET')
      return reply.then(async (value) => {
        await value.clone().arrayBuffer()
        window.waitingForScope = true
        await verify
        return value
      })
    return reply
  }
}
const reader = readerAccess()
async function run(page, writes, activate) {
  await page.addInitScript(pause)
  const requests = new Set()
  page.on('request', (r) => requests.add(r))
  for (const event of ['requestfailed', 'requestfinished']) page.on(event, (r) => requests.delete(r))
  const subscriptions = [],
    reads = []
  page.on('websocket', (ws) =>
    ws.on('framesent', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.subscribe' && f.scope) subscriptions.push(f.scope)
    }),
  )
  page.on('request', (req) => {
    const u = new URL(req.url())
    if (req.method() === 'GET' && u.pathname.startsWith('/api/v2/targets/')) reads.push(u)
  })
  await page.goto(origin)
  const initial = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await initial).json()).items
  const base = api + 'targets/' + encodeURIComponent(target)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const url = reader.select(base, thread)
  const content = page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
  const saved = () => page.evaluate(() => history.state?.codexRcOpenSession)
  async function select() {
    await activate(row.locator('.thread-row'))
    await content.waitFor()
    await page.waitForFunction(() => !!history.state?.codexRcOpenSession?.account)
    const current = await saved()
    assert.ok(
      current.target === target &&
        current.threadId === thread &&
        current.epoch &&
        Number.isSafeInteger(current.revision),
    )
    return current
  }
  const matches = (r, endpoint) =>
    new URL(r.url()).pathname === new URL(endpoint).pathname && r.request().method() === 'GET'
  const wait = (endpoint) => page.waitForResponse((r) => matches(r, endpoint))
  let original = await select()
  for (const name of ['stable', 'revision', 'account']) {
    // Exercise ordinary reload from a settled page, independently of read
    // cancellation during a navigation. No page errors are filtered.
    await page.waitForLoadState('networkidle')
    await until(() => !requests.size)
    await page.reload()
    await page.waitForFunction(() => window.waitingForIdentity)
    assert.ok((await saved()).epoch === original.epoch)
    // A previous document never receives the disconnect. New reads cannot
    // start before the private fixture has changed its pinned connection.
    await step(name)
    reads.length = subscriptions.length = 0
    const paths = [
      api + 'targets',
      ...['active-threads', 'pending', 'preferences'].map((part) => base + '/' + part),
    ]
    const responses = Promise.all(paths.map(wait))
    await page.evaluate(() => window.openIdentity())
    const replies = await responses
    for (const reply of replies)
      assert.ok(reply.ok() && (await reply.request().headerValue('x-rc-device')) === deviceId)
    const [list, active, pending, pref] = await Promise.all(replies.map((r) => r.json()))
    const revision = list.items.find((row) => row.id === target)?.configRevision
    const epoch = active.epoch
    // A reconnect may initially publish an explicitly incomplete, empty
    // H052. Validate its scope now. A complete empty page must still fail.
    const starting = active.loadedComplete === false && active.loadedIds.length === 0
    assert.ok(
      (starting || active.loadedIds.includes(thread)) &&
        active.targetId === target &&
        epoch &&
        epoch !== original.epoch &&
        pref.epoch === epoch &&
        pref.targetId === target &&
        pref.scope &&
        pending.epoch === epoch,
    )
    await page.waitForFunction(() => window.waitingForScope)
    const privateRead = () =>
      reads.some((u) => u.pathname.endsWith('/transcript') || u.pathname.endsWith('/reading'))
    const prior = await saved()
    assert.ok(
      prior?.epoch === original.epoch && prior.threadId === thread && !privateRead() && !subscriptions.length,
    )
    // The held preferences read prevents the queued refresh from finishing.
    // Arm the follow-up before releasing it and require the original live ID.
    const projection = starting ? wait(base + '/active-threads') : null
    const fresh = wait(base + '/threads')
    const details =
      name === 'stable' ? Promise.all([wait(url + '/transcript'), wait(url + '/reading')]) : null
    await page.evaluate(() => window.openPreferences())
    const history = await fresh
    assert.ok(history.ok() && (await history.json()).epoch === epoch)
    if (projection) {
      const response = await projection
      assert.ok(response.ok() && (await response.request().headerValue('x-rc-device')) === deviceId)
      const next = await response.json()
      assert.ok(next.targetId === target && next.epoch === epoch && next.loadedIds.includes(thread))
    }
    const same = pref.scope === original.account
    if (details) {
      const [transcript, reading] = await details
      const row = await transcript.json()
      await content.waitFor()
      await until(() =>
        subscriptions.some((s) => s.epoch === epoch && s.threadId === thread && s.target === target),
      )
      const current = await saved()
      check(
        'W07-077',
        same &&
          revision === original.revision &&
          current.target === target &&
          current.epoch === epoch &&
          current.threadId === thread &&
          current.account === pref.scope &&
          current.revision === revision &&
          transcript.ok() &&
          row.targetId === target &&
          row.threadId === thread &&
          row.epoch === epoch &&
          reading.ok() &&
          new URL(reading.url()).searchParams.get('epoch') === epoch &&
          subscriptions.every((s) => s.epoch === epoch),
        '真实断开并重新连接合成 SSH，账号与配置未变。新 H045/H052/H070 已到，H073 暂缓期间旧定位保留且无正文读取。交付后 H080/H108/H102 和订阅使用新代次',
      )
      original = current
    } else {
      await row.waitFor()
      await page.waitForFunction(() => !history.state?.codexRcOpenSession)
      const idle =
        !(await content.count()) &&
        !privateRead() &&
        !subscriptions.length &&
        (await page.locator('.chat-heading h2').textContent()) === 'Codex RC'
      if (name === 'revision') {
        check(
          'W07-080',
          idle && same && revision === original.revision + 1,
          '只重命名临时目标并重新连接。H045 配置修订递增，H073 原生账户范围不变。清除定位，未读取正文或订阅',
        )
        original = await select()
        assert.ok(original.epoch === epoch && original.revision === revision)
      } else {
        check(
          'W07-079',
          idle && !same && revision === original.revision,
          '同配置重新连接，合成原生账户改变。H073 真实作用域改变，列表可见，旧定位清除，没有打开同号会话',
        )
      }
    }
  }
  assert.ok(!writes.some((url) => url.endsWith('/resume')))
}
if (process.argv[1] === fileURLToPath(import.meta.url)) await pair(() => fixture(narrow, run, reader.permit))
