import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'

const slot = {
  slot: 1,
  instance: 'a'.repeat(32),
  state: 'idle',
  confirmedAt: 1700000000000,
}
async function setup(ctx) {
  ctx.updateAttention(false, undefined, false)
  ctx.a.terminalSlots = [slot]
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await ctx.page.evaluate(() => {
    window.clipboardReads = 0
    const read = () => {
      window.clipboardReads++
      throw new Error('unexpected clipboard access')
    }
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { readText: read, read } })
  })
}

test('W23-087,206: pressing refresh preserves the focused terminal input and sends only inspect', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const controls = []
      let bytes = 0,
        opens = 0
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((message) => {
          if (typeof message !== 'string') {
            bytes += message.length
            return
          }
          const frame = JSON.parse(message)
          if (frame.type === 'open') {
            opens++
            ws.send(
              JSON.stringify({
                type: 'ready',
                user: 'fixture',
                host: 'host.invalid',
                port: 22,
                persistent: true,
                inspect: true,
                slot: 1,
                instances: { 1: slot.instance },
              }),
            )
            ws.send(JSON.stringify({ type: 'inventory', slots: [slot] }))
          } else if (frame.type !== 'resize') {
            controls.push(Object.keys(frame).sort().join(',') + ':' + frame.type)
            if (frame.type === 'inspect')
              ws.send(
                JSON.stringify({
                  type: 'inventory',
                  slots: [{ ...slot, state: 'active', confirmedAt: slot.confirmedAt + 1 }],
                }),
              )
          }
        })
      })
      await setup(ctx)
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
      const pane = page.getByRole('region', { name: 'SSH 终端' })
      await pane.locator('summary').filter({ hasText: '前台空闲' }).waitFor()
      const editor = pane.locator('.xterm-helper-textarea')
      const refresh = pane.getByRole('button', { name: '刷新终端状态' })
      await editor.focus()
      await refresh.hover()
      await page.mouse.down()
      assert.equal(await editor.evaluate((el) => document.activeElement === el), true)
      assert.deepEqual([await page.evaluate(() => window.clipboardReads), bytes, controls.length], [0, 0, 0])
      await page.mouse.up()
      await pane.locator('summary').filter({ hasText: '运行中' }).waitFor()
      assert.equal(await editor.evaluate((el) => document.activeElement === el), true)
      assert.deepEqual(
        [await page.evaluate(() => window.clipboardReads), bytes, opens, controls],
        [0, 0, 1, ['type:inspect']],
      )
      assert.deepEqual(ctx.commandWrites, [])
    },
    { terminal: true },
  ))

test('W23-016,027,030,032–034: a passive inspection rejects an interactive response and cannot open a pane', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const probes = []
      let chunks = 0,
        bytes = 0,
        closed = 0
      await page.route('**/assets/SshTerminal-*.js', (route) => {
        chunks++
        return route.abort()
      })
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onClose(() => closed++)
        ws.onMessage((message) => {
          if (typeof message !== 'string') {
            bytes += message.length
            return
          }
          const frame = JSON.parse(message)
          probes.push([
            frame.type,
            frame.targetId,
            frame.threadId,
            frame.epoch,
            /^[\da-f-]{36}$/.test(frame.pageId),
          ])
          ws.send(
            JSON.stringify(
              probes.length === 1
                ? { type: 'ready' }
                : {
                    type: 'inventory',
                    slots: [{ ...slot, state: 'active', confirmedAt: slot.confirmedAt + 1 }],
                  },
            ),
          )
        })
      })
      await setup(ctx)
      const region = commonSessionActions(await openSessionMenu(page))
      const button = region.locator('.terminal-summary')
      await button.filter({ hasText: '前台空闲' }).waitFor()
      assert.equal(probes.length, 0)
      await button.evaluate((target) => {
        target.click()
        target.click()
      })
      await button.filter({ hasText: '状态未知' }).waitFor()
      assert.equal(probes.length, 1)
      await button.click()
      await button.filter({ hasText: '运行中' }).waitFor()
      for (let attempt = 0; attempt < 100 && closed < 2; attempt++) await page.waitForTimeout(20)
      const expected = ['inspect', 'east', 'shared', 'east-epoch', true]
      assert.deepEqual(probes, [expected, expected])
      assert.deepEqual(
        [closed, chunks, bytes, await page.evaluate(() => window.clipboardReads)],
        [2, 0, 0, 0],
      )
      assert.deepEqual(ctx.commandWrites, [])
    },
    { terminal: true },
  ))
