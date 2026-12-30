// Real TLS and browser WebSocket traffic. Only the terminal target is an in-memory sink.
// Ignore binary output. Count input bytes without retaining them.
import assert from 'node:assert/strict'
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const simulation = process.env.FE9_FIXTURE
const enabled = simulation !== 'off'
const persistent = simulation === 'persistent' || simulation === 'revoked'
assert.ok(
  ['off', 'temporary', 'persistent', 'revoked'].includes(simulation) && (!enabled || mode === 'python'),
)
let target, thread, base, epoch
const wsBase = origin.replace('https:', 'wss:') + '/api/v2/'

function allow(req) {
  if (!thread || req.method() !== 'PATCH') return false
  if (req.url() === base + '/preferences') {
    const { connectionEpoch, scope, revision, data } = req.postDataJSON()
    return (
      connectionEpoch === epoch &&
      scope &&
      Number.isSafeInteger(revision) &&
      Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
      !data.pins.length &&
      !data.manualOrder.length &&
      Object.keys(data.seen).length === 1 &&
      !!data.seen[thread]
    )
  }
  if (!req.url().startsWith(base + '/threads/' + encodeURIComponent(thread) + '/reading?')) return false
  const params = new URL(req.url()).searchParams
  return params.get('epoch') === epoch && !!params.get('scope') && params.get('archived') === 'false'
}

