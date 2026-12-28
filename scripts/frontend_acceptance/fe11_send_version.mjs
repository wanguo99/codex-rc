// Separate the send's control read from a cancelled background refresh,
// even if both GETs reached the browser before Playwright can route them.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

function trace() {
  const fetch = window.fetch.bind(window)
  const gates = (window.controlReads = {})
  window.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : input, location.href)
    const key = window.holdControl
    if (!key || !url.pathname.endsWith('/targets/east/threads/shared/control') || gates[key])
      return fetch(input, init)
    const gate = (gates[key] = { signal: init?.signal ?? input.signal })
    const reply = await fetch(input, init)
    const body = await reply.clone().json()
    gate.turn = body.thread.activeTurnId
    gate.version = body.inputVersion
    await new Promise((resolve) => (gate.release = resolve))
    return reply
  }
}
async function check(ctx, busy) {
  const { page, sessionRow, controls, versions, a, commandWrites } = ctx
  page.setDefaultTimeout(6000)
  await page.addInitScript(trace)
  await page.clock.install()
  ctx.updateAttention(false, undefined, false)
  const baseline = 'a'.repeat(64)
  const turn = 'current-active'
  const draft = '保持当前任务的合成输入'
  const setVersion = (inputVersion) => {
    controls.controlStatusOverride = { inputVersion, serialMessages: false }
  }
  setVersion(baseline)
  Object.assign(a, { status: 'active', activeTurnId: turn })
  await loginWorkspace(ctx)
  await sessionRow(a.title).locator('.thread-row').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const send = page.locator('button.send:enabled')
  const bubble = page.locator('.message.user').filter({ hasText: draft })
  await page.locator('.composer-stop:enabled').waitFor()
  await editor.fill(draft)
  await send.waitFor()
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
  const hold = (key) =>
    page.evaluate((id) => {
      window.holdControl = id
    }, key)
  const read = async (key) => {
    await page.waitForFunction((id) => !!window.controlReads[id]?.release, key)
    return page.evaluate((id) => {
      const { turn, version, signal } = window.controlReads[id]
      return [turn, version, signal.aborted]
    }, key)
  }
  const release = (key) => page.evaluate((id) => window.controlReads[id].release(), key)
  if (busy) {
    await hold('poll')
    versions.west.epoch = 'west-updated'
    ctx.publish()
    await page.clock.runFor(350)
    assert.deepEqual(await read('poll'), [turn, baseline, false])
  }
  // Delay the send's own GET only. Even with the clock paused a directory
  // already in flight can finish before Playwright dispatches the key.
  await editor.evaluate((node) =>
    node.addEventListener(
      'keydown',
      (event) => {
        if (event.key === 'Enter') window.holdControl = 'submit'
      },
      { once: true, capture: true },
    ),
  )
  setVersion(null)
  await editor.press('Enter')
  assert.deepEqual(await read('submit'), [turn, null, false])
  assert.equal(await page.locator('button.send[aria-busy=true]').count(), 1)
  if (busy) {
    assert.deepEqual(await read('poll'), [turn, baseline, true])
    await release('poll')
  }
  assert.deepEqual(commandWrites, [])
  setVersion(baseline)
  await release('submit')
  await page.getByText(/无法核对输入版本/).waitFor()
  await send.waitFor()
  assert.equal(await bubble.count(), 0)
  assert.equal(await editor.inputValue(), draft)
  assert.equal(await page.locator('.composer-stop:enabled').count(), 1)
  assert.deepEqual(commandWrites, [])
  const [reply] = await Promise.all([
    page.waitForResponse('**/targets/east/threads/shared/messages'),
    send.click(),
  ])
  assert.equal(reply.request().method(), 'POST')
  assert.ok(reply.ok())
  assert.equal(commandWrites.length, 1)
  const { body } = commandWrites[0]
  assert.deepEqual([body.text, body.expectedTurnId, body.inputVersion], [draft, turn, baseline])
  assert.deepEqual([ctx.interactionWrites, ctx.windowWrites], [[], []])
}
for (const busy of [false, true])
  test('W17-067 version missing on the verified send GET · background read ' + busy, () =>
    withWorkspaceFixture((ctx) => check(ctx, busy)),
  )
