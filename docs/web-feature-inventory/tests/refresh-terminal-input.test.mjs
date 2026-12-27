import { assert, button, focused, test } from './harness.mjs'
import { phone, tick } from './workbench.mjs'
import { openReady, terminal } from './terminal-fixture.mjs'

const tap = async (panel, ...keys) => {
  for (const key of keys) await button(panel, key).tap()
}
const fixtureClipboard = async (p) =>
  p.evaluate(() => {
    window.pastes = []
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        readText() {
          return new Promise((resolve, reject) => window.pastes.push({ resolve, reject }))
        },
      },
    })
  })
const resolve = async (p, text, i = 0) => {
  await p.evaluate(
    ([text, i]) => {
      const task = window.pastes.splice(i, 1)[0]
      if (text === null) task.reject(new Error('fixture clipboard rejected'))
      else task.resolve(text)
    },
    [text, i],
  )
  await tick(p)
}
const by = async (p, readyNow) => {
  const timeout = AbortSignal.timeout(3000)
  while (!readyNow() && !timeout.aborted) await tick(p)
  assert.ok(readyNow())
}
const input = (panel) => panel.getByLabel('终端输入', { exact: true })

test('较晚改变 Ctrl、Alt、管理状态和第二次粘贴均拒绝前一份剪贴板正文。失败提示另行显示', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    await fixtureClipboard(p)
    await tap(panel, '命令键盘', '更多按键')
    for (const key of ['Ctrl', 'Ctrl', 'Alt', 'Alt', '终端 1 管理']) {
      await tap(panel, '粘贴', key)
      await resolve(p, '旧粘贴')
      // CHECK refresh-term-paste-version
      assert.deepEqual(binary, [])
    }
    await tap(panel, '粘贴', '终端 1 管理')
    await resolve(p, '旧粘贴')
    // CHECK refresh-term-paste-manager
    assert.deepEqual(binary, [])
    await tap(panel, '粘贴', '粘贴')
    await resolve(p, '旧粘贴')
    assert.deepEqual(binary, [])
    await resolve(p, '新粘贴')
    await by(p, () => binary.length === 2)
    // CHECK refresh-term-paste-newer
    assert.deepEqual(
      binary.map((buf) => buf.toString()),
      ['新粘贴', '\r'],
    )
    await tap(panel, '粘贴', '命令键盘')
    await resolve(p, null)
    await panel.getByText('剪贴板不可用，请使用系统复制或粘贴。').waitFor()
    // CHECK refresh-term-paste-warning
    assert.equal(binary.length, 2)
  }, phone))

test('切换命令键页与展开更多不修改输入序列。模拟 Ctrl+v 的异步结果也按序列校验', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    await fixtureClipboard(p)
    await tap(panel, '命令键盘', 'Ctrl', 'v', '123', '更多符号', '更多按键')
    await resolve(p, '示例')
    await by(p, () => binary.length > 0)
    // CHECK refresh-term-paste-layout
    assert.deepEqual(
      binary.map((buf) => buf.toString()),
      ['示例'],
    )
    await tap(panel, 'ABC', 'Ctrl', 'v', 'Alt')
    await resolve(p, '忽略')
    // CHECK refresh-term-paste-ctrl-version
    assert.equal(binary.length, 1)
  }, phone))

test('手机恢复命令等待期间，键盘、修饰、粘贴与管理状态变动都会使返回失效', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    await fixtureClipboard(p)
    const resume = button(panel, '恢复会话')
    let gate
    await p.route('**/targets/east/status', async (r) => {
      await gate.promise
      await r.fallback()
    })
    await tap(panel, '命令键盘', '更多按键')
    for (const next of ['Ctrl', 'Alt', '系统键盘', '终端 1 管理', '粘贴']) {
      gate = Promise.withResolvers()
      const request = p.waitForRequest('**/targets/east/status')
      try {
        await resume.tap()
        await request
        assert.ok(await resume.isDisabled())
        await tap(panel, next)
      } finally {
        gate.resolve()
      }
      await panel.getByRole('button', { name: '恢复会话', disabled: false }).waitFor()
      if (next === '粘贴') await resolve(p, '')
      await tick(p)
      // CHECK refresh-term-resume-version
      assert.deepEqual(binary, [], next)
      assert.equal(await panel.getByText(/无法获取恢复命令/).count(), 0)
    }
    await tap(panel, '系统键盘', '粘贴', '恢复会话')
    await by(p, () => binary.length === 1)
    await resolve(p, '旧粘贴')
    // CHECK refresh-term-resume-wins
    assert.deepEqual(
      binary.map((buf) => buf.toString()),
      ["codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared\r"],
    )
    assert.equal(await panel.locator('.terminal-keyboard.read').count(), 1)
    assert.equal(await focused(input(panel)), false)
  }, phone))