async function wait(page, matches) {
  const timer = AbortSignal.timeout(8000)
  while (!matches() && !timer.aborted) await page.waitForTimeout(20)
  assert.ok(matches())
}
function watch(ctx, socket) {
  if (socket.url() === wsBase + 'events') {
    ctx.events++
    if (simulation === 'revoked')
      socket.on('framereceived', ({ payload }) => {
        if (typeof payload !== 'string') return
        const update = JSON.parse(payload)
        if (target && update.type === 'targets.changed' && update.targets && !(target in update.targets))
          ctx.removed = true
      })
    socket.on('close', () => ctx.events--)
    return
  }
  if (socket.url() !== wsBase + 'terminal') {
    ctx.invalid = true
    return
  }
  const track = { sent: [], input: 0, received: [], closed: false }
  ctx.streams.push(track)
  socket.on('close', () => (track.closed = true))
  socket.on('framesent', ({ payload }) => {
    if (typeof payload !== 'string') {
      track.input += payload.length
      return
    }
    const frame = JSON.parse(payload)
    if (frame.type !== 'resize') track.sent.push(frame.type)
    if (frame.type === 'open' || (frame.type === 'inspect' && frame.pageId)) {
      track.scope =
        frame.targetId === target &&
        frame.threadId === thread &&
        frame.epoch === epoch &&
        /^[0-9a-f-]{36}$/.test(frame.pageId)
      track.slot = frame.slot
      track.instance = frame.instance
      track.size = frame.cols >= 2 && frame.rows >= 1
    }
    if (frame.type === 'inspect') {
      track.inline = Object.keys(frame).join() === 'type'
      if (frame.pageId)
        track.readOnly = Object.keys(frame).sort().join() === 'epoch,pageId,targetId,threadId,type'
    }
    if (frame.type === 'end') track.ending = frame.instance
  })
  socket.on('framereceived', ({ payload }) => {
    if (typeof payload !== 'string') return
    const frame = JSON.parse(payload)
    track.received.push(frame.type)
    if (frame.type === 'ready') {
      track.persistent = frame.persistent
      track.resumed = frame.resumed
      track.actual = frame.instances?.[1]
    }
    if (frame.type === 'inventory') track.inventory = frame.slots
  })
}
async function openPage(page, activate, touch) {
  const ctx = { page, activate, touch, events: 0, streams: [], invalid: false }
  ctx.observe = (socket) => watch(ctx, socket)
  page.on('websocket', ctx.observe)
  await page.addInitScript(() => {
    const prefix = 'wss://' + location.host + '/api/v2/'
    window.terminalAttempts = 0
    window.clipboardReads = 0
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        async readText() {
          window.clipboardReads++
          return ''
        },
        async writeText() {
          throw new Error('unexpected clipboard write')
        },
      },
    })
    window.WebSocket = new Proxy(WebSocket, {
      construct(Native, args) {
        if (args[0] === prefix + 'events') return new Native(...args)
        if (args[0] !== prefix + 'terminal') throw new Error('unexpected socket')
        window.terminalAttempts++
        const protocols = args[1]
        window.deviceMatch =
          protocols?.length === 2 &&
          protocols[0] === 'codex-rc-terminal-v1' &&
          protocols[1] === 'device.' + window.expectedDevice
        const ws = new Native(...args)
        window.dropTerminal = () => ws.close()
        return ws
      },
    })
  })
  // Consume the startup response before login loads the workspace assets.
  const [marker] = await Promise.all([page.waitForResponse(api + 'deployment'), page.goto(origin)])
  assert.equal(marker.status(), 200)
  const deployment = await marker.json()
  assert.ok(deployment.sshTerminal === enabled)
  const initial = page.waitForResponse(api + 'targets')
  // Python's TargetView omits the epoch. The first seen PATCH can precede control.
  const reads = []
  const remember = (reply) => {
    if (reply.url().endsWith('/preferences')) reads.push(reply)
  }
  if (mode === 'python') page.on('response', remember)
  const session = await login(page, 'admin', password, activate)
  await page.evaluate((id) => (window.expectedDevice = id), session.deviceId)
  ctx.device = session.deviceId
  const recipient = (await (await initial).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  target ??= recipient.id
  thread ??= id
  epoch ??= recipient.connectionEpoch
  assert.ok(!!id && target === recipient.id && thread === id)
  base = api + 'targets/' + encodeURIComponent(target)
  if (mode === 'python') {
    page.off('response', remember)
    const match = (r) => r.request().method() === 'GET' && r.url() === base + '/preferences'
    const reply = reads.find(match) ?? (await page.waitForResponse(match))
    assert.equal(reply.status(), 200)
    const snapshot = await reply.json()
    assert.ok(snapshot.targetId === target && typeof snapshot.epoch === 'string' && snapshot.epoch)
    epoch ??= snapshot.epoch
    assert.equal(snapshot.epoch, epoch)
  }
  const ready = page.waitForResponse(base + '/threads/' + encodeURIComponent(thread) + '/control')
  await activate(row)
  const control = await (await ready).json()
  epoch ??= control.epoch
  assert.ok(control.epoch === epoch && control.thread.id === thread)
  await page.getByLabel('会话消息输入', { exact: true }).waitFor()
  ctx.header = button(page, 'SSH 终端')
  ctx.panel = page.getByRole('region', { name: 'SSH 终端', exact: true })
  if (enabled) await ctx.header.waitFor()
  check(
    'W23-001',
    (await ctx.header.count()) === Number(enabled) && ctx.streams.length === 0 && ctx.events === 1,
    enabled ? '部署显式开启，只显示入口，不自动打开终端' : '默认关闭时无入口、无终端连接，工作台事件流正常',
  )
  return ctx
}
async function menu(ctx) {
  await ctx.activate(button(ctx.page, '当前会话更多操作'))
  const dialog = ctx.page.getByRole('dialog', { name: '会话管理', exact: true })
  await dialog.waitFor()
  return dialog
}

