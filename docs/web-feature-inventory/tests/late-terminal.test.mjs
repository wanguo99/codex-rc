import { active, assert, button, test } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'
import { terminal, openReady, ready, systemPaste } from './terminal-fixture.mjs'

async function bytes(ctx, expected) {
  const timeout = AbortSignal.timeout(3000)
  while (ctx.text() !== expected && !timeout.aborted) await tick(ctx.p)
  assert.equal(ctx.text(), expected)
}

test('终端就绪后各悬停提示可独立核对，收起和断开分别恢复打开时的焦点', () =>
  terminal(async (ctx) => {
    const { panel, p, header, messages } = ctx
    await openReady(ctx)
    const hints = [
      [panel.locator('header strong'), 'tester@host.invalid:22'],
      [panel.locator('.tools span[title]'), '/demo'],
      [button(panel, '恢复会话'), '在空闲命令行直接执行当前会话的恢复命令'],
      [button(panel, '收起终端'), '收起终端，保持连接'],
      [button(panel, '最大化终端'), '最大化终端'],
    ]
    for (const [control, label] of hints) {
      await control.hover()
      // CHECK late-terminal-hover
      assert.equal(await control.getAttribute('title'), label)
    }
    await button(panel, '最大化终端').click()
    const restore = button(panel, '还原终端')
    await restore.hover()
    // CHECK late-terminal-hover-restore
    assert.equal(await restore.getAttribute('title'), '还原终端')
    await restore.click()
    await button(panel, '收起终端').click()
    // CHECK late-terminal-return-minimized
    await active(header)
    assert.equal(messages.filter((v) => v.type === 'close').length, 0)
    await header.click()
    await active(panel.locator('.xterm-helper-textarea'))
    await button(panel, '断开终端').click()
    await gone(panel)
    // CHECK late-terminal-return-closed
    await active(header)
    await tick(p)
    assert.equal(ctx.text(), '')
  }))

test('终端已接回显示持久状态，原焦点元素不在页面时不尝试聚焦已移除的元素', () =>
  terminal(
    async (ctx) => {
      const { p, panel, header } = ctx
      await openReady(ctx)
      const info = panel.locator('.tools span[title]')
      await info.hover()
      // CHECK late-terminal-hover-resumed
      assert.equal(await info.getAttribute('title'), '已接回持久终端')
      await header.evaluate((el) => {
        window.oldFocusCalls = 0
        el.focus = () => {
          oldFocusCalls++
        }
        el.remove()
      })
      await button(panel, '收起终端').click()
      await gone(panel)
      // CHECK late-terminal-origin-lost
      assert.equal(await p.evaluate(() => oldFocusCalls), 0)
      assert.equal(ctx.text(), '')
    },
    {},
    (ws, frame) => {
      if (frame.type === 'open')
        ready(ws, { resumed: true, persistent: true, slot: 1, instances: { 1: 'a'.repeat(32) } })
    },
  ))

test('手机外接键盘字母转为单个控制字符，粘贴快捷键走浏览器而 Meta 组合不按控制字母处理', () =>
  terminal(async (ctx) => {
    await openReady(ctx)
    const input = ctx.panel.getByLabel('终端输入')
    await button(ctx.panel, '系统键盘').tap()
    const initial = await input.evaluate((el) =>
      Array.from('abcdefghijklm', (key) =>
        el.dispatchEvent(
          new KeyboardEvent('keydown', { key, ctrlKey: true, bubbles: true, cancelable: true }),
        ),
      ),
    )
    // CHECK refresh-term-physical-m
    assert.equal(await ctx.panel.locator('.terminal-keyboard.read').count(), 1)
    await button(ctx.panel, '系统键盘').tap()
    const codes = await input.evaluate((el) => {
      const dispatch = (key, extra = {}) =>
        el.dispatchEvent(
          new KeyboardEvent('keydown', { key, ctrlKey: true, bubbles: true, cancelable: true, ...extra }),
        )
      return {
        keys: Array.from('nopqrstuvwxyz', (letter) => dispatch(letter)),
        upper: dispatch('Z'),
        meta: dispatch('k', { metaKey: true }),
        punctuation: dispatch('['),
        ime: dispatch('c', { isComposing: true }),
      }
    })
    const alphabet = Array.from({ length: 26 }, (_, i) => i + 1)
    // CHECK late-terminal-control-letter
    assert.deepEqual(
      [...initial, ...codes.keys],
      alphabet.map((n) => n === 22),
    )
    assert.equal(codes.upper, false)
    // CHECK late-terminal-control-except
    assert.ok(codes.meta && codes.punctuation && codes.ime)
    await bytes(ctx, String.fromCharCode(...alphabet.filter((n) => n !== 22), 26))
  }, phone))

