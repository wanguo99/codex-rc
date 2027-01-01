import { active, assert, button, test } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'
import { terminal, openReady, managed, send } from './terminal-fixture.mjs'

const pauseUntil = async (p, predicate) => {
  const deadline = AbortSignal.timeout(3500)
  while (!predicate() && !deadline.aborted) await tick(p)
  assert.ok(predicate())
}
const managedSocket = (ws, frame) => {
  if (frame.type === 'open') managed(ws, frame.slot || 1)
}

test('从用户资料、系统设置和额度窗口遮挡终端，离开输入状态并取消断线中的只读状态连接', () =>
  terminal(
    async (ctx) => {
      const { p, panel, last, header, closed, binary, messages, openFrames } = ctx
      await openReady(ctx)
      const input = panel.locator('.xterm-helper-textarea')
      const account = async () => {
        await button(p, /用户账户菜单$/).click()
        await p.getByRole('menuitem', { name: '用户资料' }).click()
      }
      const profile = p.getByRole('dialog', { name: '用户资料' })
      await input.focus()
      await active(input)
      await account()
      await profile.waitFor()
      // CHECK proof-late-terminal-account
      assert.ok(await panel.evaluate((el) => el.inert && !el.contains(document.activeElement)))
      await button(profile, '关闭用户资料').click()
      await gone(profile)
      assert.equal(await panel.evaluate((el) => el.inert), false)
      send(last(), { type: 'error', code: 'slot' })
      await panel.getByText(/终端列表已变化/).waitFor()
      const inspect = button(panel, '刷新终端状态')
      let count = 0
      const start = async () => {
        await inspect.click()
        count++
        await pauseUntil(
          p,
          () => messages.filter((f) => f.type === 'inspect' && f.targetId === 'east').length === count,
        )
        assert.ok(await inspect.isDisabled())
        return last()
      }
      const stop = async (socket) => pauseUntil(p, () => closed.includes(socket))
      for (const [open, dialog, close] of [
        [() => button(p, /额度 75%/).evaluate((el) => el.click()), '账户额度', '关闭额度详情'],
        [() => button(p, '系统设置').click(), '系统设置', '关闭设置'],
        [account, '用户资料', '关闭用户资料'],
      ]) {
        const socket = await start()
        await open()
        const cover = p.getByRole('dialog', { name: dialog, exact: true })
        await cover.waitFor()
        await stop(socket)
        // CHECK proof-late-terminal-cover
        assert.ok(await panel.evaluate((el) => el.inert))
        await button(cover, close).click()
        await gone(cover)
        assert.ok(await inspect.isEnabled())
        assert.equal(await panel.evaluate((el) => el.inert), false)
        assert.equal(await panel.getByText(/状态未知/).count(), 0)
      }
      const hidden = await start()
      await button(panel, '收起终端').click()
      await gone(panel)
      await stop(hidden)
      await header.click()
      // CHECK proof-late-terminal-minimize
      assert.ok(await inspect.isEnabled())
      assert.equal(openFrames().length, 1)
      const closing = await start()
      await button(panel, '关闭').click()
      await gone(panel)
      await stop(closing)
      // CHECK proof-late-terminal-close
      assert.equal(await p.locator('.ssh-terminal').count(), 0)
      assert.equal(openFrames().length, 1)
      assert.deepEqual(binary, [])
    },
    {},
    managedSocket,
  ))

test('手机终端收起后打开导航抽屉，面板惰性状态随抽屉开关，原会话可接回', () =>
  terminal(async (ctx) => {
    const { p, panel, open, header, binary, openFrames } = ctx
    await openReady(ctx)
    await button(panel, '收起终端').tap()
    await gone(panel)
    await button(p, '返回会话列表').tap()
    const drawer = p.locator('.rail-drawer')
    const hidden = p.locator('.ssh-terminal')
    await button(p, '展开导航侧栏').tap()
    await drawer.waitFor()
    // CHECK proof-late-terminal-drawer
    assert.ok(await hidden.evaluate((el) => el.inert))
    await button(drawer, '会话列表').tap()
    await gone(drawer)
    assert.equal(await hidden.evaluate((el) => el.inert), false)
    await open()
    await header.tap()
    await panel.waitFor()
    assert.equal(openFrames().length, 1)
    assert.deepEqual(binary, [])
  }, phone))

test('指针按下保留输入焦点，复制选区时保持终端只读，退出回到原输入控件', () =>
  terminal(
    async (ctx) => {
      const { p, panel, binary, last } = ctx
      await openReady(ctx)
      const input = panel.locator('.xterm-helper-textarea')
      await input.focus()
      for (const name of ['恢复会话', '粘贴', '回车', '刷新终端状态']) {
        const target = button(panel, name)
        await target.hover()
        await p.mouse.down()
        // CHECK proof-late-terminal-down
        await active(input)
        await p.mouse.move(0, 0)
        await p.mouse.up()
      }
      await p.evaluate(() => {
        window.copied = []
        Object.defineProperty(navigator, 'clipboard', {
          value: { writeText: async (value) => window.copied.push(value) },
        })
      })
      last().send(Buffer.from('前半行\r\n选区内容'))
      await panel.locator('.xterm-rows').filter({ hasText: '选区内容' }).waitFor()
      const output = panel.getByLabel('终端输出', { exact: true })
      for (const close of ['button', 'Escape']) {
        await input.focus()
        await p.keyboard.press('Control+Shift+C')
        await output.waitFor()
        await output.evaluate((el) => {
          el.focus()
          const i = el.value.indexOf('选区内容')
          el.setSelectionRange(i, i + 2)
        })
        const copy = button(panel, '复制选中')
        await copy.hover()
        await p.mouse.down()
        // CHECK proof-late-terminal-copy-focus
        await active(output)
        await p.mouse.up()
        await panel.getByText('已复制', { exact: true }).waitFor()
        assert.equal(await p.evaluate(() => window.copied.at(-1)), '选区')
        await button(panel, '全选').click()
        // CHECK proof-late-terminal-copy-all
        assert.ok(
          await output.evaluate((el) => el.selectionStart === 0 && el.selectionEnd === el.value.length),
        )
        if (close === 'button') await button(panel, '返回终端').click()
        else await output.press(close)
        await gone(output)
        // CHECK proof-late-terminal-copy-return
        await active(input)
        assert.deepEqual(binary, [])
      }
    },
    {},
    managedSocket,
  ))

test('模拟按下辅助修饰键、方向键或回车时不改变手机输入框焦点', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    const input = panel.getByLabel('终端输入')
    await button(panel, '系统键盘').tap()
    await button(panel, '更多按键').tap()
    for (const key of ['Ctrl', 'Alt', '↑', '↓', '←', '→', '回车']) {
      const target = button(panel, key)
      const prevented = await target.evaluate((el) =>
        ['pointerdown', 'mousedown'].map((type) => {
          const e =
            type === 'pointerdown'
              ? new PointerEvent(type, { pointerType: 'touch', cancelable: true, bubbles: true })
              : new MouseEvent(type, { cancelable: true, bubbles: true })
          el.dispatchEvent(e)
          return e.defaultPrevented
        }),
      )
      // CHECK proof-late-terminal-aux-down
      assert.deepEqual(prevented, [true, true])
      await active(input)
    }
    assert.deepEqual(binary, [])
  }, phone))
