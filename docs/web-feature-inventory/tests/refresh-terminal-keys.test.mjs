import { assert, button, test } from './harness.mjs'
import { phone, tick } from './workbench.mjs'
import { openReady, terminal } from './terminal-fixture.mjs'

const pages = [
  ['qwertyuiop', 'asdfghjkl', 'zxcvbnm.'],
  ['QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM.'],
  ['1234567890', '#":;()$&@', ".,?!'|_="],
  ['[]{}<>^%+=', '_~\\|:;\u0060#$', '?!&*(),"'],
]

async function settle(ctx, n) {
  const timeout = AbortSignal.timeout(3000)
  while (ctx.binary.length < n && !timeout.aborted) await tick(ctx.p)
  return ctx.binary.map((b) => Buffer.from(b).toString())
}
const tap = async (panel, ...names) => {
  for (const name of names) await button(panel, name).tap()
}

test('命令键盘四个页面逐行逐键核对触摸位置、大小写及发送字节', () =>
  terminal(async (ctx) => {
    const { panel, binary, openFrames } = ctx
    await openReady(ctx)
    await tap(panel, '命令键盘')
    const rows = panel.locator('.keys .line:not(.bottom)')
    const characters = rows.locator('button:not(.special)')
    for (const [page, layout] of pages.entries()) {
      if (page === 1) await tap(panel, '大写')
      if (page === 2) await tap(panel, '123')
      if (page === 3) await tap(panel, '更多符号')
      for (const [i, row] of layout.entries()) {
        if (page === 1 && i) await tap(panel, '大写')
        const letters = rows.nth(i).locator('button:not(.special)')
        // CHECK refresh-term-key-layout
        assert.deepEqual(
          (await letters.allTextContents()).map((v) => v.trim()),
          Array.from(row),
        )
        for (const [j, char] of Array.from(row).entries()) {
          if (page === 1 && j) await tap(panel, '大写')
          await letters.nth(j).tap()
          // CHECK refresh-term-key-char
          assert.deepEqual(await settle(ctx, 1), [char], String([page, i, j, char]))
          binary.length = 0
          if (page === 1) {
            // CHECK refresh-term-key-once
            assert.equal(await button(panel, '大写').getAttribute('aria-pressed'), 'false')
          }
          if (page === 3) {
            // CHECK refresh-term-key-sticky
            assert.equal(await button(panel, '更多符号').getAttribute('aria-pressed'), 'true')
          }
        }
      }
    }
    await tap(panel, '更多符号')
    // CHECK refresh-term-symbol-back
    assert.equal(await characters.first().innerText(), '1')
    await tap(panel, '更多符号', 'ABC')
    assert.equal(await characters.first().innerText(), 'q')
    await tap(panel, '大写', '123')
    // CHECK refresh-term-symbol-reset
    assert.equal(await button(panel, '更多符号').getAttribute('aria-pressed'), 'false')
    await tap(panel, 'ABC', '大写', '大写')
    // CHECK refresh-term-lower-return
    assert.equal(await characters.first().innerText(), 'q')
    assert.equal(openFrames().length, 1)
    assert.equal(await panel.locator('.native-input:focus').count(), 0)
  }, phone))

test('命令键盘一次性 Ctrl 的逐键映射，字母 V 读取纯文本并遵守粘贴确认', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    await p.evaluate(() => {
      window.reads = 0
      Object.defineProperty(navigator, 'clipboard', {
        value: { readText: async () => (++window.reads === 1 ? '示例' : '两\n行') },
      })
    })
    await tap(panel, '命令键盘')
    for (const [page, layout] of pages.entries()) {
      if (page === 2) await tap(panel, '123')
      if (page === 3) await tap(panel, '更多符号')
      for (const char of Array.from(layout.join('')).filter((c) => /[a-zA-Z@[\]\\^_]/.test(c))) {
        if (page === 1) await tap(panel, '大写')
        await tap(panel, 'Ctrl', char)
        if (char === 'V') {
          const dialog = panel.getByRole('dialog', { name: '确认粘贴' })
          await dialog.waitFor()
          // CHECK refresh-term-key-V
          assert.equal(await dialog.locator('pre').textContent(), '两\n行')
          await button(dialog, '取消').tap()
          assert.equal(binary.length, 0)
        } else {
          const expected = char === 'v' ? '示例' : String.fromCharCode(char.charCodeAt(0) & 31)
          // CHECK refresh-term-key-control
          assert.deepEqual(await settle(ctx, 1), [expected], String([page, char]))
          binary.length = 0
        }
        // CHECK refresh-term-key-control-reset
        assert.equal(await button(panel, 'Ctrl').getAttribute('aria-pressed'), 'false')
      }
    }
    assert.equal(await p.evaluate(() => window.reads), 2)
    await tap(panel, 'Ctrl', '+', 'ABC', 'Ctrl', '空格')
    // CHECK refresh-term-key-control-other
    assert.deepEqual(await settle(ctx, 2), ['+', ' '])
  }, phone))

