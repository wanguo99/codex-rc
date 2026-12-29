// Run after a clean build with RC_WORKSPACE_SOAK_SECONDS=7200 node tests/workspace-dual-stability.mjs.
// Separate browser contexts, loopback assets and synthetic HTTP/WSS only. A
// visibility event exercises the app's handlers, not real mobile suspension.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { setTimeout as delay } from 'node:timers/promises'
import { engine } from './fixture-browser.mjs'
import { idleHeapSampler } from './idle-heap.mjs'
import { sendLiveFrame } from './live-transcript.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const seconds = Number(process.env.RC_WORKSPACE_SOAK_SECONDS)
assert.ok(Number.isSafeInteger(seconds) && seconds >= 30, 'Set RC_WORKSPACE_SOAK_SECONDS >= 30')
const cadence = 10000
const desk = 'fixture-pair-desktop'
const phone = 'fixture-pair-phone'
const scope = { target: 'west', threadId: 'shared', epoch: 'west-epoch' }
function fingerprint() {
  const root = new URL('../dist/', import.meta.url)
  const hash = createHash('sha256')
  const files = readdirSync(root, { recursive: true })
    .filter((f) => /\.(?:js|css|html)$/.test(f))
    .sort()
  assert.ok(files.includes('index.html') && files.some((f) => f.endsWith('.js')))
  for (const name of files) hash.update(name + '\0').update(readFileSync(new URL(name, root)))
  return hash.digest('hex')
}
const build = fingerprint()
let version,
  started,
  measuredMs,
  cycles = 0,
  phase = 'open'
const elapsed = () => (started === undefined ? 0 : Math.floor(performance.now() - started))
const report = (data) =>
  console.log(
    JSON.stringify({
      engine,
      version,
      build,
      seconds,
      cycles,
      elapsedMs: measuredMs ?? elapsed(),
      ...data,
    }),
  )

// Track only numerical counters. Do not keep browser objects or transcript payloads.
function observe(device) {
  const stats = {
    live: 0,
    peak: 0,
    opened: 0,
    subscribed: 0,
    hidden: 0,
    pings: 0,
    incorrect: 0,
  }
  const Native = window.WebSocket
  window.WebSocket = class extends Native {
    constructor(url, protocols) {
      super(url, protocols)
      if (new URL(this.url).pathname !== '/api/v2/events') return
      if (protocols?.length !== 2 || protocols[0] !== 'codex-rc-v2' || protocols[1] !== 'device.' + device)
        stats.incorrect++
      stats.opened++
      stats.peak = Math.max(stats.peak, ++stats.live)
      this.addEventListener('close', () => stats.live--, { once: true })
      const send = this.send.bind(this)
      this.send = (data) => {
        const frame = JSON.parse(data)
        if (frame.type === 'transcript.subscribe' && frame.scope) stats.subscribed++
        if (frame.type === 'workbench.visibility' && !frame.visible) stats.hidden++
        if (frame.type === 'workbench.ping') stats.pings++
        return send(data)
      }
    }
  }
  window.pairStats = () => ({ ...stats })
}

// One bounded authoritative snapshot for both HTTP histories and a distinct
// streamed suffix that neither HTTP endpoint can supply until both clients see it.
function turn(text) {
  return {
    id: 'pulse',
    status: 'inProgress',
    items: [{ id: 'current', type: 'agentMessage', status: 'inProgress', text }],
  }
}
let snapshot = '初始片段'

