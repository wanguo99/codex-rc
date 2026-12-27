import { active, assert, button, component, focused, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const start = ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'steady' })
const sendPath = '**/targets/east/threads/shared/messages'
const stopDialog = (p) => p.getByRole('dialog', { name: '停止当前任务？' })
const sendable = (p) => p.locator('button.send:enabled').waitFor()

for (const key of ['Enter', 'Control+Enter', 'Meta+Enter', 'Alt+Enter']) {
  test('ordinary keyboard send and active supplement via ' + key, () =>
    workbench(async ({ page: p, open, input, commandWrites }) => {
      await open()
      for (const [i, expected] of [null, 'fixture-active'].entries()) {
        const text = '键盘验证 ' + i
        await input.fill(' \u3000' + text + '\t')
        await sendable(p)
        assert.equal(await input.getAttribute('placeholder'), 'Enter 发送 · Shift+Enter 换行')
        await Promise.all([p.waitForResponse(sendPath), input.press(key)])
        await p.locator('.composer-stop:enabled').waitFor()
        const { body } = commandWrites[i]
        // CHECK delivery-keys
        assert.equal(body.expectedTurnId, expected)
        assert.equal(body.text, text)
        assert.equal(body.followCurrent, undefined)
        assert.ok(await focused(input))
      }
      assert.equal(commandWrites.length, 2)
    }),
  )
}

for (const opts of [phone, { hasTouch: true, viewport: { width: 1100, height: 760 } }]) {
  test('coarse or narrow keyboard returns focus after an ordinary send ' + opts.viewport.width, () =>
    workbench(async ({ page: p, open, input }) => {
      await open()
      await input.fill('手机回车')
      await sendable(p)
      await Promise.all([p.waitForResponse(sendPath), input.press('Enter')])
      // CHECK delivery-blur
      assert.equal(await focused(input), false)
      await p.locator('.message.user').filter({ hasText: '手机回车' }).waitFor()
    }, opts),
  )
}

test('newline, repeated, handled, IME and 229 keys cannot send or interrupt a turn', () =>
  workbench(
    async ({ page: p, open, input, commandWrites }) => {
      await open()
      await input.fill('一行')
      await sendable(p)
      await input.press('Shift+Enter')
      // CHECK delivery-newline
      assert.equal(await input.inputValue(), '一行\n')
      await input.dispatchEvent('compositionstart')
      assert.equal(await p.locator('button.send').isDisabled(), true)
      await input.press('Enter')
      await input.press('Escape')
      await input.dispatchEvent('compositionend')
      await sendable(p)
      const handled = await input.evaluate((el) => {
        const results = []
        for (const key of ['Enter', 'Escape']) {
          for (const flags of [
            { repeat: true },
            { isComposing: true },
            { keyCode: 229 },
            { cancelled: true },
          ]) {
            const e = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...flags })
            if (flags.cancelled) e.preventDefault()
            el.dispatchEvent(e)
            results.push(e.defaultPrevented)
          }
        }
        return results
      })
      await tick(p)
      // CHECK delivery-guards
      assert.deepEqual(handled, [false, false, false, true, false, false, false, true])
      assert.equal(await stopDialog(p).count(), 0)
      assert.equal(commandWrites.length, 0)
      await input.fill(' \u3000')
      await input.press('Enter')
      // CHECK delivery-blank
      assert.equal(await p.locator('button.send').getAttribute('title'), '请输入非空内容。')
      assert.equal(commandWrites.length, 0)
    },
    {},
    start,
  ))

