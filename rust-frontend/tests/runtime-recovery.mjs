// Run against built assets with node --test tests/runtime-recovery.mjs.
// The existing fixture intercepts HTTP and the workbench socket before login.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { sendLiveFrame } from './live-transcript.mjs'

const phone = { hasTouch: true, viewport: { width: 390, height: 844 } }
const button = (p, name) => p.getByRole('button', { name, exact: true })
const editor = (page) => page.getByLabel('会话消息输入', { exact: true })
const scope = (target, epoch = target + '-epoch') => ({ target, epoch, threadId: 'shared' })
const nextFrame = (page) =>
  page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )

// Capture only synthetic workbench control frames and live timer counts. Keep no
// WebSocket protocols, API bodies, account data or transcript content.
async function observe(page) {
  await page.addInitScript(() => {
    const Native = window.WebSocket
    const sockets = []
    const polls = new Set()
    const start = window.setInterval.bind(window)
    const stop = window.clearInterval.bind(window)
    window.setInterval = (fn, ms, ...args) => {
      const id = start(fn, ms, ...args)
      if (ms === 10000) polls.add(id)
      return id
    }
    window.clearInterval = (id) => {
      polls.delete(id)
      return stop(id)
    }
    window.WebSocket = class extends Native {
      constructor(...args) {
        super(...args)
        if (new URL(this.url).pathname !== '/api/v2/events') return
        const state = { selections: [], visibility: [], pings: [] }
        sockets.push(state)
        // The remote route may not acknowledge closure immediately. A client
        // in CLOSING has already stopped receiving or sending workspace frames.
        Object.defineProperty(state, 'closed', {
          enumerable: true,
          get: () => this.readyState >= Native.CLOSING,
        })
        const send = this.send.bind(this)
        this.send = (data) => {
          const result = send(data)
          const frame = JSON.parse(data)
          if (frame.type === 'transcript.subscribe') state.selections.push(frame)
          if (frame.type === 'workbench.visibility') state.visibility.push(frame.visible)
          if (frame.type === 'workbench.ping') state.pings.push(frame.sequence)
          return result
        }
      }
    }
    window.runtimeTrace = () => ({ sockets, polls: polls.size })
  })
}

const trace = (page) => page.evaluate(() => window.runtimeTrace())

function fixture(run, options = {}) {
  return withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    page.setDefaultTimeout(6500)
    const errors = []
    page.on('pageerror', (err) => errors.push(err.name))
    ctx.updateAttention(false, undefined, false)
    await observe(page)
    await loginWorkspace(ctx)
    await run(ctx)
    assert.deepEqual(errors, [])
    assert.deepEqual(ctx.interactionWrites, [])
    assert.deepEqual(ctx.lifecycleWrites, [])
    assert.deepEqual(ctx.scanWrites, [])
  }, options)
}

async function select(ctx, target) {
  const title = target === 'east' ? '项目 A' : '项目 B'
  await ctx.sessionRow(title).locator('.thread-row').click()
  await ctx.page.locator('.chat-heading').getByText(title, { exact: true }).waitFor()
}

function wake(page, visible) {
  return page.evaluate((show) => {
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: show ? 'visible' : 'hidden',
    })
    Object.defineProperty(document, 'hidden', { configurable: true, value: !show })
    document.dispatchEvent(new Event('visibilitychange'))
    if (show) {
      window.dispatchEvent(new Event('online'))
      window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
    }
  }, visible)
}

function announce(ctx, extension = {}) {
  ctx.controls.eventSocket.send(
    JSON.stringify({
      type: 'targets.changed',
      schemaVersion: 2,
      targets: ctx.versions,
      ...extension,
    }),
  )
}

async function verifySelection(page, expected) {
  await page.waitForFunction((keys) => {
    const chosen = window.runtimeTrace().sockets.at(-1)?.selections.at(-1)
    if (!chosen) return false
    return keys === null
      ? chosen.scope === null
      : chosen.scope?.target === keys.target &&
          chosen.scope.epoch === keys.epoch &&
          chosen.scope.threadId === keys.threadId
  }, expected)
}

