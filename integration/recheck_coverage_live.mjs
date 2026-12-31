// Exercise the real page with a synthetic workspace. Never connects to an RC instance.
import assert from 'node:assert/strict'
import { setTimeout as delay } from 'node:timers/promises'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

assert.equal(process.env.HOME, '/r')
assert.equal(process.env.TMPDIR, '/r')
const variants = [
  ['W22-040', ({ subscription }) => ({ subscription: subscription + 1 })],
  ['W22-041', () => ({ targetId: 'west' })],
  ['W22-042', () => ({ epoch: 'other-epoch' })],
  ['W22-043', () => ({ threadId: 'other-thread' })],
]

for (const [view, viewport] of [
  ['desktop', { width: 1280, height: 800 }],
  ['touch', { width: 390, height: 844 }],
]) {
  const row = { engine, view, version: null, checks: [], passed: false, pageErrors: 0 }
  try {
    await withWorkspaceFixture(
      async (ctx) => {
        const { controls, page } = ctx
        page.setDefaultTimeout(6500)
        page.on('pageerror', () => row.pageErrors++)
        row.version = page.context().browser().version()
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await ctx.sessionRow('项目 A').locator('.thread-row').click()
        await controls.waitForLiveSelection('east', 'shared')
        const socket = controls.eventSocket
        let selected = controls.liveSelection
        assert.equal(selected.scope.epoch, ctx.versions.east.epoch)
        const pane = page.locator('.transcript')
        await pane.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await page.evaluate(() => {
          window.misplaced = false
          new MutationObserver((changes) => {
            for (const r of changes) {
              if (
                [
                  r.oldValue,
                  r.target.textContent,
                  ...[...r.addedNodes, ...r.removedNodes].map((n) => n.textContent),
                ].some((v) => v?.includes('错位正文'))
              )
                window.misplaced = true
            }
          }).observe(document.body, {
            childList: true,
            subtree: true,
            characterData: true,
            characterDataOldValue: true,
          })
        })
        const send = (text, override = {}) =>
          socket.send(
            JSON.stringify({
              type: 'transcript.live',
              schemaVersion: 2,
              subscription: selected.subscription,
              targetId: selected.scope.target,
              epoch: selected.scope.epoch,
              threadId: selected.scope.threadId,
              reset: true,
              turns: [
                {
                  id: 'turn',
                  status: 'inProgress',
                  items: [{ id: 'streamed-reply', type: 'agentMessage', status: 'inProgress', text }],
                },
              ],
              ...override,
            }),
          )
        let expected = '合法正文'
        const show = async () => {
          send(expected)
          await pane.getByText(expected, { exact: true }).waitFor()
          assert.equal(await page.evaluate(() => window.misplaced), false)
          assert.equal(controls.liveSelection, selected)
          assert.equal(controls.eventSocket, socket)
        }
        await show()
        row.checks.push('baseline')
        for (const [id, override] of variants) {
          // The valid successor on the same ordered channel is the observation barrier.
          send(expected + '错位正文', override(selected))
          expected += id
          await show()
          row.checks.push(id)
        }
        // Unlike an out-of-scope frame, this same-scope corrupt payload must trigger a single repair.
        send('', { turns: null })
        const signal = AbortSignal.timeout(6500)
        while (controls.liveSelection === selected) await delay(20, undefined, { signal })
        const before = selected
        selected = controls.liveSelection
        assert.equal(selected.subscription, before.subscription + 1)
        assert.deepEqual(selected.scope, before.scope)
        send('', { turns: null })
        send(expected + '错位正文', { reset: false })
        send(expected + '错位正文', { subscription: before.subscription })
        expected += '修复'
        await show()
        row.checks.push('W22-044')
        assert.ok(ctx.assetServer.requests.some(({ path }) => /^\/assets\/.+\.js$/.test(path)))
        for (const writes of [ctx.commandWrites, ctx.lifecycleWrites, ctx.interactionWrites]) {
          assert.equal(writes.length, 0)
        }
        assert.equal(row.pageErrors, 0)
        row.checks.push('no-actions')
      },
      { viewport, hasTouch: view === 'touch' },
    )
    row.passed = true
  } catch (error) {
    console.error(error)
    process.exitCode = 1
  }
  console.log('INT scope ' + JSON.stringify(row))
}