test('a text file requires an instruction, retrying it after 15 minutes is refused', () =>
  workbench(async ({ page: p, open, input, controls, commandWrites }) => {
    await open()
    await p.locator('.attach-button:enabled').waitFor()
    const file = p.waitForEvent('filechooser')
    await button(p, '添加附件').click()
    await (
      await file
    ).setFiles({ name: 'sample.txt', mimeType: 'text/plain', buffer: Buffer.from('模拟文本') })
    await p.locator('.composer .attached-file').waitFor()
    // CHECK delivery-file-only
    assert.ok(await p.locator('button.send').isDisabled())
    await input.press('Enter')
    await tick(p)
    assert.equal(commandWrites.length, 0)
    controls.rejectNext = true
    await input.fill('附文本测试')
    await sendable(p)
    await input.press('Enter')
    await button(p, '发送失败').waitFor()
    await p.locator('.attach-button:enabled').waitFor()
    await p.evaluate(() => {
      const start = Date.now()
      Date.now = () => start + 901000
    })
    await button(p, '发送失败').click()
    await button(p, '重新发送').click()
    // CHECK delivery-file-expiry
    await p.getByText('附件已过期，请重新选择。').waitFor()
    assert.equal(commandWrites.length, 1)
    assert.equal(commandWrites[0].body.files[0].content, '模拟文本')
    assert.equal(await button(p, '发送失败').count(), 1)
  }))

test('blocking attention disables sending, while muted chat hides attention wording', () =>
  workbench(
    async ({ page: p, open, input, menu, commandWrites }) => {
      await open()
      await p.getByPlaceholder('等待交互后发送 · Shift+Enter 换行').waitFor()
      await input.fill('暂缓')
      await input.press('Enter')
      // CHECK delivery-blocked
      assert.ok(await p.locator('button.send').isDisabled())
      assert.equal(commandWrites.length, 0)
      await button(p, '当前会话更多操作').click()
      await button(menu, '会话勿扰').click()
      // CHECK delivery-muted
      await p.getByPlaceholder('暂不可发送 · Shift+Enter 换行').waitFor()
      assert.equal(commandWrites.length, 0)
    },
    {},
    ({ controls }) => {
      controls.controlStatusOverride = { blockingAttention: true, canSend: false }
    },
  ))

test('stop shortcuts respect editor, search, fullscreen and modal ownership', () =>
  workbench(
    async ({ page: p, open, input, commandWrites, menu }) => {
      await open()
      const stop = button(p, '■ 停止')
      await stop.waitFor()
      const dialog = stopDialog(p)
      await input.fill('保留编辑')
      for (const prefix of ['Control', 'Alt', 'Meta', 'Shift']) await input.press(prefix + '+Escape')
      // CHECK delivery-stop-modifier
      assert.equal(await dialog.count(), 0)
      const full = button(p, '窗口内全屏')
      await full.click()
      await input.press('Escape')
      await full.waitFor()
      // CHECK delivery-stop-full
      assert.equal(await dialog.count(), 0)
      await button(p, '当前会话更多操作').click()
      await button(menu, '展开全部操作').click()
      await button(menu, '查找消息').click()
      await input.press('Escape')
      // CHECK delivery-stop-search
      assert.equal(await dialog.count(), 0)
      await button(p, '关闭消息查找').click()
      await input.press('Escape')
      await dialog.waitFor()
      // CHECK delivery-stop-input
      await active(button(dialog, '取消'))
      await p.keyboard.press('Shift+Tab')
      await active(button(dialog, '确认停止'))
      await p.keyboard.press('Tab')
      // CHECK delivery-stop-tab
      await active(button(dialog, '取消'))
      await p.mouse.click(5, 5)
      await gone(dialog)
      // CHECK delivery-stop-scrim
      await active(input)
      assert.equal(await input.inputValue(), '保留编辑')
      await p.evaluate(() => document.activeElement.blur())
      await p.keyboard.press('Escape')
      // CHECK delivery-stop-body
      await dialog.waitFor()
      await p.keyboard.press('Escape')
      await gone(dialog)
      assert.equal(commandWrites.length, 0)
    },
    {},
    start,
  ))

