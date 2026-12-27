import { assert, button, test } from './harness.mjs'
import { phone, tick } from './workbench.mjs'
import { terminal, openReady, managed, send, slot } from './terminal-fixture.mjs'

test('断线终端核对时切换到另一个槽位，取消旧只读连接，返回时重新允许核对', () =>
  terminal(
    async (ctx) => {
      const { p, panel, last, closed, messages, binary, openFrames } = ctx
      await openReady(ctx)
      await button(panel, '添加终端').click()
      await panel.getByRole('button', { name: '终端 2', pressed: true }).waitFor()
      send(last(), { type: 'error', code: 'slot' })
      await panel.getByText(/终端列表已变化/).waitFor()
      const refresh = button(panel, '刷新终端状态')
      await refresh.click()
      const waitFor = async (condition) => {
        const limit = AbortSignal.timeout(3500)
        while (!condition() && !limit.aborted) await tick(p)
        assert.ok(condition())
      }
      await waitFor(() => messages.some((item) => item.type === 'inspect' && item.targetId === 'east'))
      const probe = last()
      assert.ok(await refresh.isDisabled())
      await button(panel, '终端 1').click()
      await waitFor(() => closed.includes(probe))
      await button(panel, '终端 2').click()
      // CHECK proof-late-terminal-switch-inspect
      assert.ok(await refresh.isEnabled())
      assert.equal(await panel.getByText(/状态未知/).count(), 0)
      assert.equal(openFrames().length, 2)
      assert.deepEqual(binary, [])
    },
    {},
    (ws, f) => {
      if (f.type === 'open') managed(ws, f.slot || 1, f.slot ? [slot(1), slot(2)] : [slot(1)])
    },
  ))

test('手机终端逐次响应可视视口位移和键盘高度变化，缺少可视视口时采用窗口尺寸', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    const rect = () =>
      panel.evaluate((el) => {
        const { left, top, width, height } = el.getBoundingClientRect()
        return [left, top, width, height].map(Math.round)
      })
    await p.evaluate(() => {
      const v = window.visualViewport
      for (const [key, value] of Object.entries({ offsetLeft: 7, offsetTop: 12, width: 362, height: 690 }))
        Object.defineProperty(v, key, { configurable: true, value })
      v.dispatchEvent(new Event('scroll'))
    })
    await tick(p)
    // CHECK proof-late-terminal-offset
    assert.deepEqual(await rect(), [7, 12, 362, 690])
    await p.evaluate(() => {
      const v = window.visualViewport
      Object.defineProperty(v, 'height', { configurable: true, value: 341 })
      v.dispatchEvent(new Event('resize'))
    })
    await tick(p)
    // CHECK proof-late-terminal-keyboard
    assert.deepEqual(await rect(), [7, 12, 362, 341])
    await p.evaluate(() => {
      Object.defineProperty(window, 'visualViewport', { configurable: true, value: undefined })
      window.dispatchEvent(new Event('resize'))
    })
    await tick(p)
    // CHECK proof-late-terminal-fallback
    assert.deepEqual(await rect(), [0, 0, 390, 820])
    assert.deepEqual(binary, [])
  }, phone))
