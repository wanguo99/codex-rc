import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const desktop = 'fixture-desktop'
const phone = 'fixture-phone'

test(
  'W23-003–004,040,042,059,066,115,120,246,349: a second device resumes the exact slot, syncs status and detaches on revocation',
  { timeout: 40000 },
  () =>
    withWorkspaceFixture(
      async (desk) =>
        withWorkspaceFixture(
          async (mobile) => {
            const slot = { slot: 1, instance: 'd'.repeat(32), state: 'idle', confirmedAt: 1720000000000 }
            const opens = []
            const firstByte = Promise.withResolvers()

            async function client(ctx, device) {
              const { page } = ctx
              page.setDefaultTimeout(8000)
              const actions = []
              const detached = Promise.withResolvers()
              let endpoint,
                bytes = 0
              await page.routeWebSocket('**/api/v2/terminal', (ws) => {
                ws.onMessage((data) => {
                  if (typeof data !== 'string') {
                    bytes += data.length
                    firstByte.resolve()
                    return
                  }
                  const frame = JSON.parse(data)
                  if (frame.type !== 'resize') actions.push(frame.type)
                  if (frame.type === 'open') {
                    endpoint = ws
                    opens.push(frame)
                    ws.send(
                      JSON.stringify({
                        type: 'ready',
                        user: 'fixture',
                        host: 'fixture.invalid',
                        port: 22,
                        slot: 1,
                        persistent: true,
                        inspect: true,
                        resumed: !!frame.instance,
                        instances: { 1: slot.instance },
                      }),
                    )
                    ws.send(JSON.stringify({ type: 'inventory', slots: [slot] }))
                  } else if (frame.type === 'inspect') {
                    if (device === phone) {
                      slot.state = 'active'
                      slot.confirmedAt++
                    }
                    ws.send(JSON.stringify({ type: 'inventory', slots: [slot] }))
                  } else if (frame.type === 'close') {
                    detached.resolve()
                  }
                })
              })
              await page.addInitScript((id) => {
                const Native = window.WebSocket
                window.terminalBindings = []
                window.WebSocket = class extends Native {
                  constructor(url, protocols) {
                    super(url, protocols)
                    if (new URL(url, location.href).pathname === '/api/v2/terminal') {
                      window.terminalBindings.push(
                        protocols?.length === 2 &&
                          protocols[0] === 'codex-rc-terminal-v1' &&
                          protocols[1] === 'device.' + id,
                      )
                    }
                  }
                }
              }, device)
              ctx.updateAttention(false, undefined, false)
              await loginWorkspace(ctx)
              await ctx.sessionRow('项目 A').locator('.thread-row').click()
              assert.deepEqual(actions, [])
              await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
              const pane = page.getByRole('region', { name: 'SSH 终端' })
              const button = (name) => pane.getByRole('button', { name, exact: true })
              if (device === phone) await button('终端 1 管理').tap()
              const summary = pane.locator('summary')
              await summary.filter({ hasText: '前台空闲' }).waitFor()
              return {
                pane,
                button,
                summary,
                actions,
                link: () => endpoint,
                bytes: () => bytes,
                detached: detached.promise,
                bindings: () => page.evaluate(() => window.terminalBindings),
              }
            }
            const first = await client(desk, desktop)
            await first.pane.locator('.xterm-helper-textarea').focus()
            await desk.page.keyboard.press('x')
            await firstByte.promise
            assert.equal(first.bytes(), 1)
            await first.link().close()
            await first.button('接回终端').waitFor()
            assert.deepEqual(first.actions, ['open'])
            mobile.a.terminalSlots = [{ ...slot }]
            const second = await client(mobile, phone)
            assert.equal(await second.pane.getByText('已接回持久终端', { exact: true }).isVisible(), true)
            assert.equal(opens.length, 2)
            assert.deepEqual(
              opens.map((frame) => [frame.slot, frame.instance]),
              [
                [0, undefined],
                [1, slot.instance],
              ],
            )
            assert.notEqual(opens[0].pageId, opens[1].pageId)
            for (const name of ['targetId', 'threadId', 'epoch']) assert.equal(opens[0][name], opens[1][name])
            await second.button('刷新终端状态').tap()
            await second.summary.filter({ hasText: '运行中' }).waitFor()
            await first.button('刷新终端状态').click()
            await first.summary.filter({ hasText: '运行中' }).waitFor()
            assert.equal(await first.button('粘贴').isDisabled(), true)
            assert.deepEqual(first.actions, ['open', 'inspect'])
            assert.deepEqual(second.actions, ['open', 'inspect'])
            second.link().send(JSON.stringify({ type: 'error', code: 'changed' }))
            await second.pane.waitFor({ state: 'hidden' })
            await second.detached
            assert.deepEqual(second.actions, ['open', 'inspect', 'close'])
            await first.button('接回终端').click()
            await first.pane.getByText('已接回持久终端', { exact: true }).waitFor()
            assert.deepEqual([opens[2].slot, opens[2].instance], [1, slot.instance])
            assert.equal(await first.button('粘贴').isEnabled(), true)
            desk.targets.find((row) => row.id === 'east').configRevision++
            desk.versions.east.epoch = 'fixture-next-connection'
            desk.versions.east.revision++
            desk.publish()
            await first.pane.waitFor({ state: 'hidden' })
            await first.detached
            assert.deepEqual(first.actions, ['open', 'inspect', 'open', 'close'])
            assert.deepEqual(await first.bindings(), [true, true, true])
            assert.deepEqual(await second.bindings(), [true])
            assert.deepEqual([first.bytes(), second.bytes()], [1, 0])
            assert.deepEqual([desk.commandWrites, mobile.commandWrites], [[], []])
          },
          { terminal: true, hasTouch: true, viewport: { width: 390, height: 820 }, deviceId: phone },
        ),
      { terminal: true, deviceId: desktop },
    ),
)
