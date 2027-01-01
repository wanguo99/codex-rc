import { assert, button, focused, test } from '../harness.mjs'
import { tick } from '../workbench.mjs'
import { instance, openReady, ready, send, slot, terminal } from '../terminal-fixture.mjs'

test('就绪前和就绪后超限的二进制输出都不进入终端，关闭旧通道且不自动重连', () =>
  terminal(
    async ({ closed, header, last, messages, openFrames, p, panel }) => {
      const rows = panel.locator('.xterm-rows')
      const paste = button(panel, '粘贴')
      for (const early of [true, false]) {
        await header.click()
        await rows.waitFor()
        const until = AbortSignal.timeout(4000)
        while (openFrames().length < (early ? 1 : 2) && !until.aborted) await tick(p)
        const ws = last()
        if (early) {
          await panel.getByText('连接中', { exact: true }).waitFor()
          // CHECK path-terminal-connecting
          assert.ok(await paste.isDisabled())
          assert.ok(await button(panel, '回车').isDisabled())
        } else {
          ready(ws)
          await panel.getByText('tester@host.invalid:22').waitFor()
          ws.send(Buffer.from('retained'))
          await rows.filter({ hasText: 'retained' }).waitFor()
          assert.ok(await paste.isEnabled())
        }
        const before = (await rows.textContent()).trim()
        const payload = Buffer.alloc(early ? 8 : 1048577)
        payload.write('rejected')
        ws.send(payload)
        await panel.getByText(/终端连接数或请求频率已达上限/).waitFor()
        const closedAt = AbortSignal.timeout(4000)
        while (!closed.includes(ws) && !closedAt.aborted) await tick(p)
        await tick(p)
        const visible = (await rows.textContent()).trim()
        const expected = early ? 1 : 2
        // CHECK path-terminal-closed
        assert.ok(closed.includes(ws))
        assert.equal(messages.filter((f) => f.type === 'close').length, expected)
        assert.equal(openFrames().length, expected)
        assert.ok(await paste.isDisabled())
        // CHECK path-terminal-discard
        assert.equal(visible, before)
        assert.equal(visible, early ? '' : 'retained')
        await button(panel, '关闭').click()
        await panel.waitFor({ state: 'hidden' })
        await tick(p)
        // CHECK path-terminal-focus
        assert.ok(await focused(header))
        // CHECK path-terminal-dismiss
        assert.equal(messages.filter((f) => f.type === 'close').length, expected)
      }
    },
    {},
    () => {},
  ))

test('单独收到槽位清单时更新会话菜单，未调用主动核对或打开第二个窗口', () =>
  terminal(
    async (ctx) => {
      await openReady(ctx)
      const { panel, p, last, messages, openFrames } = ctx
      const reveal = async () => {
        await button(panel, '收起终端').click()
        await button(p, '当前会话更多操作').click()
        const summary = p.getByRole('region', { name: '常用操作' }).locator('.terminal-summary')
        await summary.waitFor()
        return summary
      }
      const resume = async () => {
        await button(p, '关闭会话管理').click()
        await ctx.header.click()
        await panel.waitFor()
      }
      const summary = await reveal()
      await summary.filter({ hasText: '状态未知' }).waitFor()
      // CHECK path-terminal-ready-label
      assert.equal(await summary.innerText(), '终端 · 状态未知')
      await resume()
      // CHECK path-terminal-ready-slot
      assert.equal(await button(panel, '终端 3').getAttribute('aria-pressed'), 'true')
      assert.equal(await button(panel, '终端 1').count(), 0)
      assert.equal(await button(panel, '终端 2').count(), 0)
      send(last(), { type: 'inventory', slots: [slot(3, 'idle'), slot(2, 'active')] })
      await reveal()
      await summary.filter({ hasText: /终端 ×2 · 运行中/ }).waitFor()
      await resume()
      // CHECK path-terminal-slot-added
      assert.equal(await button(panel, '终端 2').getAttribute('aria-pressed'), 'false')
      send(last(), {
        type: 'inventory',
        slots: [slot(3, 'idle'), slot(2, 'ended', 1700000000100)],
      })
      await reveal()
      await summary.filter({ hasText: /终端 ×1 · 前台空闲/ }).waitFor()
      // CHECK path-terminal-inventory
      assert.match(await summary.innerText(), /终端 ×1 · 前台空闲/)
      await resume()
      assert.equal(await button(panel, '终端 2').count(), 0)
      assert.equal(messages.filter((f) => f.type === 'inspect').length, 0)
      assert.equal(openFrames().length, 1)
    },
    {},
    (ws, frame) => {
      if (frame.type === 'open')
        ready(ws, { persistent: true, inspect: true, slot: 3, instances: { 3: instance(3) } })
    },
  ))
