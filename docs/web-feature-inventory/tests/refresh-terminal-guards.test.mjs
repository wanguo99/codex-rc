import { assert, button, fromProject, test } from './harness.mjs'
import { gone, phone, swipe, tick } from './workbench.mjs'
import { ready, send, slot, terminal, openReady } from './terminal-fixture.mjs'

const { allSessionActions, openSessionMenu } = await fromProject('tests/session-inspection.mjs')
const observed = ({ a }) => {
  a.terminalSlots = [slot(2, 'active')]
}
test('手机侧滑预览只呈现不可操作的摘要。手势提交才接受轻点核对', () =>
  terminal(
    async ({ p, sockets, messages }) => {
      await p.emulateMedia({ reducedMotion: 'reduce' })
      const head = p.locator('.chat-header')
      await swipe(head, 250, -135, 0, 'hold')
      const report = p.locator('.session-layers .terminal-summary')
      await report.waitFor()
      // CHECK refresh-term-guard-preview
      assert.deepEqual(
        await report.evaluate((el) => [
          !!el.closest('[inert]'),
          !!el.closest('[aria-hidden=true]'),
          el.innerText.includes('运行中'),
        ]),
        [true, true, true],
      )
      await report.evaluate((el) => el.click())
      await tick(p)
      assert.deepEqual(sockets, [])
      await head.evaluate((node) => {
        const ev = new Event('touchend', { bubbles: true, cancelable: true })
        Object.defineProperties(ev, {
          touches: { value: [] },
          changedTouches: { value: [{ identifier: 8, clientX: 115, clientY: 180 }] },
        })
        node.dispatchEvent(ev)
      })
      await gone(p.locator('.workspace[data-swipe]'))
      const active = p.getByRole('button', { name: /刷新终端状态，终端/ })
      await active.tap()
      await active.filter({ hasText: '前台空闲' }).waitFor()
      // CHECK refresh-term-guard-swipe
      assert.deepEqual(
        messages.map((m) => m.type),
        ['inspect'],
      )
    },
    phone,
    (ws, frame) => {
      if (frame.type === 'inspect') send(ws, { type: 'inventory', slots: [slot(2, 'idle', 1700000000003)] })
    },
    observed,
  ))

test('常用操作摘要在复制会话 ID 核对期间禁用，不额外发起终端检查', () =>
  terminal(
    async ({ p, sockets }) => {
      const menu = await openSessionMenu(p)
      const actions = await allSessionActions(menu)
      const summary = menu.locator('.terminal-summary')
      await p.evaluate(() =>
        Object.defineProperty(navigator, 'clipboard', { value: { writeText: async () => {} } }),
      )
      const gate = Promise.withResolvers(),
        path = '**/api/v2/auth/session'
      await p.route(
        path,
        async (r) => {
          await gate.promise
          await r.fallback()
        },
        { times: 1 },
      )
      try {
        await Promise.all([p.waitForRequest(path), button(actions, '复制会话 ID').click()])
        // CHECK refresh-term-guard-copy
        assert.deepEqual(
          [await summary.isDisabled(), await summary.getAttribute('aria-busy'), sockets.length],
          [true, 'false', 0],
        )
      } finally {
        gate.resolve()
      }
      await menu.getByText('已复制会话 ID', { exact: true }).waitFor()
      assert.ok(await summary.isEnabled())
    },
    {},
    undefined,
    observed,
  ))

test('仅有已结束清单时不保留状态未知，仍允许本页临时连接的就绪提示', () =>
  terminal(
    async (ctx) => {
      const { panel, p, last } = ctx
      await openReady(ctx)
      send(last(), { type: 'error', code: 'connection' })
      await panel
        .locator('.notice')
        .filter({ hasText: /无法建立/ })
        .waitFor()
      await button(panel, '收起终端').click()
      const menu = await openSessionMenu(p)
      // CHECK refresh-term-guard-ended-unknown
      assert.equal(await menu.locator('.terminal-summary').count(), 0)
    },
    {},
    (ws, frame) => {
      if (frame.type === 'open') ready(ws, { persistent: false })
    },
    ({ a }) => {
      a.terminalSlots = [slot(4, 'ended')]
    },
  ))

test('手机键盘布局改变时保留同一面板和原生输入权限，隐藏或重开后旧按钮不再输入', () =>
  terminal(async (ctx) => {
    const { panel, binary, header, p } = ctx
    await openReady(ctx)
    await button(panel, '命令键盘').tap()
    const stale = await button(panel, 'a').elementHandle()
    await button(panel, '收起终端').tap()
    await stale.evaluate((el) => el.click())
    await header.tap()
    await panel.locator('.terminal-keyboard.read').waitFor()
    await stale.evaluate((el) => el.click())
    await tick(p)
    // CHECK refresh-term-guard-stale
    assert.deepEqual(binary, [])
  }, phone))