test('命令行的方向与编辑键、修饰切换、回车和更多按键均只作用于当前面板', () =>
  terminal(async (ctx) => {
    const { panel, binary } = ctx
    await openReady(ctx)
    await tap(panel, '命令键盘', '更多按键')
    const more = button(panel, '更多按键')
    // CHECK refresh-term-command-more
    assert.equal(await more.getAttribute('aria-expanded'), 'true')
    for (const [key, wire] of [
      ['Esc', '\x1b'],
      ['Tab', '\t'],
      ['←', '\x1b[D'],
      ['↑', '\x1b[A'],
      ['↓', '\x1b[B'],
      ['→', '\x1b[C'],
      ['Ctrl+C', '\x03'],
      ['Home', '\x1b[H'],
      ['End', '\x1b[F'],
      ['退格', '\x7f'],
      ['/', '/'],
      ['-', '-'],
      ['空格', ' '],
      ['回车', '\r'],
    ]) {
      await tap(panel, key)
      // CHECK refresh-term-command-shortcut
      assert.deepEqual(await settle(ctx, 1), [wire], key)
      binary.length = 0
      assert.equal(await panel.locator('.terminal-keyboard.command').count(), 1)
    }
    for (const key of ['Ctrl', 'Alt']) {
      const mode = button(panel, key)
      await mode.tap()
      // CHECK refresh-term-command-modifier-on
      assert.equal(await mode.getAttribute('aria-pressed'), 'true')
      await mode.tap()
      // CHECK refresh-term-command-modifier-off
      assert.equal(await mode.getAttribute('aria-pressed'), 'false')
    }
    await tap(
      panel,
      'Ctrl',
      'Alt',
      'q',
      'b',
      'Alt',
      'Ctrl',
      'x',
      'Alt',
      'Esc',
      'Alt',
      'Ctrl+C',
      'Alt',
      '回车',
    )
    // CHECK refresh-term-command-modifier-choice
    assert.deepEqual(await settle(ctx, 6), ['\x1bq', 'b', '\x18', '\x1b\x1b', '\x03', '\r'])
    binary.length = 0
    await tap(panel, 'Ctrl', '更多按键')
    // CHECK refresh-term-command-close-ctrl
    assert.deepEqual(
      [await more.getAttribute('aria-expanded'), await button(panel, 'Ctrl').getAttribute('aria-pressed')],
      ['false', 'true'],
    )
    await tap(panel, '更多按键', 'Alt', '更多按键', 'x')
    // CHECK refresh-term-command-close-alt
    assert.deepEqual(await settle(ctx, 1), ['x'])
    await tap(panel, '大写', '↑', '退格')
    // CHECK refresh-term-command-caps-wait
    assert.equal(await button(panel, '大写').getAttribute('aria-pressed'), 'true')
    await tap(panel, '/')
    // CHECK refresh-term-command-caps-slash
    assert.equal(await button(panel, '大写').getAttribute('aria-pressed'), 'false')
    await tap(panel, '大写', '收起键盘')
    // CHECK refresh-term-fold-command
    assert.equal(await panel.locator('.terminal-keyboard.read').count(), 1)
    assert.deepEqual(await settle(ctx, 4), ['x', '\x1b[A', '\x7f', '/'])
  }, phone))

test('阅读与系统键盘的主按键、附加行和面板焦点变化', () =>
  terminal(async (ctx) => {
    const { panel, p, binary } = ctx
    await openReady(ctx)
    const keyboard = panel.getByRole('group', { name: '终端按键' })
    const field = panel.getByLabel('终端输入', { exact: true })
    const focused = () => field.evaluate((el) => document.activeElement === el)
    // CHECK refresh-term-view-mode
    assert.deepEqual(
      (await keyboard.locator('button').allTextContents()).map((v) => v.trim()),
      ['Esc', 'Tab', '↑', '↓', '回车', '命令键盘', '系统键盘'],
    )
    await panel.locator('.screen').tap()
    assert.equal(await focused(), false)
    await tap(panel, '系统键盘')
    // CHECK refresh-term-focus-system
    assert.equal(await focused(), true)
    await panel.locator('.screen').tap()
    // CHECK refresh-term-tap-system
    assert.equal(await focused(), true)
    await tap(panel, '更多按键')
    // CHECK refresh-term-system-more
    assert.deepEqual(
      (await keyboard.locator('.aux').first().locator('button').allTextContents()).map((v) => v.trim()),
      ['Ctrl+C', 'Alt', '←', '→', 'Home', 'End'],
    )
    await tap(panel, 'Home', 'End', 'Alt', '更多按键')
    // CHECK refresh-term-system-close-alt
    assert.equal(await button(panel, '更多按键').getAttribute('aria-expanded'), 'false')
    await p.keyboard.insertText('x')
    // CHECK refresh-term-system-home-end
    assert.deepEqual(await settle(ctx, 3), ['\x1b[H', '\x1b[F', 'x'])
    await tap(panel, '更多按键', 'Ctrl', '更多按键')
    // CHECK refresh-term-system-close-ctrl
    assert.equal(await button(panel, 'Ctrl').getAttribute('aria-pressed'), 'true')
    await tap(panel, '命令键盘')
    // CHECK refresh-term-to-command
    assert.deepEqual(
      [await focused(), await button(panel, 'Ctrl').getAttribute('aria-pressed')],
      [false, 'false'],
    )
    await tap(panel, '123', '更多符号', '更多按键', 'Alt', '系统键盘')
    // CHECK refresh-term-to-system
    assert.deepEqual(
      [await focused(), await button(panel, '更多按键').getAttribute('aria-expanded')],
      [true, 'false'],
    )
    await tap(panel, '收起键盘')
    // CHECK refresh-term-fold-system
    assert.deepEqual([await focused(), await keyboard.locator('.aux').count()], [false, 1])
    await tap(panel, '命令键盘')
    assert.equal(await button(panel, 'q').count(), 1)
    assert.equal(binary.length, 3)
  }, phone))
