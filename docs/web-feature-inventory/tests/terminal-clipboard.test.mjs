import { assert, button, test } from './harness.mjs'
import { tick, gone } from './workbench.mjs'
import { terminal, openReady, systemPaste } from './terminal-fixture.mjs'

test('桌面输出快照只读，未选择、全选、复制失败、Escape 和背景输出', () =>
  terminal(async (ctx) => {
    const { panel, p, last, binary } = ctx
    await openReady(ctx)
    last().send(Buffer.from('hello first\r\nsecond'))
    await panel.locator('.xterm-rows').filter({ hasText: 'hello first' }).waitFor()
    await panel.locator('.xterm-helper-textarea').focus()
    await p.keyboard.press('Control+Shift+C')
    const area = panel.getByLabel('终端输出', { exact: true })
    // CHECK term-copy-mode
    assert.match(await area.inputValue(), /hello first\nsecond/)
    await area.focus()
    await area.evaluate((el) => el.setSelectionRange(0, 0))
    await button(panel, '复制选中').click()
    // CHECK term-copy-empty
    await panel.getByText('请先选中要复制的内容').waitFor()
    await button(panel, '全选').click()
    await p.evaluate(() =>
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: async () => {
            throw Error('refused')
          },
        },
      }),
    )
    await button(panel, '复制选中').click()
    // CHECK term-copy-error
    await panel.getByText(/剪贴板不可用/).waitFor()
    last().send(Buffer.from(' later bytes'))
    await tick(p)
    assert.doesNotMatch(await area.inputValue(), /later bytes/)
    await area.press('Escape')
    // CHECK term-copy-escape
    await gone(area)
    await panel.locator('.xterm-rows').filter({ hasText: 'later bytes' }).waitFor()
    assert.deepEqual(binary, [])
  }))

test('系统粘贴确认由热键、遮罩或明确按钮结束，粘贴快捷键不先发送控制字节', () =>
  terminal(async (ctx) => {
    const { panel, p, binary } = ctx
    await openReady(ctx)
    const field = panel.locator('.xterm-helper-textarea')
    const dialog = panel.getByRole('dialog', { name: '确认粘贴' })
    const observed = await field.evaluate((el) => {
      const keys = [
        { key: 'v', ctrlKey: true },
        { key: 'V', metaKey: true },
        { key: 'Insert', shiftKey: true },
        { key: 'Other', code: 'KeyV', ctrlKey: true },
      ]
      const reached = []
      el.addEventListener('keydown', (e) => reached.push(e.key))
      return [
        keys.map((k) =>
          el.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...k })),
        ),
        reached,
      ]
    })
    // CHECK term-system-keys
    assert.deepEqual(observed, [[true, true, true, true], []])
    for (const [index, text] of ['x\u2028y', 'x\u2029y', 'a\nb', 'a\rb', 'a\x03b', 'a\x7fb'].entries()) {
      await systemPaste(field, text)
      // CHECK term-review
      await dialog.waitFor()
      assert.ok(await button(dialog, '取消').evaluate((el) => el === document.activeElement))
      if (index % 3 === 0) await p.keyboard.press('Escape')
      if (index % 3 === 1) await panel.locator('.paste-backdrop').click({ position: { x: 4, y: 4 } })
      if (index % 3 === 2) await button(dialog, '取消').click()
      // CHECK term-paste-cancel
      await gone(dialog)
      assert.equal(binary.length, 0)
    }
    await systemPaste(field, 'a\tb')
    await tick(p)
    // CHECK term-single-paste
    assert.equal(ctx.text(), 'a\tb')
  }))

test('粘贴按钮在空文本、拒绝读取、收起或视觉焦点转移后均不传输', () =>
  terminal(async (ctx) => {
    const { p, panel, header, binary } = ctx
    await openReady(ctx)
    await p.evaluate(() => {
      window.mode = 'empty'
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          readText: async () => {
            if (window.mode === 'empty') return ''
            if (window.mode === 'fail') throw Error('refused')
            return new Promise((resolve) => (window.finishPaste = () => resolve('late')))
          },
        },
      })
    })
    const paste = button(panel, '粘贴')
    await paste.click()
    // CHECK term-clipboard-empty
    await panel.getByText('剪贴板中没有文本。').waitFor()
    await p.evaluate(() => (window.mode = 'fail'))
    await paste.click()
    // CHECK term-clipboard-error
    await panel.getByText(/剪贴板不可用/).waitFor()
    await p.evaluate(() => (window.mode = 'late'))
    for (const action of ['focus', 'hide']) {
      await paste.click()
      await p.waitForFunction(() => !!window.finishPaste)
      if (action === 'hide') await button(panel, '收起终端').click()
      else await p.getByLabel('会话消息输入', { exact: true }).focus()
      await p.evaluate(() => {
        window.finishPaste()
        delete window.finishPaste
      })
      if (action === 'hide') await header.click()
      await tick(p)
      // CHECK term-clipboard-stale
      assert.deepEqual(binary, [])
    }
  }))

test('恢复命令遇到读端点失败或较晚的键入，不干扰已输入文字', () =>
  terminal(async (ctx) => {
    const { p, panel, text } = ctx
    await openReady(ctx)
    const resume = button(panel, '恢复会话')
    let failed = true
    let unblock
    const blocked = new Promise((resolve) => (unblock = resolve))
    await p.route('**/targets/east/status', async (route) => {
      if (failed) return route.fulfill({ status: 409, json: { detail: 'fixture rejected' } })
      await blocked
      await route.fallback()
    })
    await resume.click()
    // CHECK term-resume-error
    await panel.getByText(/无法获取恢复命令/).waitFor()
    assert.equal(text(), '')
    failed = false
    const request = p.waitForRequest('**/targets/east/status')
    await resume.click()
    await request
    assert.ok(await resume.isDisabled())
    await panel.locator('.xterm-helper-textarea').press('q')
    unblock()
    await panel.getByRole('button', { name: '恢复会话', disabled: false }).waitFor()
    await tick(p)
    // CHECK term-resume-stale
    assert.equal(text(), 'q')
  }))
