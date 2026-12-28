import { check } from './check.mjs'

const base = '**/targets/east/threads/shared/'
const button = (p, name) => p.getByRole('button', { name, exact: true })
const draft = '保留输入和订阅'
const revision = (n) => String(n).repeat(32)
function frame(ctx, mode, id, reset = false) {
  const { scope, subscription } = ctx.controls.liveSelection
  ctx.controls.eventSocket.send(
    JSON.stringify({
      type: 'transcript.live',
      schemaVersion: 2,
      targetId: scope.target,
      threadId: scope.threadId,
      epoch: scope.epoch,
      subscription,
      reset,
      turns: [],
      collaboration: { mode, revision: id },
    }),
  )
}
function peerUpdate(ctx, mode, id) {
  Object.assign(ctx.a, { collaborationMode: mode, modeRevision: id })
  ctx.versions.east.revision += 3
  ctx.controls.eventSocket.send(
    JSON.stringify({ type: 'targets.changed', schemaVersion: 2, targets: ctx.versions }),
  )
  frame(ctx, mode, id)
}
export async function peer(workbench, fixture) {
  const on = 'W19-337',
    off = 'W19-338',
    same = 'W19-339',
    stale = 'W19-340',
    bothOn = 'W19-534',
    bothOff = 'W19-535'
  const { sendLiveFrame } = await import('../../run/frontend/tests/live-transcript.mjs')
  await workbench(
    async (ctx) => {
      const { page: p, input, open, controls, versions, a, switching, commandWrites, reads } = ctx
      await open()
      await controls.waitForLiveSelection('east', 'shared')
      const panel = p.locator('.plan-window')
      const sender = p.locator('.composer-status input[type=checkbox]')
      const status = async (name) =>
        panel.getByRole('button', { name, exact: true }).and(panel.locator('button:enabled')).waitFor()
      const confirm = async () => {
        const reply = await p.waitForResponse(base + 'control')
        const { thread } = await reply.json()
        return [thread.collaborationMode, thread.modeRevision]
      }
      const mark = async (text) => {
        sendLiveFrame(controls, false, [
          { id: 'turn', status: 'completed', items: [{ id: 'marker-' + text, type: 'agentMessage', text }] },
        ])
        await p.getByText(text, { exact: true }).waitFor()
      }
      const current = () => controls.liveSelection.subscription
      const history = () => reads.filter((url) => url.includes('/transcript')).length
      await input.fill(draft)
      frame(ctx, 'default', a.modeRevision, true)
      await button(p.locator('.chat-header'), '工作计划').click()
      await status('开启 Plan')
      const active = current(),
        pages = history(),
        directory = Promise.withResolvers()
      await p.route('**/targets/*/threads?*', async (route) => {
        await directory.promise
        await route.fallback()
      })
      const gate = Promise.withResolvers()
      try {
        for (const [id, both, mode, version] of [
          [on, bothOn, 'plan', 'c'],
          [off, bothOff, 'default', 'd'],
        ]) {
          const read = confirm()
          peerUpdate(ctx, mode, revision(version))
          const expected = mode === 'plan' ? '关闭 Plan' : '开启 Plan'
          await status(expected)
          check(
            id,
            [await read, await input.inputValue(), history(), current(), commandWrites, switching.writes],
            [[mode, revision(version)], draft, pages, active, [], []],
          )
          check(
            both,
            [
              await sender.isChecked(),
              await panel.locator('.plan-mode').innerText(),
              await panel.isVisible(),
            ],
            [mode === 'plan', expected, true],
          )
        }
        const previous = {
          targetId: 'east',
          epoch: versions.east.epoch,
          thread: { ...a },
          attachmentPending: false,
        }
        await p.route(
          base + 'control',
          async (route) => {
            await gate.promise
            await route.fulfill({ json: previous })
          },
          { times: 1 },
        )
        const waiting = p.waitForRequest(base + 'control')
        await p.evaluate(() => window.dispatchEvent(new Event('online')))
        await waiting
        peerUpdate(ctx, 'plan', revision('f'))
        await mark('计划模式比旧控制先到')
        gate.resolve()
        await status('关闭 Plan')
        check(
          stale,
          [await sender.isChecked(), await input.inputValue(), switching.writes],
          [true, draft, []],
        )
        const read = confirm()
        peerUpdate(ctx, 'plan', revision('1'))
        const result = await read
        await mark('第二次确认同一个模式')
        check(
          same,
          [result, await sender.isChecked(), current(), await input.inputValue()],
          [['plan', revision('1')], true, active, draft],
        )
        const fresh = confirm()
        frame(ctx, 'default', previous.thread.modeRevision)
        const kept = await fresh
        await status('关闭 Plan')
        check(
          stale,
          [kept, await sender.isChecked(), commandWrites, switching.writes],
          [['plan', revision('1')], true, [], []],
        )
        await button(panel, '关闭 Plan').click()
        await status('开启 Plan')
        check(
          stale,
          [
            switching.writes.map((w) => [w.collaborationMode, w.expectedModeRevision]),
            await input.inputValue(),
            commandWrites,
          ],
          [[['default', revision('1')]], draft, []],
        )
      } finally {
        gate.resolve()
        directory.resolve()
      }
    },
    {},
    async (ctx) => {
      await fixture(ctx)
      for (const version of Object.values(ctx.versions))
        Object.assign(version, { catalogRevision: 7, preferencesRevision: 0 })
      Object.assign(ctx.a, { proposalRevision: null })
      await ctx.page.route(base + 'details?*', (route) =>
        route.fulfill({
          json: { targetId: 'east', epoch: ctx.versions.east.epoch, threadId: 'shared', thread: ctx.a },
        }),
      )
    },
  )
}