test('手机辅助 Ctrl 处理各字母及符号，仅作用一次，输入 V 按剪贴板策略处理', () =>
  terminal(async (ctx) => {
    const { p, panel } = ctx
    await openReady(ctx)
    await p.evaluate(() =>
      Object.defineProperty(navigator, 'clipboard', { value: { readText: async () => '模拟粘贴' } }),
    )
    const ctrl = button(panel, 'Ctrl')
    const input = panel.getByLabel('终端输入')
    await button(panel, '系统键盘').tap()
    const characters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ@[\\]^_'
    const insert = (letters) =>
      input.evaluate((el, characters) => {
        const ctrl = [...document.querySelectorAll('.aux button')].find((b) => b.innerText === 'Ctrl')
        return Array.from(characters, (letter) => {
          ctrl.click()
          el.value = letter
          el.dispatchEvent(new InputEvent('input', { bubbles: true, data: letter }))
          return el.value
        })
      }, letters)
    const states = await insert('ABCDEFGHIJKLM')
    // CHECK refresh-term-assist-m
    assert.equal(await panel.locator('.terminal-keyboard.read').count(), 1)
    await button(panel, '系统键盘').tap()
    states.push(...(await insert(characters.slice(13).replace('V', ''))))
    const expected = Array.from(characters.replace('V', ''), (c) =>
      String.fromCharCode(c.charCodeAt(0) & 31),
    ).join('')
    // CHECK late-terminal-next-letter
    await bytes(ctx, expected)
    assert.deepEqual(
      states,
      Array.from(characters.replace('V', ''), () => ''),
    )
    assert.equal(await ctrl.getAttribute('aria-pressed'), 'false')
    await ctrl.tap()
    await p.keyboard.insertText('V')
    // CHECK late-terminal-paste-letter
    await bytes(ctx, expected + '模拟粘贴')
    assert.equal(await ctrl.getAttribute('aria-pressed'), 'false')
    await ctrl.tap()
    await p.keyboard.insertText('非字母')
    // CHECK late-terminal-next-other
    await bytes(ctx, expected + '模拟粘贴非字母')
    assert.equal(await ctrl.getAttribute('aria-pressed'), 'false')
  }, phone))

test('切换手机修饰键时最后一次选择生效，Ctrl+C 和回车独立清除修饰', () =>
  terminal(async (ctx) => {
    const { panel, p } = ctx
    await openReady(ctx)
    await button(panel, '系统键盘').tap()
    await button(panel, '更多按键').tap()
    const ctrl = button(panel, 'Ctrl'),
      alt = button(panel, 'Alt')
    await ctrl.tap()
    await alt.tap()
    await p.keyboard.insertText('d')
    // CHECK late-terminal-change-alt
    await bytes(ctx, '\x1bd')
    await alt.tap()
    await ctrl.tap()
    await p.keyboard.insertText('D')
    // CHECK late-terminal-change-ctrl
    await bytes(ctx, '\x1bd\x04')
    await alt.tap()
    await button(panel, 'Ctrl+C').tap()
    // CHECK late-terminal-control-c-first
    await bytes(ctx, '\x1bd\x04\x03')
    await alt.tap()
    await button(panel, '回车').tap()
    // CHECK late-terminal-enter-first
    await bytes(ctx, '\x1bd\x04\x03\r')
    for (const key of [ctrl, alt]) assert.equal(await key.count(), 0)
    assert.equal(await panel.locator('.terminal-keyboard.read').count(), 1)
  }, phone))

test('迟到的粘贴不会盖过后一次剪贴板读取、系统粘贴、输出快照或组合输入', () =>
  terminal(async (ctx) => {
    const { p, panel } = ctx
    await openReady(ctx)
    await p.evaluate(() => {
      window.answers = []
      Object.defineProperty(navigator, 'clipboard', {
        value: { readText: () => new Promise((resolve) => answers.push(resolve)) },
      })
    })
    const paste = button(panel, '粘贴')
    const input = panel.locator('.xterm-helper-textarea')
    const resolve = async (text) => {
      await p.evaluate((text) => answers.shift()(text), text)
      await tick(p)
    }
    await paste.click()
    await paste.click()
    await resolve('旧')
    // CHECK late-terminal-clipboard-next
    assert.equal(ctx.text(), '')
    await resolve('新')
    await bytes(ctx, '新\r')
    await paste.click()
    await systemPaste(input, '系统')
    await resolve('迟到')
    // CHECK late-terminal-clipboard-system
    await bytes(ctx, '新\r系统')
    await paste.click()
    await input.press('Control+Shift+C')
    await panel.getByLabel('终端输出').waitFor()
    await button(panel, '返回终端').click()
    await resolve('旧快照')
    // CHECK late-terminal-clipboard-snapshot
    assert.equal(ctx.text(), '新\r系统')
    await paste.click()
    await input.dispatchEvent('compositionstart')
    await input.dispatchEvent('compositionend')
    await resolve('旧输入')
    // CHECK late-terminal-clipboard-ime
    assert.equal(ctx.text(), '新\r系统')
  }))

test('粘贴确认撤回不再提示、再次更改或取消不会误写偏好，预览中拒收其他粘贴', () =>
  terminal(async (ctx) => {
    const { p, panel } = ctx
    await openReady(ctx)
    const input = panel.locator('.xterm-helper-textarea')
    const dialog = panel.getByRole('dialog', { name: '确认粘贴' })
    const warning = dialog.getByLabel('不再提示')
    await systemPaste(input, '示例\n文本')
    await warning.check()
    await systemPaste(input, '其他\n内容')
    // CHECK late-terminal-paste-guard
    assert.equal(await dialog.locator('pre').textContent(), '示例\n文本')
    assert.ok(await warning.isChecked())
    await warning.uncheck()
    // CHECK late-terminal-paste-uncheck
    assert.ok(!(await warning.isChecked()))
    await warning.check()
    await button(dialog, '取消').click()
    await active(input)
    await systemPaste(input, '另一份\n示例')
    // CHECK late-terminal-paste-reset
    assert.ok(!(await warning.isChecked()))
    await button(dialog, '取消').click()
    await tick(p)
    assert.equal(ctx.text(), '')
  }))
