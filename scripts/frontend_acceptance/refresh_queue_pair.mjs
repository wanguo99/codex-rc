// Preserve the actual clock, authenticated handshake, first E04 and foreground pong.
// Later E04 copies vary only the revision of one authorized target.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const access = readerAccess()
function monitor(endpoint) {
  const q = (window.refreshQueue = {
    starts: [],
    ends: [],
    sockets: 0,
    overlap: false,
    hidden: 0,
    updates: 0,
  })
  const first = new Promise((resolve) => (q.release = resolve))
  const request = window.fetch.bind(window)
  // The independent ten-second poll has its own coverage. It would issue a
  // separate H045 in the middle of the second event-only observation window.
  const every = window.setInterval.bind(window)
  window.setInterval = (fn, ms, ...args) => every(ms === 10000 ? () => {} : fn, ms, ...args)
  const now = () => performance.now()
  window.fetch = async function (path, opts) {
    const url = new URL(path, location.href).href
    // Selection also reads limits and then their pending index. Both can
    // finish after the editor is enabled, independently of any E04.
    if (url.startsWith(endpoint)) q.lastRequest = now()
    if (document.hidden && (url === endpoint || /\/(active-threads|threads|pending)(\?|$)/.test(url)))
      q.hidden++
    if (url !== endpoint) return request(path, opts)
    q.overlap ||= q.starts.length !== q.ends.length
    q.starts.push(now())
    const result = await request(path, opts)
    if (!result.ok) return result
    if (q.starts.length === 1) {
      q.held = now()
      await first
    }
    q.ends.push(now())
    return result
  }
  q.visibility = (hidden) => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: hidden })
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: hidden ? 'hidden' : 'visible',
    })
    document.dispatchEvent(new Event('visibilitychange'))
  }
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(W, args) {
      const stream = new W(...args)
      if (!Array.isArray(args[1]) || !args[1].includes('codex-rc-v2')) return stream
      q.sockets++
      stream.addEventListener('message', (event) => {
        const value = JSON.parse(event.data)
        if (!event.isTrusted || value.schemaVersion !== 2) return
        if (value.type === 'workbench.pong' && q.waiting) {
          event.stopImmediatePropagation()
          q.pong = () => {
            q.resume = now()
            q.waiting = false
            stream.onmessage(event)
          }
        }
        if (value.type !== 'targets.changed') return
        event.stopImmediatePropagation()
        if (q.initial) return
        q.initial = value.targets
        q.begin = () => {
          q.delivery = now()
          stream.onmessage(event)
        }
        q.emit = (id) => {
          q.updates++
          const copy = JSON.parse(event.data)
          copy.targets[id].revision += q.updates
          q.event = now()
          stream.onmessage(new MessageEvent('message', { data: JSON.stringify(copy) }))
        }
      })
      return stream
    },
  })
}
async function run(page, writes, activate) {
  const endpoint = api + 'targets'
  const responses = []
  page.on('response', (r) => {
    if (r.ok() && r.url().startsWith(endpoint)) responses.push(r)
  })
  await page.addInitScript(monitor, endpoint)
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const wait = (fn, arg) => page.waitForFunction(fn, arg, { timeout: 15000 })
  const inspect = () =>
    page.evaluate(() => {
      const { starts, ends, sockets, overlap, hidden, updates, event, resume } = window.refreshQueue
      return { starts, ends, sockets, overlap, hidden, updates, event, resume }
    })
  await wait(() => window.refreshQueue.held && window.refreshQueue.initial)
  let targets
  const n = narrow ? 1 : 5
  const versions = await page.evaluate(() => window.refreshQueue.initial)
  const base = (id) => endpoint + '/' + encodeURIComponent(id)
  const active = (id) => base(id) + '/active-threads'
  const pending = (id) => base(id) + '/pending'
  const firstRead = async () => {
    for (const t of targets) {
      const pages = [active(t.id), pending(t.id)].map((url) => responses.find((r) => r.url() === url))
      if (pages.some((p) => !p)) return false
      for (const response of pages) {
        const body = await response.json()
        if (body.targetId !== t.id || body.epoch !== versions[t.id]?.epoch) return false
      }
    }
    return true
  }
  await page.evaluate(() => window.refreshQueue.begin())
  await page.waitForTimeout(430)
  await page.evaluate(() => window.refreshQueue.release())
  targets = (await responses.find((r) => r.url() === endpoint).json()).items
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  for (let i = 0; i < 120 && !(await firstRead()); i++) await page.waitForTimeout(50)
  await page.waitForTimeout(520)
  const initial = await inspect()
  check(
    'W22-089',
    n === targets.length &&
      Object.keys(versions).length === n &&
      (await firstRead()) &&
      initial.starts.length === 1 &&
      initial.ends.length === 1 &&
      initial.sockets === 1 &&
      !initial.overlap,
    '首个 H045 成功后暂缓交付，实际首帧 E04 在首读期间到达。释放后各目标的活跃目录和待办代次一致。只发起一次 H045',
  )
  const id = targets.find((t) => t.label === 'alpha').id
  const before = writes.length
  await page.evaluate((key) => {
    const q = window.refreshQueue
    q.visibility(true)
    for (let i = 0; i < 3; i++) q.emit(key)
  }, id)
  await page.waitForTimeout(430)
  const deferred = await inspect()
  await page.evaluate(() => {
    const q = window.refreshQueue
    q.waiting = true
    q.visibility(false)
  })
  await wait(() => !!window.refreshQueue.pong)
  await page.waitForTimeout(320)
  const held = await inspect()
  await page.evaluate(() => window.refreshQueue.pong())
  await wait(() => window.refreshQueue.ends.length >= 2)
  await page.waitForTimeout(460)
  const awake = await inspect()
  check(
    'W22-108',
    deferred.hidden === 0 &&
      deferred.updates === 3 &&
      held.starts.length === 1 &&
      awake.starts.length === 2 &&
      awake.starts[1] >= awake.resume + 225 &&
      !awake.overlap &&
      writes.length === before,
    '隐藏时连续交付三次受控修订，无目录读取。恢复可见后暂缓真实 pong，释放后只补一次 H045。列表未选会话，没有业务提交',
  )
  const emit = () => page.evaluate((key) => window.refreshQueue.emit(key), id)
  await emit()
  await page.waitForTimeout(430)
  await emit()
  await page.waitForTimeout(300)
  await emit()
  const gap = Math.max(6000, n * 1500)
  const due = awake.starts[1] + gap
  await wait(() => window.refreshQueue.ends.length >= 3)
  const burst = await inspect()
  // A late revision alone must still wait for the debounce floor.
  await wait((t) => performance.now() >= t, burst.starts[2] + gap + 150)
  await emit()
  await wait(() => window.refreshQueue.ends.length >= 4)
  await page.waitForTimeout(420)
  const settled = await inspect()
  const queries = responses.filter((r) => r.url() === endpoint)
  check(
    'W22-110',
    burst.starts.length === 3 &&
      burst.starts[2] >= due - 60 &&
      burst.starts[2] <= due + 1450 &&
      settled.starts.length === 4 &&
      settled.starts[3] - settled.event >= 225 &&
      settled.starts[3] - settled.event <= 1250 &&
      !settled.overlap &&
      settled.sockets === 1 &&
      queries.length === 4 &&
      settled.updates === 7 &&
      queries.every(
        (r) => r.request().method() === 'GET' && r.request().headers()['x-rc-device'] === deviceId,
      ) &&
      writes.length === before,
    narrow
      ? '单目标受控修订合并。按上次 H045 开始后六秒合并一次，空闲后单次修订仍有 250 毫秒下限。无并发或业务提交'
      : '五个真实隔离目标的连续修订合并。按上次 H045 开始后 7.5 秒合并一次，空闲后单次修订仍有 250 毫秒下限。无并发或业务提交',
  )
  access.select(base(id), await row.getAttribute('data-thread-id'))
  await activate(row.locator('.thread-row'))
  await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
  const input = page.getByLabel('会话消息输入', { exact: true })
  const send = page.locator('.composer button.send')
  const note = 'unsent queue fixture'
  await input.fill(note)
  await page.locator('.composer button.send:enabled').waitFor()

  await wait(() => performance.now() - window.refreshQueue.lastRequest > 780)
  const activeBefore = await inspect()
  await page.evaluate(() => {
    const q = window.refreshQueue
    q.pong = undefined
    q.visibility(true)
  })
  await page.waitForTimeout(380)
  await page.evaluate((key) => window.refreshQueue.emit(key), id)
  await page.waitForTimeout(350)
  await page.evaluate(() => {
    const q = window.refreshQueue
    q.waiting = true
    q.visibility(false)
  })
  await wait(() => !!window.refreshQueue.pong)
  const disabled = await send.isDisabled()
  const paused = await inspect()
  await page.evaluate(() => window.refreshQueue.pong())
  await page.locator('.composer button.send:enabled').waitFor()
  await page.waitForTimeout(560)
  check(
    'W22-108.draft',
    disabled &&
      paused.hidden === 0 &&
      paused.starts.length === activeBefore.starts.length &&
      (await input.inputValue()) === note &&
      !writes.some((u) => u.endsWith('/messages')),
    '已选会话另行验证。真实前台探测答复未交付时不能提交。重新授权读取后保留原草稿，没有派发消息',
  )
}
await pair(() => fixture(narrow, run, access.permit))
