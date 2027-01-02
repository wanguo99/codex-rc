import assert from 'node:assert/strict'
import { api, mode, button, origin, password, login, fixture, check, pair } from './registry_fixture.mjs'
import { step, until } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

function install() {
  const monitor = (window.recoveryAudit = {
    cycle: 0,
    opened: 0,
    closed: 0,
    order: 0,
    timers: [],
    entries: [],
    reads: [],
    polls: 0,
    slow: false,
  })
  const open = window.WebSocket,
    send = window.fetch,
    later = window.setTimeout,
    repeat = window.setInterval
  let channel,
    first,
    testing = false,
    expectEntry = false
  window.WebSocket = class extends open {
    constructor(...args) {
      super(...args)
      channel = this
      this.addEventListener('message', (event) => {
        const frame = JSON.parse(event.data)
        if (channel === this && frame.type === 'targets.changed' && first !== this) {
          first = this
          monitor.opened++
          if (monitor.cycle === 1) monitor.restored = ++monitor.order
        }
      })
      this.addEventListener('close', () => {
        monitor.closed++
        if (monitor.cycle === 1) monitor.lost = ++monitor.order
      })
    }
  }
  window.disconnectForTest = () => {
    if (!channel || channel.readyState !== 1) throw new Error('Missing event channel')
    monitor.cycle++
    channel.close()
  }
  window.setTimeout = function (fn, ms, ...args) {
    if (monitor.cycle === 1 && monitor.closed === 1 && monitor.opened === 1 && ms === 250)
      monitor.timers.push(ms)
    if (ms === 2500 && expectEntry) {
      expectEntry = false
      return later.call(
        this,
        () => {
          testing = true
          try {
            fn(...args)
          } finally {
            testing = false
          }
        },
        ms,
      )
    }
    if (testing && ms === 2000) monitor.deferred = true
    return later.call(this, fn, ms, ...args)
  }
  window.setInterval = function (fn, ms, ...args) {
    if (ms !== 10000) return repeat.call(this, fn, ms, ...args)
    return repeat.call(
      this,
      () => {
        monitor.polls++
        fn(...args)
      },
      ms,
    )
  }
  window.fetch = function (input, init) {
    const path = new URL(input, location.href).pathname
    const cycle = monitor.cycle
    const answer = send(input, init)
    if (!cycle && !monitor.prepare) return answer
    if (path === '/api/v2/targets' && monitor.prepare && !monitor.slow) {
      monitor.slow = true
      monitor.started = ++monitor.order
      return answer.then(async (reply) => {
        await reply.clone().arrayBuffer()
        monitor.held = reply.ok
        await new Promise((done) => {
          if (init.signal.aborted) done()
          else init.signal.addEventListener('abort', done, { once: true })
        })
        monitor.cancelled = ++monitor.order
        return reply
      })
    }
    if (path === '/api/v2/auth/session')
      return answer.then((r) => {
        if (r.ok && cycle === 1) monitor.verified = ++monitor.order
        return r
      })
    if (path === location.pathname && init?.credentials === 'omit')
      return answer.then(async (reply) => {
        const src = document.querySelector('script[type=module][src]').getAttribute('src')
        const data = await reply.clone().text()
        const valid =
          reply.ok &&
          init.cache === 'no-store' &&
          init.referrerPolicy === 'no-referrer' &&
          init.redirect === 'error' &&
          data.includes(src)
        monitor.entries.push({ cycle, valid })
        if (cycle !== 1 || !valid) return reply
        // Change only the in-memory comparison fingerprint. No build is installed
        // or requested. A draft must prevent the idle reload.
        expectEntry = true
        return new Response(data.replace(src, '/assets/index-controlled.js'), {
          headers: { 'content-type': 'text/html' },
        })
      })
    if (path === '/api/v2/appearance')
      return answer.then(async (reply) => {
        const data = await reply.clone().json()
        const failed = cycle === 2 && !monitor.rejected
        monitor.reads.push({
          cycle,
          ok: reply.ok,
          revision: data.revision,
          muted: data.settings?.mutedSessions.length,
          polls: monitor.polls,
          failed,
        })
        if (!failed) return reply
        monitor.rejected = true
        return Response.json({ detail: 'Synthetic delivery failure' }, { status: 400 })
      })
    return answer
  }
}
const reader = readerAccess()
async function run(page, writes, activate) {
  const sessions = [],
    channels = [],
    shell = []
  page.on('request', (req) => {
    if (new URL(req.url()).pathname === '/') shell.push(req)
  })
  page.on('response', (res) => {
    if (res.url() === api + 'appearance') sessions.push(res)
  })
  page.on('websocket', (ws) => {
    const stream = { scopes: [], frames: [] }
    channels.push(stream)
    ws.on('framesent', ({ payload }) => {
      const v = JSON.parse(payload)
      if (v.type === 'transcript.subscribe') stream.scopes.push(v)
    })
    ws.on('framereceived', ({ payload }) => {
      const v = JSON.parse(payload)
      if (v.type === 'transcript.live') stream.frames.push(v)
    })
  })
  await page.addInitScript(install)
  await page.goto(origin)
  const list = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await list).json()).items
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const root = api + 'targets/' + encodeURIComponent(target)
  reader.select(root, thread)
  await activate(row.locator('.thread-row'))
  const draft = page.locator('.composer textarea')
  const send = page.locator('.composer button.send')
  const bell = row.locator('.bell')
  await draft.fill('保留的合成草稿')
  await draft.blur()
  await page.locator('.composer button.send:enabled').waitFor()
  await page.waitForLoadState('networkidle')
  const panel = await page.locator('.workspace').elementHandle()
  const get = () => page.evaluate(() => window.recoveryAudit)
  const orig = await page.evaluate(() => history.state.codexRcOpenSession)
  const first = (i) =>
    channels[i]?.frames.some(
      (f) =>
        f.targetId === target &&
        f.threadId === thread &&
        f.epoch === orig.epoch &&
        f.reset &&
        f.subscription === channels[i]?.scopes.at(-1)?.subscription,
    )
  await until(() => first(0))
  const disconnect = async (i) => {
    await page.evaluate(() => window.disconnectForTest())
    await page.waitForFunction((i) => window.recoveryAudit.closed === i, i)
    await step(i === 1 ? 'mute' : 'unmute')
  }
  await page.evaluate(() => (window.recoveryAudit.prepare = true))
  const search = page.locator('input[aria-label="搜索会话"]')
  if (!(await search.isVisible())) await activate(button(page, '搜索会话'))
  await search.fill('alpha')
  await search.blur()
  await page.waitForFunction(() => window.recoveryAudit.held)
  await disconnect(1)
  await page.getByText('正在恢复连接…', { exact: true }).waitFor()
  await page.waitForFunction(() => window.recoveryAudit.held)
  const stopped = await get()
  check(
    'W22-099',
    stopped.opened === 1 &&
      stopped.closed === 1 &&
      stopped.started < stopped.lost &&
      !stopped.verified &&
      stopped.timers.includes(250) &&
      (await send.isDisabled()) &&
      (await draft.inputValue()) === '保留的合成草稿',
    '关闭真实 WSS。断开期间发送禁用，草稿保留，显示网络恢复并按 250 毫秒调度目录读取。断线前 H045 已返回并暂缓交付，不断言不可见的内部存储',
  )
  await page.waitForFunction(() => !!window.recoveryAudit.cancelled)
  await page.locator('.composer button.send:enabled').waitFor()
  await page.getByText('alpha paired message during-gap', { exact: true }).first().waitFor()
  await until(() => first(1))
  const online = await get()
  check(
    'W22-113',
    online.opened === 2 &&
      online.started < online.restored &&
      online.restored < online.cancelled &&
      online.cancelled < online.verified &&
      (await draft.inputValue()) === '保留的合成草稿',
    '实包重新建立 WSS。第二份 E04 到达时取消上一轮在途目录，H027 再核对后恢复可发送状态。E05 含离线期间增量，不发送草稿',
  )
  await bell.waitFor()
  const settings = (await get()).reads
  const firstReply = await sessions.at(-1).json()
  check(
    'W22-115',
    settings.some((r) => r.cycle === 1 && r.ok && r.revision === 1 && r.muted === 1) &&
      (await sessions.at(-1).request().headerValue('x-rc-device')) === deviceId &&
      firstReply.settings.mutedSessions.some((s) => s.target === target && s.threadId === thread),
    '断线期间隔离同账户客户端仅提交旧字段集，重新上线后工作台按原设备 H015 读回真实修订与当前会话勿扰标记。未验证新版完整 H016',
  )
  await page.waitForFunction(() => !!window.recoveryAudit.deferred)
  const locked = await get()
  check(
    'W22-114',
    locked.entries.length === 1 &&
      locked.entries[0].valid &&
      (await panel.evaluate((el) => el.isConnected && !document.activeElement?.matches('input,textarea'))) &&
      shell.filter((r) => r.isNavigationRequest()).length === 1 &&
      (await draft.inputValue()) === '保留的合成草稿',
    '重连后真实读取 P01，禁止缓存、凭据、跳转和来源信息。仅替换比较用的指纹，2.5 秒后原调度因草稿改为等待，原文档未重载',
  )
  const error = page.getByText('正在重新核对勿扰设置，暂缓新提醒。', { exact: true }).first()
  await disconnect(2)
  await error.waitFor()
  assert.ok(await bell.isVisible())
  await page.waitForFunction(
    () => window.recoveryAudit.reads.filter((r) => r.cycle === 2).length >= 2,
    null,
    { timeout: 15000 },
  )
  await bell.waitFor({ state: 'detached' })
  await error.waitFor({ state: 'detached' })
  const active = await get()
  if (mode === 'python') {
    const state = await sessions.at(-1).json()
    assert.deepEqual(state.settings.sessionMenuActions, ['mute', 'copyId'])
    await activate(button(page, '当前会话更多操作'))
    const common = page.getByRole('region', { name: '常用操作', exact: true })
    await common.waitFor()
    assert.deepEqual(
      await common.locator('[data-action]').evaluateAll((rows) => rows.map((el) => el.dataset.action)),
      ['mute', 'copyId'],
    )
  }
  const [bad, retry, ...tail] = active.reads.filter((r) => r.cycle === 2)
  check(
    'W22-122',
    bad.failed &&
      bad.ok &&
      bad.revision === 2 &&
      !bad.muted &&
      retry.ok &&
      retry.revision === 2 &&
      !retry.muted &&
      retry.polls === bad.polls + 1 &&
      !tail.length &&
      active.entries.at(-1).valid &&
      !writes.includes(api + 'appearance'),
    '第二次离线时其他设备解除勿扰。重连首个 H015 真实 200 在浏览器交付时改为拒绝，暂留原标记和核对提示。下一次真实前台 10 秒轮询仅重读一次，清除标记和错误，未写设置。' +
      (mode === 'python' ? '同时核对新的常用操作顺序' : 'Rust 上游不含菜单新字段，仅验证勿扰恢复'),
  )
}
await pair(() => fixture(false, run, reader.permit))