function assertFrames(frames, scopes, recovery = false) {
  assert.deepEqual(
    frames.map((frame) => frame.scope),
    scopes,
  )
  frames.forEach((frame, index) => {
    assert.ok(Number.isSafeInteger(frame.subscription) && frame.subscription > 0)
    if (index > 0) assert.ok(frame.subscription > frames[index - 1].subscription)
    assert.deepEqual(frame, {
      type: 'transcript.subscribe',
      subscription: frame.subscription,
      scope: scopes[index],
      ...(recovery && { transcriptRecoveryV1: true }),
    })
  })
}

test('runtime: repeated logins retire workspace resources even with an unanswered foreground probe', () => {
  const options = { onProbe: () => {}, deviceId: 'fixture-device-0' }
  return fixture(async (ctx) => {
    const { page, controls, commandWrites } = ctx
    for (let cycle = 0; cycle < 3; cycle++) {
      if (cycle) {
        options.deviceId = 'fixture-device-' + cycle
        await page.getByLabel('用户名', { exact: true }).fill('fixture')
        await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
        await button(page, '登录').click()
      }
      const control = page.waitForRequest('**/targets/east/threads/shared/control')
      await select(ctx, 'east')
      await verifySelection(page, scope('east'))
      assert.equal((await control).headers()['x-rc-device'], options.deviceId)
      assert.equal(await editor(page).inputValue(), '')
      await editor(page).fill('仅在本次挂载中编辑')
      const active = await trace(page)
      assert.equal(active.polls, 1)
      assert.equal(active.sockets.length, cycle + 1)
      assert.equal(active.sockets.filter((s) => !s.closed).length, 1)
      assertFrames(active.sockets.at(-1).selections, [scope('east')])
      await wake(page, false)
      await wake(page, true)
      await page.waitForFunction(() => window.runtimeTrace().sockets.at(-1).pings.length > 0)
      await page.getByRole('button', { name: /用户账户菜单$/ }).click()
      await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      await page.waitForFunction(() => window.runtimeTrace().sockets.every((s) => s.closed))
      const retired = await trace(page)
      assert.equal(retired.polls, 0)
      assert.equal(retired.sockets.at(-1).pings.length, 1)
      assert.ok(retired.sockets.at(-1).visibility.includes(false))
      assert.equal(retired.sockets.at(-1).visibility.at(-1), true)
      await wake(page, true)
      await nextFrame(page)
      assert.deepEqual(await trace(page), retired)
    }
    assert.equal(controls.mostSockets, 1)
    assert.deepEqual(commandWrites, [])
  }, options)
})

async function replaceSocket(t, ctx) {
  const previous = ctx.controls.eventSocket
  await previous.close({ code: 1001 })
  await t.waitFor(() => assert.ok(ctx.controls.eventSocket !== previous), { timeout: 6500 })
}

test('runtime: mobile return cancels a pending selection before capability negotiation', (t) =>
  fixture(
    async (ctx) => {
      const { page, controls, showSessionList, commandWrites } = ctx
      await t.waitFor(() => assert.ok(controls.eventSocket))
      await select(ctx, 'east')
      await showSessionList()
      await select(ctx, 'west')
      assert.deepEqual((await trace(page)).sockets[0].selections, [])
      announce(ctx, { transcriptRecoveryV1: true })
      await verifySelection(page, scope('west'))
      await showSessionList()
      await verifySelection(page, null)
      assertFrames((await trace(page)).sockets[0].selections, [scope('west'), null], true)
      await replaceSocket(t, ctx)
      await select(ctx, 'east')
      await showSessionList()
      // No capabilities are inherited from the previous socket. Even the queued
      // deselection must use only fields understood by a strict legacy server.
      const next = (await trace(page)).sockets.at(-1)
      assert.deepEqual(next.selections, [])
      announce(ctx)
      await verifySelection(page, null)
      await wake(page, false)
      await wake(page, true)
      await page.waitForFunction(() => window.runtimeTrace().sockets.at(-1).pings.length === 1)
      await select(ctx, 'west')
      await verifySelection(page, scope('west'))
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await showSessionList()
      await verifySelection(page, null)
      const { sockets } = await trace(page)
      assert.equal(sockets.length, 2)
      assertFrames(sockets[1].selections, [null, scope('west'), null])
      assert.deepEqual(commandWrites, [])
    },
    { ...phone, holdVersions: () => true },
  ))