async function client(ctx, device) {
  const { page, controls, api, sessionRow } = ctx
  page.setDefaultTimeout(15000)
  const counters = {
    reads: 0,
    identity: 0,
    writes: 0,
    pausedReads: 0,
    errors: 0,
    pendingChecks: 0,
  }
  let paused = false
  const sample = idleHeapSampler(page, api)
  page.on('pageerror', () => counters.errors++)
  await page.addInitScript(observe, device)
  await page.route('**/targets/west/threads/shared/transcript*', (route) =>
    route.fulfill({
      json: {
        targetId: scope.target,
        threadId: scope.threadId,
        epoch: scope.epoch,
        nextCursor: null,
        turns: [turn(snapshot)],
      },
    }),
  )
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const entry = sessionRow('项目 B')
  const row = entry.locator('.thread-row')
  if (device === phone) await row.tap()
  else await row.click()
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const draft = device === phone ? '移动端未发送草稿' : '桌面未发送草稿'
  const message = page.locator('.transcript .message.agent')
  const dot = entry.locator('.red-dot.big')
  const button = page.getByRole('button', { name: '同意本次', exact: true })
  const ready = async () => {
    await controls.waitForLiveSelection('west', 'shared')
    assert.deepEqual(controls.liveSelection.scope, scope)
  }
  await ready()
  await message.getByText(snapshot, { exact: true }).waitFor()
  await page.locator('.attach-button:enabled').waitFor()
  await editor.fill(draft)
  const cdp = engine === 'chromium' && (await page.context().newCDPSession(page))
  page.on('request', (r) => {
    const url = new URL(r.url())
    if (!url.pathname.startsWith(api + '/')) return
    if (r.method() !== 'GET') counters.writes++
    else {
      counters.reads++
      if (url.pathname === api + '/auth/session' && !url.searchParams.has('capabilities')) counters.identity++
      if (
        paused &&
        /\/(pending|threads|active-threads|interactions|transcript|limits|message-time|control)$/.test(
          url.pathname,
        )
      )
        counters.pausedReads++
    }
  })
  async function visibility(hidden) {
    if (!hidden) paused = false
    await page.evaluate((hidden) => {
      Object.defineProperties(document, {
        visibilityState: {
          configurable: true,
          value: hidden ? 'hidden' : 'visible',
        },
        hidden: { configurable: true, value: hidden },
      })
      document.dispatchEvent(new Event('visibilitychange'))
    }, hidden)
    if (hidden) {
      await delay(500)
      paused = true
    }
  }
  async function index(on, old) {
    const key = 'pulse-' + cycles
    await page.waitForResponse(async (response) => {
      if (!response.url().endsWith('/targets/west/pending') || !response.ok() || controls.eventSocket === old)
        return false
      const value = await response.json()
      if (value.revision !== ctx.versions.west.revision) return false
      if (!value.complete || value.targetId !== scope.target || value.epoch !== scope.epoch) return false
      return on
        ? value.items.length === 1 &&
            value.items[0].threadId === scope.threadId &&
            value.items[0].pendingKeys.length === 1 &&
            value.items[0].pendingKeys[0] === key
        : value.items.length === 0
    })
    counters.pendingChecks++
  }
  async function pending(on) {
    if (on) {
      await dot.waitFor({ state: 'attached' })
      await button.and(page.locator(':enabled')).waitFor()
      await page.locator('button.send:disabled').waitFor()
    } else {
      await dot.waitFor({ state: 'detached' })
      await button.waitFor({ state: 'detached' })
      await page.locator('button.send:enabled').waitFor()
    }
    assert.equal(await editor.inputValue(), draft)
  }
  async function reconnect() {
    const old = controls.eventSocket
    controls.liveSelection = null
    await Promise.all([index(true, old), old.close({ code: 1001 }).then(ready)])
    assert.notEqual(controls.eventSocket, old)
  }
  async function check(turns, background) {
    const { bytes, counters: dom } = await sample(cdp)
    const stat = await page.evaluate(() => window.pairStats())
    assert.equal(stat.live, 1)
    assert.equal(stat.peak, 1)
    assert.equal(stat.opened, turns + 1)
    assert.equal(stat.subscribed, turns + 1)
    assert.equal(stat.hidden, background)
    assert.equal(stat.pings, background)
    assert.equal(stat.incorrect, 0)
    // A visible transition rechecks the device, as does transport recovery.
    // No additional identity request is expected during ordinary activity.
    assert.equal(counters.identity, turns + background)
    assert.equal(counters.pendingChecks, 3 * turns + 2 * background)
    assert.equal(counters.pausedReads, 0)
    assert.equal(counters.writes, 0)
    assert.equal(counters.errors, 0)
    assert.equal(ctx.scanWrites.length, 0)
    assert.equal(await editor.inputValue(), draft)
    assert.equal(await message.count(), 1)
    assert.equal(await message.getByText(snapshot, { exact: true }).count(), 1)
    ctx.reads.length = 0
    return { ...stat, ...counters, heap: bytes, dom }
  }
  return { ctx, controls, message, visibility, reconnect, pending, index, check }
}

