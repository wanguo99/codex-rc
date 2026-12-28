import assert from 'node:assert/strict'
import { api, origin, password, login, fixture, check, pair } from './registry_fixture.mjs'
import { step, until } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

function install() {
  const watch = (window.changes = { cycle: 0, order: 0, frames: [], timers: [], requests: [] })
  const later = window.setTimeout,
    send = window.fetch,
    open = window.WebSocket
  window.WebSocket = class extends open {
    constructor(...args) {
      super(...args)
      this.addEventListener('message', (event) => {
        const frame = JSON.parse(event.data)
        if (frame.type === 'targets.changed')
          watch.frames.push({ targets: frame.targets, cycle: watch.cycle, order: ++watch.order })
      })
    }
  }
  window.setTimeout = function (fn, ms, ...args) {
    if (ms !== 250 || !watch.cycle) return later.call(this, fn, ms, ...args)
    const item = { cycle: watch.cycle, order: ++watch.order }
    watch.timers.push(item)
    return later.call(
      this,
      () => {
        item.fired = ++watch.order
        fn(...args)
      },
      ms,
    )
  }
  window.fetch = function (input, init) {
    const path = new URL(input, location.href).pathname
    const cycle = watch.cycle
    const answer = send(input, init)
    if (!cycle || init.method !== 'GET' || !path.startsWith('/api/v2/targets')) return answer
    const entry = { cycle, path, order: ++watch.order }
    watch.requests.push(entry)
    if ((cycle === 2 && path === '/api/v2/targets') || (cycle === 3 && path.endsWith('/preferences')))
      return answer.then(async (reply) => {
        await reply.clone().arrayBuffer()
        if (!entry.held && !window.resumeRead) {
          entry.held = reply.ok
          await new Promise((done) => {
            window.resumeRead = done
          })
        }
        return reply
      })
    return answer
  }
}
const reader = readerAccess()
async function run(page, writes, activate) {
  await page.addInitScript(install)
  const subscriptions = []
  page.on('websocket', (ws) =>
    ws.on('framesent', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.subscribe') subscriptions.push(f.scope)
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
  const saved = () => page.evaluate(() => history.state?.codexRcOpenSession)
  await activate(row.locator('.thread-row'))
  await content.waitFor()
  await page.waitForFunction(() => !!history.state?.codexRcOpenSession?.account)
  const old = await saved()
  const input = page.locator('.composer textarea')
  const draft = '只保留合成旧草稿'
  await input.fill(draft)
  await page.waitForLoadState('networkidle')
  const wait = (endpoint) =>
    page.waitForResponse(
      (r) => new URL(r.url()).pathname === new URL(endpoint).pathname && r.request().method() === 'GET',
    )
  const survey = () => page.evaluate(() => window.changes)
  const prior = (await survey()).frames.at(-1).targets[target]
  assert.ok(prior.epoch === old.epoch)
  async function begin(n, name) {
    await page.evaluate((cycle) => (window.changes.cycle = cycle), n)
    await step(name)
  }
  async function finish() {
    await page.evaluate(() => {
      window.resumeRead()
      window.resumeRead = null
      window.changes.cycle = 0
    })
  }
  const pending = wait(base + '/pending')
  await begin(1, 'pending')
  const refreshed = await pending
  const p = await refreshed.json()
  const marker = row.locator('.quick-key')
  await marker.waitFor()
  const touch = await survey()
  const changed = touch.frames.find(
    (f) =>
      f.cycle === 1 &&
      f.targets[target]?.revision > prior.revision &&
      f.targets[target].epoch === prior.epoch,
  )
  const index = touch.requests.find((r) => r.cycle === 1 && r.path.endsWith('/pending'))
  check(
    'W22-096',
    changed &&
      index &&
      index.order > changed.order &&
      p.epoch === prior.epoch &&
      p.items.length === 1 &&
      p.items[0].threadId === thread &&
      p.targetId === target &&
      (await marker.isVisible()) &&
      refreshed.ok() &&
      (await refreshed.request().headerValue('x-rc-device')) === deviceId &&
      !touch.requests.some((r) => r.cycle === 1 && r.path === '/api/v2/targets' && r.order < index.order),
    '同代次原生问题到达，E04 修订递增后按原设备单独 H070 成功，未等待整批 H045',
  )
  subscriptions.length = 0
  const offline = wait(api + 'targets')
  await begin(2, 'offline')
  const disconnected = await offline
  const list = await disconnected.json()
  await page.waitForFunction(() => !!window.resumeRead)
  const parked = await saved()
  const gone = await survey()
  const absent = gone.frames.find((f) => f.cycle === 2 && !Object.keys(f.targets).length)
  const delayed = (cycle, watch, frame) => {
    const read = watch.requests.find((r) => r.cycle === cycle && r.path === '/api/v2/targets')
    return (
      read &&
      watch.timers.some((t) => t.cycle === cycle && t.order > frame.order && t.fired + 1 === read.order)
    )
  }
  check(
    'W22-097',
    absent && delayed(2, gone, absent) && disconnected.ok() && list.items.some((r) => r.id === target),
    '真实断开后 E04 目标数从一变零，观察原生 250ms 排程实际触发 H045，仍有该可管理目标',
  )
  check(
    'W22-091',
    absent &&
      !(await row.count()) &&
      !(await content.count()) &&
      subscriptions.some((s) => !s) &&
      gone.requests.some((r) => r.cycle === 2 && r.held),
    '断开 E04 已移除含待办标记的旧就绪行、正文和订阅，离线 H045 真实响应仍暂缓。未单独预置错误行',
  )
  const history =
    parked?.epoch === old.epoch &&
    parked.target === target &&
    parked.threadId === thread &&
    parked.account === old.account
  await finish()
  await page.waitForLoadState('networkidle')
  const paths = [api + 'targets', base + '/active-threads', base + '/pending', base + '/preferences']
  const replies = Promise.all(paths.map(wait))
  await begin(3, 'online')
  const all = await replies
  const [targets, active, again, prefs] = await Promise.all(all.map((r) => r.json()))
  await page.waitForFunction(() => !!window.resumeRead)
  const next = await survey()
  const epoch = active.epoch
  const back = next.frames.find((f) => f.cycle === 3 && f.targets[target]?.epoch === epoch)
  check(
    'W22-098',
    back &&
      delayed(3, next, back) &&
      epoch !== old.epoch &&
      all.every((r) => r.ok()) &&
      targets.items.some((r) => r.id === target) &&
      again.epoch === epoch &&
      !again.items.length &&
      prefs.epoch === epoch,
    '重新连接新增在线目标，E04 的新代次触发原生 250ms 排程并真实重读 H045、H052、H070、H073',
  )
  const idle =
    (await saved())?.epoch === old.epoch &&
    !(await content.count()) &&
    !subscriptions.some(Boolean) &&
    !next.requests.some((r) => r.cycle === 3 && r.path.endsWith('/transcript'))
  const transcript = wait(url + '/transcript')
  await finish()
  const latest = await (await transcript).json()
  await content.waitFor()
  await until(() =>
    subscriptions.some((s) => s?.epoch === epoch && s.threadId === thread && s.target === target),
  )
  const selected = await saved()
  check(
    'W07-083',
    history &&
      idle &&
      prefs.scope === old.account &&
      selected.epoch === epoch &&
      selected.threadId === thread &&
      selected.target === target &&
      latest.epoch === epoch &&
      latest.threadId === thread,
    '挂载中断开暂存唯一选中定位，复连 H073 未交付前不取正文。原生账户一致，按新代次重新核对并打开原会话',
  )
  const restore = page.getByRole('button', { name: '恢复上次草稿', exact: true })
  await restore.waitFor()
  assert.equal(await input.inputValue(), '')
  const verify = wait(base + '/preferences')
  await activate(restore)
  const current = await (await verify).json()
  await page.waitForFunction((text) => document.querySelector('.composer textarea')?.value === text, draft)
  check(
    'W22-093',
    current.scope === old.account &&
      current.epoch === epoch &&
      !(await restore.count()) &&
      !writes.some((url) => url.endsWith('/resume')),
    '目标离线仍可管理，换代不自动填入。显式恢复后 H073 再核同账号、新代次，草稿原文恢复且操作消失',
  )
}
await pair(() => fixture(false, run, reader.permit))
