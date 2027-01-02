import { test, button, assert } from './harness.mjs'
import { openReady, terminal } from './terminal-fixture.mjs'
import { phone, tick } from './workbench.mjs'

for (const mobile of [false, true]) {
  test((mobile ? '手机' : '桌面') + '终端按钮的指针和兼容鼠标按下都取消默认行为，仅按下不发送字节', () =>
    terminal(
      async (ctx) => {
        await openReady(ctx)
        const { p, panel } = ctx
        const input = panel.locator(mobile ? '.native-input' : '.xterm-helper-textarea')
        if (mobile) {
          await button(panel, '系统键盘').tap()
          await button(panel, '更多按键').tap()
        } else await input.focus()
        for (const control of [
          button(panel, '恢复会话'),
          button(panel, '粘贴'),
          ...(mobile ? await panel.locator('.aux button').all() : [button(panel, '回车')]),
        ]) {
          await control.waitFor()
          const cancelled = await control.evaluate((el) => {
            const before = document.activeElement
            const pointer = new PointerEvent('pointerdown', {
              bubbles: true,
              cancelable: true,
              pointerType: 'mouse',
              isPrimary: true,
              button: 0,
            })
            const compat = new MouseEvent('mousedown', { bubbles: true, cancelable: true, button: 0 })
            el.dispatchEvent(pointer)
            el.dispatchEvent(compat)
            return [pointer.defaultPrevented, compat.defaultPrevented, document.activeElement === before]
          })
          // CHECK terminal-compat-press
          assert.deepEqual(cancelled, [true, true, true])
        }
        await tick(p)
        assert.equal(ctx.binary.length, 0)
        assert.equal(ctx.openFrames().length, 1)
      },
      mobile ? phone : {},
    ),
  )
}

test('手机原生复制只接受同一显示区的非空选区，软折行不插入换行', () =>
  terminal(async (ctx) => {
    await openReady(ctx)
    const { p, panel } = ctx
    const sample = 'prefix ' + 'text-'.repeat(19)
    ctx.last().send(Buffer.from(sample + '\r\nlast-line'))
    await panel.getByText('last-line', { exact: false }).first().waitFor()
    await tick(p)
    const copied = await panel.locator('.xterm-rows').evaluate((rows) => {
      const visible = [...rows.children].filter((r) => r.textContent.trim())
      const start = visible.find((r) => r.textContent.startsWith('prefix'))
      const end = visible.find((r) => r.textContent.includes('last-line'))
      const selection = getSelection()
      const copy = (kind) => {
        selection.removeAllRanges()
        const r = document.createRange()
        r.setStart(start, 0)
        if (kind === 'outside') r.setEndAfter(rows)
        else if (kind === 'entire') r.setEnd(end, end.childNodes.length)
        else if (kind !== 'empty') {
          const walker = document.createTreeWalker(end, NodeFilter.SHOW_TEXT)
          let remaining = 'last-line'.length,
            node
          while ((node = walker.nextNode())) {
            if (remaining <= node.length) {
              r.setEnd(node, remaining)
              break
            }
            remaining -= node.length
          }
        }
        selection.addRange(r)
        const event = new ClipboardEvent('copy', {
          bubbles: true,
          cancelable: true,
          clipboardData: kind === 'no-data' ? null : new DataTransfer(),
        })
        start.dispatchEvent(event)
        selection.removeAllRanges()
        return [event.defaultPrevented, event.clipboardData?.getData('text/plain') ?? '']
      }
      return {
        count: visible.length,
        good: copy('valid'),
        whole: copy('entire'),
        end: end.textContent,
        other: ['empty', 'outside', 'no-data'].map(copy),
      }
    })
    assert.ok(copied.count >= 3)
    // CHECK terminal-rows-copied
    assert.deepEqual(copied.good, [true, sample + '\nlast-line'])
    // CHECK terminal-rows-whole
    assert.deepEqual(copied.whole, [true, sample + '\n' + copied.end])
    // CHECK terminal-rows-passthrough
    assert.deepEqual(copied.other, Array(3).fill([false, '']))
    assert.equal(ctx.binary.length, 0)
  }, phone))