// Let the first east request complete in the transport, then hold its application
// response through cancellation, like a cache hit already queued for delivery.
function slowTranscript(page) {
  return page.evaluate(() => {
    const fetch = window.fetch.bind(window)
    const boundary = (window.lateTranscript = { leaked: false })
    const observer = new MutationObserver(() => {
      if (document.querySelector('.chat')?.textContent.includes('过期正文')) boundary.leaked = true
    })
    observer.observe(document.body, { subtree: true, childList: true, characterData: true })
    window.fetch = async (path, init) => {
      if (!String(path).includes('/targets/east/threads/shared/transcript')) return fetch(path, init)
      window.fetch = fetch
      const original = await fetch(path, init)
      const data = await original.json()
      data.turns[0].items = [{ id: 'old-http', type: 'agentMessage', text: '过期正文 HTTP' }]
      boundary.signal = init.signal
      return new Promise((resolve) => {
        boundary.release = () => resolve(Response.json(data))
      })
    }
  })
}

function sendTurn(controls, text) {
  sendLiveFrame(controls, true, [
    {
      id: 'turn',
      status: 'inProgress',
      items: [{ id: 'runtime-response', type: 'agentMessage', status: 'inProgress', text }],
    },
  ])
}

for (const mode of ['revoke', 'rotate']) {
  test('runtime: late HTTP and live text stay isolated on target ' + mode, () =>
    fixture(async (ctx) => {
      const { page, controls, sessionRow, targets, versions } = ctx
      await slowTranscript(page)
      await select(ctx, 'east')
      await controls.waitForLiveSelection('east', 'shared')
      await page.waitForFunction(() => !!window.lateTranscript.release)
      const first = controls.liveSelection
      assert.deepEqual(first.scope, scope('east'))
      if (mode === 'revoke')
        targets.splice(
          targets.findIndex((x) => x.id === 'east'),
          1,
        )
      else {
        ctx.a.title = '换代后项目 A'
        versions.east.epoch = 'east-next'
        versions.east.revision++
      }
      const changed = page.waitForResponse('**/api/v2/targets')
      announce(ctx, { targets: mode === 'revoke' ? { west: versions.west } : versions })
      await changed
      await sessionRow('项目 A').waitFor({ state: 'detached' })
      if (mode === 'rotate') await sessionRow('换代后项目 A').waitFor()
      assert.ok(await page.evaluate(() => window.lateTranscript.signal.aborted))
      await select(ctx, 'west')
      await controls.waitForLiveSelection('west', 'shared')
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      // The same native ID is valid on west. Neither the old subscription nor a
      // delayed payload with the current number but the wrong target can apply.
      sendTurn({ eventSocket: controls.eventSocket, liveSelection: first }, '过期正文 WS')
      sendTurn(
        {
          eventSocket: controls.eventSocket,
          liveSelection: { ...first, subscription: controls.liveSelection.subscription },
        },
        '过期正文 范围',
      )
      await page.evaluate(() => window.lateTranscript.release())
      sendTurn(controls, '当前目标正文')
      await page.locator('.transcript').getByText('当前目标正文', { exact: true }).waitFor()
      await nextFrame(page)
      assert.equal(await page.evaluate(() => window.lateTranscript.leaked), false)
      const { sockets } = await trace(page)
      assert.equal(sockets.length, 1)
      const frames = sockets[0].selections
      assert.deepEqual(frames.at(-1).scope, scope('west'))
      assert.equal(frames.filter((f) => f.scope?.epoch === 'east-epoch').length, 1)
      assert.deepEqual(ctx.commandWrites, [])
    }),
  )
}

