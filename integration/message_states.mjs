// Copied beside the pinned main workspace fixtures by message_states.py.
import assert from 'node:assert/strict'
import { setTimeout as delay } from 'node:timers/promises'
import { engine } from './fixture-browser.mjs'
import { sendLiveFrame } from './live-transcript.mjs'
import { commonSessionActions, openSessionMenu } from './session-inspection.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

assert.equal(process.env.HOME, '/r')
assert.equal(process.env.TMPDIR, '/r')
assert.equal(process.env.PLAYWRIGHT_BROWSER, engine)

async function until(condition) {
  const stop = Date.now() + 6500
  while (!condition()) {
    assert.ok(Date.now() < stop, 'Expected a workspace fixture message')
    await delay(20)
  }
}

// The legacy frame comes from main's own live-transcript helper. The rest
// follows workspace/reading.mjs with transcriptRecoveryV1 already negotiated.
async function transcript(ctx, checks) {
  const { page, controls, versions } = ctx
  const turn = (text) => ({
    id: 'segment-3',
    status: 'completed',
    items: [{ id: 'segment-3-reply', type: 'agentMessage', text }],
  })
  const original = turn('断线记录 3')
  let reads = 0
  await page.route('**/targets/east/threads/shared/transcript*', (route) => {
    reads++
    return route.fulfill({
      json: {
        targetId: 'east',
        threadId: 'shared',
        epoch: versions.east.epoch,
        turns: [original],
        nextCursor: null,
      },
    })
  })
  await loginWorkspace(ctx)
  await until(() => controls.eventSocket)
  const socket = controls.eventSocket
  socket.send(
    JSON.stringify({
      type: 'targets.changed',
      schemaVersion: 2,
      targets: versions,
      transcriptRecoveryV1: true,
    }),
  )
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  const pane = page.locator('.transcript')
  const shown = (suffix) => pane.getByText('断线记录 3' + suffix, { exact: true }).waitFor()
  await shown('')
  await controls.waitForLiveSelection('east', 'shared')
  const first = controls.liveSelection
  assert.equal(first.transcriptRecoveryV1, true)
  const editor = page.getByLabel('会话消息输入')
  await editor.fill('未发送草稿')
  const send = (generation, data, selection = controls.liveSelection) => {
    const { scope, subscription } = selection
    socket.send(
      JSON.stringify({
        type: 'transcript.live',
        schemaVersion: 2,
        subscription,
        targetId: scope.target,
        epoch: scope.epoch,
        threadId: scope.threadId,
        streamId: generation.repeat(32),
        reset: true,
        resetReason: 'initial',
        seq: 1,
        ...data,
      }),
    )
  }
  const patch = (seq, delta) => ({
    reset: false,
    resetReason: undefined,
    seq,
    baseSeq: seq - 1,
    turns: [
      {
        ...original,
        status: 'inProgress',
        items: [{ id: original.items[0].id, type: 'agentMessage', delta }],
      },
    ],
  })
  send('a', { turns: [original] })
  send('a', patch(2, 'A'))
  await shown('A')
  checks.push('negotiated-delta')

  // Observe the DOM between frames too. A valid reset would otherwise
  // overwrite evidence of an accidentally displayed stale delta.
  await pane.evaluate((root) => {
    window.unexpectedLiveText = false
    const unwanted = /旧式正文|迟到增量|等待增量/
    new MutationObserver((records) => {
      for (const record of records) {
        if (
          unwanted.test(record.oldValue ?? '') ||
          unwanted.test(record.target.textContent ?? '') ||
          [...record.addedNodes].some((node) => unwanted.test(node.textContent ?? ''))
        )
          window.unexpectedLiveText = true
      }
    }).observe(root, {
      childList: true,
      subtree: true,
      characterData: true,
      characterDataOldValue: true,
    })
  })
  sendLiveFrame(controls, true, [turn('旧式正文')])
  await until(() => controls.liveSelection?.subscription !== first.subscription)
  const next = controls.liveSelection
  assert.equal(next.subscription, first.subscription + 1)
  assert.equal(next.transcriptRecoveryV1, true)
  assert.deepEqual(next.scope, first.scope)
  await shown('A')
  checks.push('legacy-resubscribe')

  send('a', patch(3, '迟到增量'), first)
  send('b', patch(2, '等待增量'), next)
  sendLiveFrame(controls, true, [turn('旧式正文')], undefined, next.subscription)
  send('b', { turns: [turn('断线记录 3AB')] }, next)
  send('b', patch(2, 'C'), next)
  await shown('ABC')
  assert.equal(await page.evaluate(() => window.unexpectedLiveText), false)
  assert.equal(controls.eventSocket, socket)
  assert.equal(controls.liveSelection, next)
  assert.equal(reads, 1)
  checks.push('single-reset-recovered')
  assert.equal(await editor.inputValue(), '未发送草稿')
  checks.push('draft-retained')
}