test('手机组合期间和提交等待窗口拒绝切输入、管理、恢复和粘贴。过期输入不会污染下次键盘', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    await fixtureClipboard(p)
    let requests = 0
    p.on('request', (r) => {
      if (r.url().endsWith('/targets/east/status')) requests++
    })
    await tap(panel, '系统键盘')
    const field = input(panel)
    const result = await field.evaluate((el) => {
      const panel = el.closest('.ssh-terminal')
      const press = () => {
        for (const key of ['命令键盘', '收起键盘', 'Ctrl', '回车', '终端 1 管理', '恢复会话', '粘贴']) {
          const button = [...panel.querySelectorAll('button')].find(
            (b) => (b.getAttribute('aria-label') || b.innerText.trim()) === key,
          )
          button.click()
        }
        const clipboardData = new DataTransfer()
        clipboardData.setData('text/plain', '插入')
        el.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData }))
        const keyboard = new KeyboardEvent('keydown', { key: 'Backspace', cancelable: true, bubbles: true })
        const before = new InputEvent('beforeinput', {
          inputType: 'deleteContentForward',
          cancelable: true,
          bubbles: true,
        })
        for (const event of [keyboard, before]) el.dispatchEvent(event)
        return [keyboard.defaultPrevented, before.defaultPrevented]
      }
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = '候选'
      const during = press()
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
      el.value = '提交'
      const pending = press()
      return [during, pending]
    })
    await by(p, () => binary.length)
    // CHECK refresh-term-compose-lock
    assert.deepEqual(
      [
        result,
        binary.map((buf) => buf.toString()),
        requests,
        await p.evaluate(() => window.pastes.length),
        await focused(field),
        await button(panel, 'Ctrl').getAttribute('aria-pressed'),
        await panel.locator('.terminal-options').count(),
      ],
      [
        [
          [false, false],
          [true, true],
        ],
        ['提交'],
        0,
        0,
        true,
        'false',
        0,
      ],
    )
    await tap(panel, '收起键盘')
    await field.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = '过期'
      el.dispatchEvent(new InputEvent('input', { bubbles: true }))
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
    })
    await tap(panel, '系统键盘')
    // CHECK refresh-term-compose-inactive
    assert.deepEqual([await field.inputValue(), await focused(field), binary.length], ['', true, 1])
    await field.evaluate((el) => {
      el.value = '模糊焦点'
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
      el.blur()
    })
    await tick(p)
    // CHECK refresh-term-compose-blur
    assert.deepEqual(
      [await field.inputValue(), await panel.locator('.terminal-keyboard.read').count(), binary.length],
      ['', 1, 1],
    )
  }, phone))

test('手机外接 Ctrl 字母在组合提交等待期单独处理，不按特殊键丢弃', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    await tap(panel, '系统键盘')
    await input(panel).evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = '词'
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
      el.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'c', ctrlKey: true, cancelable: true, bubbles: true }),
      )
    })
    await by(p, () => binary.length === 2)
    // CHECK refresh-term-compose-ctrl
    assert.deepEqual(
      binary.map((buf) => buf.toString()),
      ['\x03', '词'],
    )
  }, phone))

test('触控键盘和管理按钮在按下时阻止默认抢焦点；窄屏按键状态样式可区分', () =>
  terminal(async (ctx) => {
    const { panel, p, binary } = ctx
    await openReady(ctx)
    await p.setViewportSize({ width: 320, height: 580 })
    await tap(panel, '系统键盘')
    const native = input(panel)
    for (const key of ['终端 1 管理', 'Ctrl', '更多按键']) {
      const prevented = await button(panel, key).evaluate((el) =>
        ['pointerdown', 'mousedown'].map((type) => {
          const event =
            type === 'pointerdown'
              ? new PointerEvent(type, { bubbles: true, cancelable: true })
              : new MouseEvent(type, { bubbles: true, cancelable: true })
          el.dispatchEvent(event)
          return event.defaultPrevented
        }),
      )
      // CHECK refresh-term-input-down
      assert.deepEqual([prevented, await focused(native)], [[true, true], true])
    }
    const style = (loc) =>
      loc.evaluate((el) => [getComputedStyle(el).backgroundColor, getComputedStyle(el).fontSize])
    const ctrl = button(panel, 'Ctrl')
    const off = await style(ctrl)
    await tap(panel, 'Ctrl', '更多按键')
    // CHECK refresh-term-input-style
    assert.deepEqual(
      [off[1], ...(await style(ctrl)), ...(await style(button(panel, '更多按键')))],
      ['13px', 'rgb(141, 228, 194)', '13px', 'rgb(141, 228, 194)', '13px'],
    )
    await tap(panel, '命令键盘')
    const command = button(panel, 'q')
    await command.focus()
    await p.keyboard.press('Tab')
    // CHECK refresh-term-input-focus
    assert.deepEqual(
      await button(panel, 'w').evaluate((el) => [
        el === document.activeElement,
        getComputedStyle(el).outlineWidth,
      ]),
      [true, '2px'],
    )
    assert.deepEqual(binary, [])
  }, phone))
