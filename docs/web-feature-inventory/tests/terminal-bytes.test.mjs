import { assert, test } from './harness.mjs'
import { terminal, openReady } from './terminal-fixture.mjs'
import { tick } from './workbench.mjs'

test('xterm 鼠标模式产生的原始字节从独立数据通道送出', () =>
  terminal(async (ctx) => {
    await openReady(ctx)
    const { panel, last, p, binary } = ctx
    last().send(Buffer.from('\x1b[?1000hmouse-ready'))
    await panel.locator('.xterm-rows').filter({ hasText: 'mouse-ready' }).waitFor()
    const screen = panel.locator('.xterm-screen')
    await screen.click({ position: { x: 6, y: 6 } })
    const until = AbortSignal.timeout(2000)
    while (!until.aborted && binary.length < 2) await tick(p)
    // CHECK term-binary
    assert.deepEqual(
      binary.map((frame) => [...frame.subarray(0, 4)]),
      [
        [27, 91, 77, 32],
        [27, 91, 77, 35],
      ],
    )
  }))

test('仿真器消耗链接与剪贴板控制串，普通输出仍可见', () =>
  terminal(async (ctx) => {
    await openReady(ctx)
    const { panel, last, p } = ctx
    await p.evaluate(() => {
      window.writes = []
      Object.defineProperty(navigator, 'clipboard', {
        value: { writeText: async (s) => window.writes.push(s) },
      })
    })
    last().send(Buffer.from('\x1b]52;c;c2FtcGxl\x07\x1b]8;;https://example.invalid/\x07展示文字\x1b]8;;\x07'))
    await panel.locator('.xterm-rows').filter({ hasText: '展示文字' }).waitFor()
    // CHECK term-text-safe
    assert.deepEqual([await p.evaluate(() => window.writes), await panel.getByRole('link').count()], [[], 0])
  }))
