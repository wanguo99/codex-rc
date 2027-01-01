import { assert, button, test } from './harness.mjs'
import { phone, tick } from './workbench.mjs'
import { terminal, openReady } from './terminal-fixture.mjs'

test('手机外接键盘的标准粘贴先被捕获，Ctrl Alt V 到达文本框后按控制字符处理', () =>
  terminal(async (ctx) => {
    await openReady(ctx)
    const input = ctx.panel.getByLabel('终端输入')
    await button(ctx.panel, '系统键盘').tap()
    const caught = await input.evaluate((el) => {
      const keys = []
      el.addEventListener('keydown', (e) =>
        keys.push([e.key, e.ctrlKey, e.altKey, e.metaKey, e.shiftKey, e.defaultPrevented]),
      )
      const run = (extra) =>
        el.dispatchEvent(
          new KeyboardEvent('keydown', { key: 'V', code: 'KeyV', bubbles: true, cancelable: true, ...extra }),
        )
      run({ ctrlKey: true, shiftKey: true })
      run({ metaKey: true, shiftKey: true })
      run({ ctrlKey: true, altKey: true })
      return keys
    })
    // CHECK late-terminal-paste-variant
    assert.deepEqual(caught, [['V', true, true, false, false, true]])
    const timeout = AbortSignal.timeout(3000)
    while (!ctx.text() && !timeout.aborted) await tick(ctx.p)
    // CHECK late-terminal-alt-v
    assert.equal(ctx.text(), '\x16')
  }, phone))