for (const replacement of ['revoked', 'rotated']) {
  test('runtime: replacement handshake must not subscribe to an already ' + replacement + ' scope', (t) =>
    fixture(
      async (ctx) => {
        const { page, controls, targets, versions } = ctx
        await t.waitFor(() => assert.ok(controls.eventSocket))
        announce(ctx, { transcriptRecoveryV1: true })
        await select(ctx, 'east')
        await verifySelection(page, scope('east'))
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await replaceSocket(t, ctx)
        if (replacement === 'revoked')
          targets.splice(
            targets.findIndex((x) => x.id === 'east'),
            1,
          )
        else {
          ctx.a.title = '换代后项目 A'
          versions.east.epoch = 'east-new'
          versions.east.revision++
        }
        // The first authoritative snapshot on the replacement socket no longer
        // covers the last selected scope, even though the prior HTTP view did.
        announce(ctx, { targets: replacement === 'revoked' ? { west: versions.west } : versions })
        await ctx.sessionRow('项目 A').waitFor({ state: 'detached' })
        await select(ctx, 'west')
        await verifySelection(page, scope('west'))
        const { sockets } = await trace(page)
        assert.equal(sockets.length, 2)
        const next = sockets[1].selections
        assert.deepEqual(
          next.filter((frame) => frame.scope?.epoch === 'east-epoch'),
          [],
        )
        assert.equal(next.filter((frame) => frame.scope?.target === 'west').length, 1)
        assert.ok(next.every((frame) => !Object.hasOwn(frame, 'transcriptRecoveryV1')))
        assert.deepEqual(ctx.commandWrites, [])
      },
      { holdVersions: () => true },
    ),
  )
}

test('runtime: a lost send receipt is reconciled after a hidden socket replacement without replay', (t) =>
  fixture(
    async (ctx) => {
      const { page, controls, commandWrites, commandRecords, writes } = ctx
      await t.waitFor(() => assert.ok(controls.eventSocket))
      announce(ctx)
      await select(ctx, 'east')
      await verifySelection(page, scope('east'))
      const input = editor(page)
      const message = page.locator('.message.user').filter({ hasText: '只发一次的合成消息' })
      const status = (name) => message.getByRole('status', { name, exact: true })
      controls.loseNext = true
      await input.fill('只发一次的合成消息')
      await page.locator('button.send').click()
      await status('发送结果待核对').waitFor()
      assert.equal(commandWrites.length, 1)
      const originalId = commandWrites[0].body.operationId
      const receipt = commandRecords.find((op) => op.operationId === originalId)
      assert.equal(receipt.state, 'unknown')
      await wake(page, false)
      await replaceSocket(t, ctx)
      assert.deepEqual((await trace(page)).sockets.at(-1).selections, [])
      const restored = page.waitForResponse('**/targets/east/threads/shared/control')
      announce(ctx, { transcriptRecoveryV1: false })
      await wake(page, true)
      await restored
      await verifySelection(page, scope('east'))
      assert.equal(await message.count(), 1)
      assert.equal(await button(page, '重新发送').count(), 0)
      // An explicit check must read the original operation ID without sending again.
      receipt.state = 'rejected'
      const verified = page.waitForRequest(
        (req) => req.method() === 'GET' && new URL(req.url()).pathname.endsWith('/operations/' + originalId),
      )
      await button(message, '发送结果待核对').click()
      await verified
      await status('发送失败').waitFor()
      assert.deepEqual(
        commandWrites.map(({ body }) => body.operationId),
        [originalId],
      )
      assert.equal(writes.filter((path) => path.endsWith('/messages')).length, 1)
      assert.equal(writes.filter((path) => path.endsWith('/review')).length, 0)
      assert.equal(await input.inputValue(), '')
      assert.equal(await message.count(), 1)
      const { sockets } = await trace(page)
      assert.equal(sockets.length, 2)
      for (const socket of sockets) assertFrames(socket.selections, [scope('east')])
    },
    { holdVersions: () => true },
  ))