async function run(left, right) {
  const clients = await Promise.all([client(left, desk), client(right, phone)])
  const both = async (fn) => Promise.all(clients.map(fn))
  const events = (active) => {
    for (const { ctx } of clients) {
      ctx.versions.west.catalogRevision = ctx.versions.west.revision + 1
      ctx.updateAttention(active, 'pulse-' + cycles)
    }
  }
  version = left.page.context().browser().version()
  report({ initial: await both((c) => c.check(0, 0)) })
  started = performance.now()
  while (elapsed() < seconds * 1000) {
    const at = elapsed()
    const hidden = clients[cycles % 2],
      online = clients[1 - (cycles % 2)]
    phase = 'background'
    await hidden.visibility(true)
    await Promise.all([online.index(true), events(true)])
    await online.pending(true)
    await delay(450)
    phase = 'foreground'
    await Promise.all([hidden.index(true), hidden.visibility(false)])
    await hidden.pending(true)
    phase = 'reconnect'
    const before = elapsed()
    await online.reconnect()
    await both((c) => c.pending(true))
    const reconnectMs = elapsed() - before
    phase = 'delivery'
    const prefix = '合成进度 ' + (cycles + 1)
    await both(async (c) => {
      sendLiveFrame(c.controls, true, [turn(prefix)])
      await c.message.getByText(prefix, { exact: true }).waitFor()
    })
    const suffix = ' 已同步'
    await both(async (c) => {
      sendLiveFrame(c.controls, false, [
        {
          id: 'pulse',
          status: 'inProgress',
          items: [{ id: 'current', type: 'agentMessage', delta: suffix }],
        },
      ])
      await c.message.getByText(prefix + suffix, { exact: true }).waitFor()
    })
    snapshot = prefix + suffix
    phase = 'resolved'
    await Promise.all([both((c) => c.index(false)), events(false)])
    await both((c) => c.pending(false))
    await delay(Math.max(0, Math.min(at + cadence, seconds * 1000) - elapsed()))
    phase = 'sample'
    const a = Math.floor((cycles + 1) / 2),
      b = cycles + 1 - a
    const devices = await Promise.all([clients[0].check(a, b), clients[1].check(b, a)])
    cycles++
    report({ devices, reconnectMs })
  }
  measuredMs = elapsed()
  assert.ok(
    measuredMs >= seconds * 1000 && cycles >= Math.max(2, Math.floor((seconds * 1000) / (cadence * 2))),
  )
}

try {
  await withWorkspaceFixture(
    (left) =>
      withWorkspaceFixture((right) => run(left, right), {
        deviceId: phone,
        hasTouch: true,
        viewport: { width: 390, height: 844 },
      }),
    { deviceId: desk },
  )
  phase = 'assets'
  assert.equal(fingerprint(), build)
  report({ complete: true, meetsTwoHours: seconds >= 7200 })
} catch (error) {
  report({
    complete: false,
    phase,
    error: error.name,
    line: error.stack?.match(/workspace-dual-stability\.mjs:(\d+)/)?.[1],
  })
  process.exitCode = 1
}