async function disabled(ctx) {
  const dialog = await menu(ctx)
  const { page, streams } = ctx
  check(
    'FE9-off-menu',
    !(await dialog.locator('.terminal-summary').count()) &&
      !streams.length &&
      !ctx.invalid &&
      (await page.evaluate(() => window.terminalAttempts)) === 0,
    '管理菜单无终端摘要，不尝试后台探测',
  )
  // This deliberate negative probe is separate from the UI traffic above.
  // Firefox can report a different scheme for a rejected upgrade in Playwright.
  // Verify the native browser URL and protocol state directly, including WSS.
  page.off('websocket', ctx.observe)
  const refused = await page.evaluate(
    () =>
      new Promise((resolve) => {
        const address = 'wss://' + location.host + '/api/v2/terminal'
        const socket = new WebSocket(address, ['codex-rc-terminal-v1', 'device.' + window.expectedDevice])
        let opened = false,
          received = false
        socket.onmessage = () => {
          received = true
        }
        const timer = setTimeout(() => {
          socket.close()
          resolve(false)
        }, 5000)
        socket.onopen = () => {
          opened = true
          socket.close()
        }
        socket.onclose = () => {
          clearTimeout(timer)
          resolve(
            !opened &&
              !received &&
              socket.url === address &&
              !socket.protocol &&
              socket.readyState === WebSocket.CLOSED &&
              !socket.bufferedAmount &&
              window.deviceMatch &&
              window.terminalAttempts === 1,
          )
        }
      }),
  )
  check('FE9-off-transport', refused && ctx.events === 1, '使用当前合成登录设备尝试握手被关闭，未传输终端帧')
}

