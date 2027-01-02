// Only localhost TLS and the in-process fixture in terminal_probe.py are used.
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { setTimeout as wait } from 'node:timers/promises'
import { api, origin, login, password, narrow, button, pair, fixture, mode } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const endpoint = process.env.RC_TERMINAL_FIXTURE
delete process.env.RC_TERMINAL_FIXTURE
const simulation = process.env.FE9_FIXTURE
const enabled = simulation !== 'off'
assert.ok(
  endpoint && ['off', 'temporary', 'persistent'].includes(simulation) && (!enabled || mode === 'python'),
)
export const exact = (root, name) => root.getByText(name, { exact: true })
export async function signal(step = 'counts') {
  const socket = createConnection(endpoint)
  try {
    const response = once(socket, 'data', { signal: AbortSignal.timeout(6000) })
    socket.write(step + '\n')
    return JSON.parse((await response)[0].toString())
  } finally {
    socket.destroy()
  }
}
export async function until(test, timeout = 12000) {
  const deadline = Date.now() + timeout
  do {
    if (await test()) return
    await wait(35)
  } while (Date.now() < deadline)
  assert.fail('Terminal state timeout')
}
function observe(ctx, ws) {
  const prefix = origin.replace('https:', 'wss:') + '/api/v2/'
  if (ws.url() === prefix + 'events') {
    ctx.events++
    ws.on('close', () => ctx.events--)
    return
  }
  if (ws.url() !== prefix + 'terminal') {
    ctx.invalid = true
    return
  }
  const track = { sent: [], received: [], frames: 0, bytes: 0, sizes: [], status: [], closed: false }
  ctx.streams.push(track)
  ws.on('close', () => (track.closed = true))
  ws.on('framesent', ({ payload }) => {
    if (typeof payload !== 'string') {
      track.frames++
      track.bytes += payload.length
      if (!ctx.expected?.shift()?.equals(payload) || ctx.channel !== track) ctx.invalid = true
      if (!ctx.expected?.length) {
        ctx.expected = undefined
        ctx.channel = undefined
      }
      return
    }
    const f = JSON.parse(payload)
    if (f.type === 'resize') {
      track.sizes.push([f.cols, f.rows])
      return
    }
    if (f.type === 'close') track.receivedBeforeClose = track.received.length
    track.sent.push(f.type)
    if (f.type === 'open' || (f.type === 'inspect' && f.pageId)) {
      track.scope =
        f.epoch === ctx.epoch &&
        f.targetId === ctx.target &&
        f.threadId === ctx.thread &&
        /^[a-f0-9-]{36}$/.test(f.pageId)
      track.defaultDirectory = f.defaultDirectory
      track.slot = f.slot
      track.instance = f.instance
      track.size = f.cols >= 2 && f.cols <= 500 && f.rows >= 1 && f.rows <= 300
    }
  })
  ws.on('framereceived', ({ payload }) => {
    if (typeof payload !== 'string') return
    const f = JSON.parse(payload)
    track.received.push(f.type)
    if (f.type === 'ready') {
      track.persistent = f.persistent
      track.resumed = f.resumed
      track.fallback = !!f.directoryIssue && f.cwd === '~'
      track.readySlot = f.slot
      track.actual = f.instances?.[f.slot]
    }
    if (f.type === 'status') track.status.push({ state: f.state, at: f.confirmedAt, rows: f.slots })
    if (f.type === 'inventory') track.rows = f.slots
    if (f.type === 'error') track.error = f.code
  })
}
async function openPage(page, activate, reader) {
  const ctx = { page, activate, streams: [], events: 0, invalid: false, enabled }
  page.on('websocket', (ws) => observe(ctx, ws))
  await page.addInitScript(() => {
    const base = 'wss://' + location.host + '/api/v2/'
    const reports = (window.fixtureState = { attempts: 0, reads: 0, writes: 0, invalid: false })
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        async readText() {
          reports.reads++
          return ''
        },
        async writeText() {
          reports.writes++
          throw Error('No fixture clipboard write')
        },
      },
    })
    window.WebSocket = new Proxy(WebSocket, {
      construct(Native, args) {
        if (args[0] === base + 'events') return Reflect.construct(Native, args)
        if (args[0] !== base + 'terminal') throw Error('Unexpected socket')
        const protocols = args[1]
        reports.attempts++
        if (
          protocols?.length !== 2 ||
          protocols[0] !== 'codex-rc-terminal-v1' ||
          protocols[1] !== 'device.' + window.fixtureDevice
        )
          reports.invalid = true
        const socket = Reflect.construct(Native, args)
        window.fixtureSocket = socket
        return socket
      },
    })
  })
  // Consume the startup response before login loads the workspace assets.
  const [marker] = await Promise.all([page.waitForResponse(api + 'deployment'), page.goto(origin)])
  assert.equal(marker.status(), 200)
  const info = await marker.json()
  assert.equal(info.sshTerminal, enabled)
  const initial = page.waitForResponse(api + 'targets')
  const session = await login(page, 'admin', password, activate)
  await page.evaluate((device) => (window.fixtureDevice = device), session.deviceId)
  const target = (await (await initial).json()).items[0]
  ctx.target = target.id
  ctx.epoch = target.connectionEpoch
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  ctx.thread = await row.getAttribute('data-thread-id')
  ctx.path = reader.select(api + 'targets/' + encodeURIComponent(ctx.target), ctx.thread)
  const [control] = await Promise.all([
    page.waitForResponse(ctx.path + '/control'),
    activate(row.locator('.thread-row')),
  ])
  const view = await control.json()
  ctx.epoch ??= view.epoch
  assert.ok(
    control.ok() &&
      !!ctx.epoch &&
      view.epoch === ctx.epoch &&
      view.thread.id === ctx.thread &&
      view.thread.attached,
  )
  ctx.header = button(page, 'SSH 终端')
  ctx.panel = page.getByRole('region', { name: 'SSH 终端', exact: true })
  await page.getByLabel('会话消息输入', { exact: true }).waitFor()
  if (enabled) await ctx.header.waitFor()
  return ctx
}
export async function attach(ctx) {
  await ctx.activate(ctx.header)
  await ctx.panel.waitFor()
  await until(() => ctx.streams.at(-1)?.received.includes('ready'))
  await ctx.panel.locator('header button:enabled').filter({ hasText: '粘贴' }).waitFor()
  const stream = ctx.streams.at(-1)
  assert.ok(
    stream.scope &&
      stream.size &&
      stream.sent.join() === 'open' &&
      stream.persistent === (simulation === 'persistent') &&
      !stream.frames,
  )
  return stream
}
export async function manage(ctx, shown) {
  if (!narrow) return
  const button1 = button(ctx.panel, '终端 1 管理')
  if ((await button1.getAttribute('aria-expanded')) !== String(shown)) await ctx.activate(button1)
}
export async function input(ctx, stream, value, perform) {
  assert.ok(!ctx.expected && !ctx.invalid)
  const n = stream.frames
  const pieces = Array.isArray(value) ? value : [value]
  ctx.expected = pieces.map((v) => Buffer.from(v))
  ctx.channel = stream
  await perform()
  await until(() => stream.frames >= n + pieces.length || ctx.invalid)
  return !ctx.expected && !ctx.invalid && stream.frames === n + pieces.length
}
export async function confirmed(ctx) {
  const counts = await signal()
  const channels = ctx.streams.filter((s) => s.sent.includes('open') && s.received.includes('ready'))
  return (
    !ctx.invalid &&
    !ctx.expected &&
    counts.length === channels.length &&
    counts.every(([frames, bytes], i) => frames === channels[i].frames && bytes === channels[i].bytes)
  )
}
export async function probe(test, prepare) {
  const reader = readerAccess()
  await pair(() =>
    fixture(
      narrow,
      async (page, writes, activate) => {
        await prepare?.(page)
        const ctx = await openPage(page, activate, reader)
        await test(ctx)
        const state = await page.evaluate(() => window.fixtureState)
        assert.ok(
          ctx.events === 1 &&
            !ctx.invalid &&
            !ctx.expected &&
            !state.invalid &&
            ctx.streams.length === state.attempts,
        )
        assert.ok(enabled || (!state.attempts && !state.reads && !state.writes))
      },
      reader.permit,
    ),
  )
}