test('runtime: an empty first target table drops the queued scope without a subscription', (t) =>
  fixture(
    async (ctx) => {
      const { page, controls, targets } = ctx
      await t.waitFor(() => assert.ok(controls.eventSocket))
      await select(ctx, 'east')
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      targets.length = 0
      announce(ctx, { targets: {} })
      await ctx.sessionRow('项目 A').waitFor({ state: 'detached' })
      await nextFrame(page)
      assert.deepEqual((await trace(page)).sockets[0].selections, [])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { holdVersions: () => true },
  ))

test('runtime: revoke an established scope once, discard its malformed tail and wait for a new choice', () =>
  fixture(async (ctx) => {
    const { page, controls, targets, versions } = ctx
    await select(ctx, 'east')
    await controls.waitForLiveSelection('east', 'shared')
    const selected = controls.liveSelection
    // Keep the active target list empty, then restore just the other target.
    const west = targets.find((target) => target.id === 'west')
    targets.length = 0
    announce(ctx, { targets: {} })
    const late = {
      type: 'transcript.live',
      schemaVersion: 2,
      subscription: selected.subscription,
      targetId: 'east',
      epoch: selected.scope.epoch,
      threadId: selected.scope.threadId,
      reset: false,
      turns: null,
    }
    controls.eventSocket.send(JSON.stringify(late))
    await verifySelection(page, null)
    await ctx.sessionRow('项目 B').waitFor({ state: 'detached' })
    targets.push(west)
    announce(ctx, { targets: { west: versions.west } })
    await ctx.sessionRow('项目 B').waitFor()
    controls.eventSocket.send(JSON.stringify(late))
    await select(ctx, 'west')
    await controls.waitForLiveSelection('west', 'shared')
    sendTurn(controls, '切换后有效正文')
    await page.locator('.transcript').getByText('切换后有效正文', { exact: true }).waitFor()
    const { sockets } = await trace(page)
    assert.equal(sockets.length, 1)
    assertFrames(sockets[0].selections, [scope('east'), null, scope('west')])
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('runtime: a valid replacement restores only the same epoch and negotiates legacy frames afresh', (t) =>
  fixture(
    async (ctx) => {
      const { page, controls } = ctx
      await t.waitFor(() => assert.ok(controls.eventSocket))
      announce(ctx, { transcriptRecoveryV1: true })
      await select(ctx, 'east')
      await controls.waitForLiveSelection('east', 'shared')
      await editor(page).fill('断线前的未发送输入')
      const selected = controls.liveSelection
      await replaceSocket(t, ctx)
      controls.liveSelection = null
      // A malformed first table cannot negotiate capabilities, and pre-handshake
      // live data cannot establish the replacement's transcript baseline.
      announce(ctx, { targets: { east: { epoch: 'east-epoch', revision: -1 } }, transcriptRecoveryV1: true })
      sendTurn({ eventSocket: controls.eventSocket, liveSelection: selected }, '协商前的无效正文')
      announce(ctx, { schemaVersion: undefined })
      await controls.waitForLiveSelection('east', 'shared')
      sendTurn(controls, '恢复后有效正文')
      await page.locator('.transcript').getByText('恢复后有效正文', { exact: true }).waitFor()
      assert.equal(await page.getByText('协商前的无效正文').count(), 0)
      assert.equal(await editor(page).inputValue(), '断线前的未发送输入')
      const { sockets } = await trace(page)
      assert.equal(sockets.length, 2)
      assertFrames(sockets[0].selections, [scope('east')], true)
      assertFrames(sockets[1].selections, [scope('east')])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { holdVersions: () => true },
  ))