async function attach(ctx, prior) {
  const { page, panel, streams, activate, header, touch } = ctx
  await activate(header)
  await panel.waitFor()
  await panel.locator('header button:enabled').filter({ hasText: '粘贴' }).waitFor()
  await wait(page, () => streams.at(-1)?.received.includes('ready'))
  const stream = streams.at(-1)
  check(
    touch ? 'W23-004' : 'W23-003',
    stream.scope &&
      stream.size &&
      stream.sent.join() === 'open' &&
      !stream.input &&
      stream.persistent === persistent &&
      (await page.evaluate(() => window.deviceMatch)),
    '明确打开后按原会话和代次发送一次 open，请求绑定当前临时设备',
  )
  if (!prior)
    check(
      'W23-043',
      stream.slot === 0 && !stream.instance && !stream.resumed,
      '无已知实例时请求槽位零，不传旧标识',
    )
  return stream
}
async function manage(ctx, shown) {
  if (!ctx.touch) return
  const menu = button(ctx.panel, '终端 1 管理')
  if ((await menu.getAttribute('aria-expanded')) !== String(shown)) await ctx.activate(menu)
}
async function key(ctx, stream) {
  const { page, panel, touch, activate } = ctx
  await manage(ctx, false)
  if (touch) {
    const control = button(panel, '命令键盘')
    if (await control.isVisible()) await activate(control)
    await activate(button(panel, 'k'))
  } else {
    await panel.locator('.xterm-helper-textarea').focus()
    await page.keyboard.press('k')
  }
  await wait(page, () => stream.input === 1)
  await panel.locator('.xterm-rows').filter({ hasText: 'ACK' }).waitFor()
  check(
    'W23-070',
    stream.input === 1 && !stream.closed && ctx.events === 1 && !ctx.invalid,
    '合成通道只计入一个输入字节，浏览器显示固定响应标记，事件流独立',
  )
}
async function confirm(ctx, stream, accept) {
  const { page, panel, activate } = ctx
  await manage(ctx, true)
  let asked = false
  page.once('dialog', async (d) => {
    asked = d.type() === 'confirm' && d.message().includes('结束终端')
    if (accept && asked) await d.accept()
    else await d.dismiss()
  })
  await activate(button(panel, '断开终端'))
  check('W23-124', asked, '端点已声明持久性，断开前要求确认')
  if (!accept) {
    check(
      'W23-125',
      (await panel.isVisible()) &&
        !stream.closed &&
        !stream.sent.includes('end') &&
        !stream.sent.includes('close'),
      '取消确认后继续保留当前通道和窗口，未请求结束',
    )
    return
  }
  await panel.waitFor({ state: 'hidden' })
  await wait(page, () => stream.closed)
  if (!persistent)
    check(
      'W23-126',
      stream.input === 1 && stream.sent.join() === 'open,close' && ctx.events === 1,
      '临时通道只关闭当前窗口和连接，不提交实例结束',
    )
}
function reviewed(stream, instance) {
  return (
    stream.scope &&
    stream.readOnly &&
    !stream.input &&
    stream.closed &&
    stream.sent.join() === 'inspect' &&
    stream.received.join() === 'inventory' &&
    stream.inventory?.length === 1 &&
    stream.inventory[0].instance === instance &&
    stream.inventory[0].state === 'idle'
  )
}
async function peer(primary, instance) {
  await fixture(
    !narrow,
    async (page, _, activate) => {
      const ctx = await openPage(page, activate, !narrow)
      const dialog = await menu(ctx)
      const report = dialog.locator('.terminal-summary')
      await report.filter({ hasText: '终端 ×1 · 前台空闲' }).waitFor()
      check(
        'W23-016',
        primary.device !== ctx.device &&
          !ctx.streams.length &&
          /上次确认/.test(await report.getAttribute('aria-label')),
        '另一合成设备被动读到唯一槽位、前台状态和时间，没有终端连接',
      )
      await activate(report)
      await wait(page, () => ctx.streams[0]?.closed)
      const inspect = ctx.streams[0]
      check(
        ctx.touch ? 'W23-028' : 'W23-027',
        reviewed(inspect, instance) && ctx.streams.length === 1,
        '菜单明确核对只发一次有范围的 inspect，读到同一实例，无交互输入',
      )
      check(
        'W23-032',
        inspect.scope &&
          !inspect.slot &&
          (await page.evaluate(() => window.deviceMatch)) &&
          inspect.closed &&
          !inspect.received.includes('ready') &&
          !inspect.sent.includes('open'),
        '核对连接按当前设备、目标、会话和代次握手，读完立即关闭',
      )
      await activate(button(dialog, '关闭会话管理'))
      const current = await attach(ctx, instance)
      await manage(ctx, true)
      await ctx.panel.getByText('已接回持久终端').waitFor()
      check(
        'W23-042',
        current.slot === 1 &&
          current.instance === instance &&
          current.actual === instance &&
          current.resumed &&
          current.persistent &&
          current.input === 0,
        '首次打开已知持久槽位时携带原实例，接回后没有输入字节',
      )
    },
    allow,
  )
}
async function managed(ctx, active) {
  const { page, panel, streams, activate } = ctx
  await key(ctx, active)
  await manage(ctx, true)
  const refresh = button(panel, '刷新终端状态')
  const field = panel.locator(ctx.touch ? '.native-input' : '.xterm-helper-textarea')
  await field.focus()
  await refresh.evaluate((el) => {
    const input = document.activeElement
    el.addEventListener(
      'pointerdown',
      (e) => {
        window.keptInput =
          e.defaultPrevented &&
          input.matches('.native-input,.xterm-helper-textarea') &&
          document.activeElement === input
      },
      { once: true },
    )
  })
  await activate(refresh)
  await wait(page, () => active.inventory?.length === 1)
  const instance = active.actual
  check(
    'W23-206',
    (await page.evaluate(() => window.keptInput && window.clipboardReads === 0)) &&
      active.input === 1 &&
      active.inline,
    '点击刷新时指针按下保留输入焦点，不读剪贴板，未增加输入字节',
  )
  check(
    'W23-092',
    active.inline &&
      active.sent.join() === 'open,inspect' &&
      streams.length === 1 &&
      active.input === 1 &&
      !!instance &&
      active.inventory[0].instance === instance &&
      !active.closed,
    '面板刷新复用在线连接，发送无范围的 inspect，不追加输入',
  )
  await peer(ctx, instance)
  check(
    'FE9-peer-survivor',
    active.input === 1 && !active.closed && streams.length === 1 && ctx.events === 1,
    '另一设备接入并退出同一持久槽位，本页仍保持原连接',
  )
  await page.evaluate(() => window.dropTerminal())
  const reconnect = button(panel, '接回终端')
  await reconnect.waitFor()
  await activate(refresh)
  await wait(page, () => streams[1]?.closed)
  check(
    'W23-093',
    active.closed && reviewed(streams[1], instance) && streams.length === 2 && (await reconnect.isVisible()),
    '断线后只读核对使用独立连接，无自动接回或输入重放',
  )
  await activate(reconnect)
  await wait(page, () => streams[2]?.received.includes('ready'))
  const resumed = streams[2]
  await manage(ctx, true)
  await panel.getByText('已接回持久终端').waitFor()
  check(
    'W23-120',
    resumed.scope &&
      resumed.slot === 1 &&
      resumed.instance === instance &&
      resumed.resumed &&
      resumed.actual === instance &&
      resumed.sent.join() === 'open' &&
      resumed.input === 0,
    '主动接回仍为原槽位和原实例，不重放断线前输入',
  )
  check(
    'W23-066',
    !(await panel.locator('.xterm-rows').filter({ hasText: 'ACK' }).count()) &&
      (await refresh.isVisible()) &&
      streams.length === 3 &&
      active.input === 1,
    '接回时清空旧仿真器输出，仍可手动核对',
  )
  await key(ctx, resumed)
  await confirm(ctx, resumed, false)
  await confirm(ctx, resumed, true)
  check(
    'W23-128',
    resumed.ending === instance &&
      resumed.sent.filter((x) => x === 'end').length === 1 &&
      resumed.received.includes('ended') &&
      resumed.input === 1 &&
      streams.every((x) => x.closed),
    '确认结束只提交一次原实例标识，收到 ended 后关闭',
  )
  const dialog = await menu(ctx)
  check(
    'W23-129',
    !(await dialog.locator('.terminal-summary').count()) &&
      ctx.events === 1 &&
      streams.length === 3 &&
      !ctx.invalid,
    '仅剩已结束槽位时隐藏摘要，继续保留原工作台事件流',
  )
}
async function revoke(ctx, active) {
  await key(ctx, active)
  // The only permitted deletion is the sole disposable target created by this
  // run. No user data, thread or remote process is removed.
  await fixture(
    !narrow,
    async (page, writes, activate) => {
      const peer = await openPage(page, activate, !narrow)
      const changed = await page.evaluate(async (url) => {
        const headers = { 'X-RC-Device': window.expectedDevice }
        const result = await fetch(url, { method: 'DELETE', headers, redirect: 'error' })
        const denied = await fetch(url + '/threads', { headers })
        const list = await fetch('/api/v2/targets', { headers })
        return (
          result.ok &&
          (await result.json()).accepted &&
          [403, 404].includes(denied.status) &&
          !('threads' in (await denied.json())) &&
          list.ok &&
          !(await list.json()).items.length
        )
      }, base)
      check(
        'FE9-revoke-target',
        peer.device !== ctx.device &&
          changed &&
          writes.filter((x) => x === base).length === 1 &&
          !peer.streams.length,
        '第二台设备撤去唯一临时目标，读回列表为空，旧目录已拒绝',
      )
    },
    (req) => allow(req) || (req.method() === 'DELETE' && req.url() === base && !req.postData()),
  )
  await ctx.panel.waitFor({ state: 'detached' })
  await wait(ctx.page, () => active.closed && ctx.removed)
  check(
    'W23-059',
    ctx.removed &&
      ctx.streams.length === 1 &&
      active.input === 1 &&
      !active.sent.includes('end') &&
      ctx.events === 1 &&
      !(await ctx.header.count()),
    '工作台收到目标已移除，原面板和输入通道关闭，没有结束远端实例',
  )
}
async function run(page, _, activate) {
  const ctx = await openPage(page, activate, narrow)
  if (!enabled) return disabled(ctx)
  const active = await attach(ctx)
  if (simulation === 'revoked') return revoke(ctx, active)
  if (persistent) return managed(ctx, active)
  await ctx.panel.locator('.xterm-rows').filter({ hasText: '断线保持' }).waitFor()
  await manage(ctx, true)
  check(
    'W23-067',
    active.persistent === false && !active.actual && !(await button(ctx.panel, '刷新终端状态').count()),
    '临时通道明示断网结果，不提供持久实例核对',
  )
  await key(ctx, active)
  await confirm(ctx, active, false)
  await confirm(ctx, active, true)
}
await pair(() => fixture(narrow, run, allow))