test('shortcut excludes background controls even when the event bubbles to the workspace', async (t) => {
  const p = await component(t)
  const guards = await p.evaluate(async () => {
    const { interruptShortcut } = await import('/src/interruptShortcut.ts')
    const chat = document.createElement('div')
    chat.className = 'chat'
    chat.textContent = '演示'
    document.body.append(chat)
    const check = (tag, cls, role, hidden = false) => {
      const field = document.createElement(tag)
      if (cls) field.className = cls
      if (role) field.setAttribute('role', role)
      if (hidden) field.style.visibility = 'hidden'
      chat.append(field)
      const e = new KeyboardEvent('keydown', { key: 'Escape' })
      Object.defineProperty(e, 'target', { value: role ? chat : field })
      const answer = interruptShortcut(e, '.chat')
      field.remove()
      return answer
    }
    const result = [
      check('input'),
      check('select'),
      check('button', 'interaction-dock-host'),
      check('button', 'rail-drawer'),
      check('button', 'modal-scrim'),
      check('button', '', 'dialog'),
      check('button', '', 'menu'),
      check('button', '', 'dialog', true),
      check('button'),
    ]
    chat.style.display = 'none'
    result.push(check('button'))
    return result
  })
  // CHECK delivery-stop-controls
  assert.deepEqual(guards, [false, false, false, false, false, false, false, true, true, false])
})

test('keyboard confirmation stops only the original task, duplicate confirmation is inert', () =>
  workbench(
    async ({ page: p, input, open, commandWrites }) => {
      await open()
      await p.locator('.composer-stop:enabled').waitFor()
      await input.press('Escape')
      const modal = stopDialog(p)
      await active(button(modal, '取消'))
      await p.keyboard.press('Enter')
      await gone(modal)
      assert.equal(commandWrites.length, 0)
      await input.press('Escape')
      await button(modal, '确认停止').evaluate((el) => {
        el.click()
        el.click()
      })
      await gone(modal)
      await gone(p.locator('.composer-stop'))
      await p.locator('.attach-button:enabled').waitFor()
      // CHECK delivery-stop-duplicate
      assert.equal(commandWrites.length, 1)
      assert.equal(commandWrites[0].action, 'interrupt')
      assert.equal(commandWrites[0].body.expectedTurnId, 'steady')
    },
    {},
    start,
  ))

test('retry handles keyboard and backdrop dismissal, returns focus and keeps separate draft', () =>
  workbench(async ({ page: p, open, input, controls, commandWrites }) => {
    await open()
    await input.fill('重发候选')
    await sendable(p)
    controls.rejectNext = true
    await input.press('Enter')
    const fail = button(p, '发送失败')
    const retry = p.getByRole('dialog', { name: '重新发送消息？' })
    await fail.waitFor()
    await input.fill('独立文字')
    await sendable(p)
    for (const key of ['Escape', 'scrim']) {
      await fail.press('Space')
      await active(button(retry, '取消'))
      // CHECK delivery-retry-focus
      assert.match(await retry.innerText(), /开始新一轮/)
      await p.keyboard.press('Shift+Tab')
      await active(button(retry, '重新发送'))
      await p.keyboard.press('Tab')
      await active(button(retry, '取消'))
      if (key === 'Escape') await p.keyboard.press('Escape')
      else await p.mouse.click(5, 5)
      await gone(retry)
      // CHECK delivery-retry-close
      await active(fail)
      assert.equal(commandWrites.length, 1)
      assert.equal(await input.inputValue(), '独立文字')
    }
    await fail.press('Enter')
    await button(retry, '重新发送').press('Enter')
    await p.locator('.composer-stop:enabled').waitFor()
    // CHECK delivery-retry-enter
    assert.equal(commandWrites.length, 2)
    assert.equal(commandWrites[1].body.expectedTurnId, null)
    assert.equal(commandWrites[1].body.followCurrent, undefined)
    assert.notEqual(commandWrites[1].body.operationId, commandWrites[0].body.operationId)
  }))
