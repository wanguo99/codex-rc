// Opt-in real-time browser soak against intercepted HTTP and WebSocket only.
// Retain the existing timeline and request gates. Heap samples here are diagnostic.
import assert from 'node:assert/strict'
import { setTimeout as delay } from 'node:timers/promises'
import { engine } from './fixture-browser.mjs'
import { idleHeapSampler } from './idle-heap.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const seconds = Number(process.env.RC_WORKSPACE_SOAK_SECONDS ?? 60)
assert.ok(Number.isSafeInteger(seconds) && seconds >= 10)
const touch = process.argv[2] === '--touch'
assert.equal(process.argv.length, touch ? 3 : 2, 'Expected only optional --touch')

// Never retain sockets or callbacks in a measurement log.
function observe() {
  const native = window.WebSocket
  const state = { opened: 0, live: 0, peak: 0, subscriptions: 0 }
  window.WebSocket = class extends native {
    constructor(...args) {
      super(...args)
      if (new URL(this.url).pathname !== '/api/v2/events') return
      const send = this.send.bind(this)
      this.send = (data) => {
        const frame = JSON.parse(data)
        if (frame.type === 'transcript.subscribe' && frame.scope) state.subscriptions++
        return send(data)
      }
      state.opened++
      state.peak = Math.max(state.peak, ++state.live)
      this.addEventListener('close', () => state.live--, { once: true })
    }
  }
  const active = new Set()
  const start = window.setInterval.bind(window),
    stop = window.clearInterval.bind(window)
  window.setInterval = (...args) => {
    const id = start(...args)
    active.add(id)
    return id
  }
  window.clearInterval = (id) => {
    active.delete(id)
    stop(id)
  }
  window.connectionSample = () => ({ ...state, intervals: active.size })
}

await withWorkspaceFixture(
  async (ctx) => {
    const { page, sessionRow, controls, reads } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await page.addInitScript(observe)
    const sample = idleHeapSampler(page, ctx.api)
    await loginWorkspace(ctx)
    const editor = page.getByRole('textbox', { name: '会话消息输入', exact: true })
    const ready = async (target) => {
      await controls.waitForLiveSelection(target, 'shared')
      assert.deepEqual(controls.liveSelection.scope, {
        target,
        threadId: 'shared',
        epoch: ctx.versions[target].epoch,
      })
      await editor.and(page.locator(':enabled')).waitFor()
    }
    const select = async (target, initial = false) => {
      if (touch) await ctx.showSessionList()
      const title = target === 'east' ? '项目 A' : '项目 B'
      const row = sessionRow(title).locator('.thread-row')
      if (touch) await row.tap()
      else await row.click()
      await page.locator('.chat-heading').getByText(title, { exact: true }).waitFor()
      await ready(target)
      const draft = '未提交草稿 ' + target
      if (initial) await editor.fill(draft)
      assert.equal(await editor.inputValue(), draft)
    }
    await select('east', true)
    await select('west', true)
    await select('east')
    const session = engine === 'chromium' && (await page.context().newCDPSession(page))
    let start
    const elapsed = () => (start == null ? 0 : Math.floor(performance.now() - start))
    const initial = await page.evaluate(() => window.connectionSample())
    let identity = 0
    page.on('request', (request) => {
      const url = new URL(request.url())
      if (url.pathname === ctx.api + '/auth/session' && !url.searchParams.has('capabilities')) identity++
    })
    reads.length = 0
    const writesAt = ctx.writes.length
    const scansAt = ctx.scanWrites.length
    const monitor = async (cycle, reconnectMs) => {
      const { bytes: heap, counters: dom } = await sample(session)
      const status = await page.evaluate(() => window.connectionSample())
      const count = reads.length
      reads.length = 0
      console.log(
        JSON.stringify({
          engine,
          touch,
          cycle,
          elapsedMs: elapsed(),
          reconnectMs,
          ...status,
          reads: count,
          identity,
          heap,
          dom,
          fixturePeak: controls.mostSockets,
          writes: ctx.writes.length - writesAt,
          scans: ctx.scanWrites.length - scansAt,
        }),
      )
      assert.equal(status.live, 1)
      assert.equal(status.peak, 1)
      assert.equal(status.opened, cycle + 1)
      assert.equal(status.subscriptions, 3 * (cycle + 1))
      // Each deliberate transport loss revalidates this still-authenticated
      // identity once. Ordinary switches cannot consume that recovery read.
      assert.equal(identity, cycle ? 1 : 0)
      identity = 0
      assert.equal(status.intervals, initial.intervals)
      assert.equal(ctx.writes.length, writesAt, 'Switching and recovering must not write')
      // The fixture counts POST /scan separately from other writes.
      assert.equal(ctx.scanWrites.length, scansAt, 'Reconnection must not initiate a manual scan')
      assert.equal(
        ctx.commandWrites.length +
          ctx.lifecycleWrites.length +
          ctx.interactionWrites.length +
          ctx.settingsWrites.length,
        0,
      )
      assert.equal(await editor.inputValue(), '未提交草稿 east')
    }
    let cycles = 0
    await monitor(cycles, 0)
    start = performance.now()
    while (performance.now() - start < seconds * 1000) {
      const at = performance.now()
      await select('west')
      await select('east')
      assert.equal(identity, 0, 'Healthy switches must not query identity')
      const original = controls.eventSocket
      const before = performance.now()
      controls.liveSelection = null
      await original.close({ code: 1001 })
      await ready('east')
      assert.notEqual(controls.eventSocket, original)
      const reconnectMs = Math.round(performance.now() - before)
      const next = Math.min(at + 10000, start + seconds * 1000)
      await delay(Math.max(0, Math.ceil(next - performance.now())))
      await monitor(++cycles, reconnectMs)
    }
    const elapsedMs = elapsed()
    assert.ok(cycles > 0 && elapsedMs >= seconds * 1000)
    if (session) await session.detach()
    console.log(
      JSON.stringify({
        complete: true,
        engine,
        version: page.context().browser().version(),
        touch,
        seconds,
        cycles,
        elapsedMs,
      }),
    )
  },
  touch ? { hasTouch: true, viewport: { width: 390, height: 844 } } : {},
)
