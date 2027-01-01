import { assert, button, focused, test } from './harness.mjs'
import { phone, tick } from './workbench.mjs'
import { openReady, terminal } from './terminal-fixture.mjs'

test('紧凑布局只在用户主动选择系统键盘时接收输入。核对浏览器字段设置和 229 过渡键', () =>
  terminal(async (ctx) => {
    const { panel, p, binary } = ctx
    await openReady(ctx)
    const field = panel.getByLabel('终端输入', { exact: true })
    // CHECK refresh-term-native-attrs
    assert.deepEqual(
      await field.evaluate((el) => [
        el.rows,
        el.tabIndex,
        el.disabled,
        el.spellcheck,
        el.getAttribute('autocomplete'),
        el.getAttribute('autocorrect'),
        el.getAttribute('autocapitalize'),
        el.inputMode,
        getComputedStyle(el).pointerEvents,
        getComputedStyle(el).fontSize,
        getComputedStyle(el).opacity,
      ]),
      [1, -1, false, false, 'off', 'off', 'off', 'text', 'none', '16px', '0'],
    )
    const header = panel.locator('header button:visible')
    // CHECK refresh-term-native-header
    assert.ok(
      await header.evaluateAll(
        (nodes) => nodes.length > 0 && nodes.every((el) => el.getBoundingClientRect().height >= 40),
      ),
    )
    await button(panel, '系统键盘').tap()
    const keys = await field.evaluate((el) =>
      ['Enter', 'Backspace', 'c'].map((key) => {
        const event = new KeyboardEvent('keydown', {
          key,
          keyCode: 229,
          ctrlKey: key === 'c',
          bubbles: true,
          cancelable: true,
        })
        el.dispatchEvent(event)
        return [event.keyCode, event.defaultPrevented]
      }),
    )
    await tick(p)
    // CHECK refresh-term-native-ime-229
    assert.deepEqual([keys, binary, await focused(field)], [Array(3).fill([229, false]), [], true])
    await panel.locator('.screen').tap()
    await field.evaluate((el) => {
      el.value = '预编辑'
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
      el.closest('.ssh-terminal')
        .querySelector('.xterm-helper-textarea')
        .dispatchEvent(new FocusEvent('focusout', { bubbles: true }))
    })
    await tick(p)
    // CHECK refresh-term-native-output-blur
    assert.deepEqual([await field.inputValue(), binary, await focused(field)], ['', [], true])
  }, phone))

test('未激活系统键盘的组合、原生编辑、快捷键与粘贴都不提交。切回系统模式先清空遗留值', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    const field = panel.getByLabel('终端输入', { exact: true })
    for (const mode of ['read', 'command']) {
      if (mode === 'command') await button(panel, '命令键盘').tap()
      const untouched = await field.evaluate((el) => {
        el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
        el.value = '不生效'
        el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
        const data = new DataTransfer()
        data.setData('text/plain', '不提交')
        return [
          new InputEvent('input', { inputType: 'insertText', bubbles: true }),
          new InputEvent('beforeinput', {
            inputType: 'deleteContentBackward',
            bubbles: true,
            cancelable: true,
          }),
          new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }),
          new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }),
        ].map((event) => el.dispatchEvent(event))
      })
      await tick(p)
      // CHECK refresh-term-native-locked
      assert.deepEqual(
        [untouched, await field.inputValue(), await focused(field), binary],
        [[true, true, true, false], '不生效', false, []],
      )
    }
    await button(panel, '系统键盘').tap()
    assert.equal(await field.inputValue(), '')
    await p.keyboard.insertText('可输入')
    const timeout = AbortSignal.timeout(3000)
    while (!binary.length && !timeout.aborted) await tick(p)
    // CHECK refresh-term-native-valid
    assert.deepEqual(
      binary.map((b) => b.toString()),
      ['可输入'],
    )
  }, phone))

test('切换键盘触发布局改变时只裁剪旧网格溢出。大写和更多符号有按下状态，保留特殊键背景', () =>
  terminal(async (ctx) => {
    const { panel, p, binary } = ctx
    await openReady(ctx)
    const keyboard = panel.getByRole('group', { name: '终端按键' })
    const metrics = async () =>
      keyboard.evaluate((el) => [
        getComputedStyle(el).userSelect,
        getComputedStyle(el.querySelector('button')).touchAction,
        el.querySelector('button').getBoundingClientRect().height,
        getComputedStyle(el.parentElement.querySelector('.screen')).overflow,
      ])
    // CHECK refresh-term-native-read-style
    assert.deepEqual(await metrics(), ['none', 'manipulation', 45, 'clip'])
    await button(panel, '命令键盘').tap()
    await p.setViewportSize({ width: 720, height: 310 })
    await tick(p)
    // CHECK refresh-term-native-short-style
    assert.deepEqual(await metrics(), ['none', 'manipulation', 32, 'clip'])
    for (const key of ['大写', '更多符号']) {
      if (key === '更多符号') await button(panel, '123').tap()
      const shift = button(panel, key)
      const style = () =>
        shift.evaluate((el) => [
          el.getAttribute('aria-pressed'),
          getComputedStyle(el).backgroundColor,
          getComputedStyle(el).color,
        ])
      const before = await style()
      await shift.tap()
      const after = await style()
      // CHECK refresh-term-native-shift-style
      assert.deepEqual(
        [before[0], after, before[1], before[2] !== after[2], binary],
        ['false', ['true', 'rgb(34, 49, 70)', 'rgb(16, 23, 33)'], 'rgb(34, 49, 70)', true, []],
      )
    }
  }, phone))