// Only the read-only summary is exercised. Every route is a local fixture.
// No interactive terminal is opened, even for the second, successful reply.
async function inventory(ctx, checks) {
  const { page, a, versions } = ctx
  const slot = { slot: 1, instance: 'a'.repeat(32), state: 'active', confirmedAt: 1720000000000 }
  a.terminalSlots = [slot]
  const sockets = []
  const requests = []
  await page.routeWebSocket('**/api/v2/terminal', (socket) => {
    sockets.push(socket)
    socket.onMessage((raw) => requests.push({ socket, raw }))
  })
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').click()
  const panel = commonSessionActions(await openSessionMenu(page))
  await panel.waitFor()
  const button = panel.locator('.terminal-summary')
  const previous = await button.innerText()
  assert.match(previous, /运行中.*上次确认/)
  assert.equal(sockets.length, 0)
  checks.push('last-confirmed')
  async function inspect(index, reply) {
    await button.click()
    await button.filter({ hasText: /正在核对终端/ }).waitFor()
    assert.ok(await button.isDisabled())
    await until(() => requests.length > index)
    const { socket, raw } = requests[index]
    assert.equal(socket, sockets[index])
    assert.equal(typeof raw, 'string')
    const frame = JSON.parse(raw)
    assert.deepEqual(Object.keys(frame).sort(), ['epoch', 'pageId', 'targetId', 'threadId', 'type'])
    assert.equal(frame.type, 'inspect')
    assert.equal(frame.targetId, 'east')
    assert.equal(frame.epoch, versions.east.epoch)
    assert.equal(frame.threadId, 'shared')
    socket.send(JSON.stringify(reply))
  }
  await inspect(0, { type: 'inventory' })
  await button.filter({ hasText: /状态未知/ }).waitFor()
  await page.getByText('终端状态未知，已保留上次记录。').waitFor()
  assert.equal(await button.innerText(), previous.replace('运行中', '状态未知'))
  assert.ok(await button.isEnabled())
  checks.push('missing-slots-retained')
  await inspect(1, {
    type: 'inventory',
    slots: [{ ...slot, state: 'idle', confirmedAt: slot.confirmedAt + 60_000 }],
  })
  await button.filter({ hasText: /前台空闲/ }).waitFor()
  assert.ok(await button.isEnabled())
  assert.doesNotMatch(await button.innerText(), /状态未知/)
  checks.push('retry-recovered')
  assert.equal(requests.length, 2)
  assert.equal(sockets.length, 2)
  assert.equal(await page.getByRole('region', { name: 'SSH 终端' }).count(), 0)
  assert.ok(!ctx.assetServer.requests.some(({ path }) => path.includes('SshTerminal')))
  checks.push('two-inspections-only')
}

for (const [id, probe, options] of [
  ['E05', transcript, { holdVersions: () => true, viewport: { width: 390, height: 844 } }],
  ['T07', inventory, { terminal: true, viewport: { width: 1280, height: 800 } }],
]) {
  const row = { id, engine, version: null, checks: [], passed: false }
  try {
    await withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      row.version = page.context().browser().version()
      page.setDefaultTimeout(6500)
      ctx.updateAttention(false, undefined, false)
      await probe(ctx, row.checks)
      assert.ok(ctx.assetServer.requests.some(({ path }) => /^\/assets\/.+\.js$/.test(path)))
      assert.equal(ctx.commandWrites.length, 0)
      assert.equal(ctx.lifecycleWrites.length, 0)
      assert.equal(ctx.interactionWrites.length, 0)
      row.checks.push('assets-no-actions')
    }, options)
    row.passed = true
  } catch (error) {
    // The private engine log is never copied to a published report.
    console.error(error)
    process.exitCode = 1
  }
  console.log('INT message ' + JSON.stringify(row))
}
