import { assert, button, test } from './harness.mjs'
import { tick, gone, phone } from './workbench.mjs'
import { terminal, openReady, slot, managed, instance, send, systemPaste } from './terminal-fixture.mjs'

test('缓冲区已满时丢弃后续输入并且端口只关闭一次', () =>
  terminal(async (ctx) => {
    const { panel, p, binary } = ctx
    await p.evaluate(() => {
      const Base = window.WebSocket
      window.WebSocket = class extends Base {
        constructor(...args) {
          super(...args)
          if (this.url.endsWith('/terminal'))
            Object.defineProperty(this, 'bufferedAmount', { get: () => 1048576 })
        }
      }
    })
    await openReady(ctx)
    await systemPaste(panel.locator('.xterm-helper-textarea'), 'x')
    await panel
      .locator('.notice')
      .filter({ hasText: /已达上限/ })
      .waitFor()
    // CHECK term-full-send
    assert.deepEqual([binary, ctx.messages.filter((v) => v.type === 'close')], [[], [{ type: 'close' }]])
  }))

test('每个已知兄弟槽位都要用户明确点击且仅能接回原实例', () =>
  terminal(
    async (ctx) => {
      await openReady(ctx)
      const { panel, openFrames } = ctx
      for (const n of [2, 3, 4, 1]) {
        await button(panel, '终端 ' + n).click()
        await panel.getByRole('button', { name: '终端 ' + n, pressed: true }).waitFor()
        await panel.getByText('已接回持久终端').waitFor()
      }
      // CHECK term-sibling
      assert.deepEqual(
        openFrames().map((v) => [v.slot, v.instance]),
        [1, 2, 3, 4].map((n) => [n, instance(n)]),
      )
    },
    {},
    (ws, f) => {
      if (f.type === 'open')
        managed(
          ws,
          f.slot,
          [1, 2, 3, 4].map((n) => slot(n)),
          { resumed: true },
        )
    },
    (ctx) => {
      ctx.a.terminalSlots = [1, 2, 3, 4].map((n) => slot(n))
    },
  ))

test('状态读超时不擦掉旧槽位，随后恢复，连接变化时不再留窗', () =>
  terminal(
    async (ctx) => {
      await openReady(ctx)
      const { panel, p, last, openFrames } = ctx
      const refresh = button(panel, '刷新终端状态')
      await p.evaluate(() => {
        const timeout = window.setTimeout
        let once = true
        window.setTimeout = (fn, ms, ...args) => {
          if (once && ms === 16000) {
            once = false
            return timeout(fn, 5, ...args)
          }
          return timeout(fn, ms, ...args)
        }
      })
      await refresh.click()
      // CHECK term-inspect-timeout
      await panel.getByText('状态未知，已保留上次记录。').waitFor()
      await refresh.click()
      send(last(), { type: 'inventory', slots: [slot(1, 'active', 1700000000001)] })
      await panel.locator('summary').filter({ hasText: '运行中' }).waitFor()
      send(last(), { type: 'error', code: 'slot' })
      await panel.getByText(/终端列表已变化/).waitFor()
      await refresh.click()
      await gone(panel)
      // CHECK term-inspect-changed
      assert.equal(openFrames().length, 1)
    },
    {},
    (ws, f) => {
      if (f.type === 'open') managed(ws, 1)
      if (f.type === 'inspect' && f.targetId) send(ws, { type: 'error', code: 'changed' })
    },
  ))

test('终端被动状态无持久清单时仅可查看，粘贴期间开账号窗口撤回读取', () =>
  terminal(async (ctx) => {
    const { panel, p, header, binary } = ctx
    await openReady(ctx)
    await button(panel, '收起终端').click()
    await button(p, '当前会话更多操作').click()
    const summary = p.getByRole('region', { name: '常用操作' }).locator('.terminal-summary')
    await summary.waitFor()
    // CHECK term-local
    assert.equal(await summary.innerText(), '终端 · 已连接')
    assert.ok(await summary.isDisabled())
    await button(p, '关闭会话管理').click()
    await header.click()
    await p.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', {
        value: { readText: () => new Promise((r) => (window.confirmLater = () => r('pending'))) },
      })
    })
    await button(panel, '粘贴').click()
    await p.waitForFunction(() => !!window.confirmLater)
    await button(p, '系统设置').evaluate((b) => b.click())
    await p.getByRole('dialog', { name: '系统设置' }).waitFor()
    // CHECK term-frozen
    assert.ok(await panel.evaluate((el) => el.inert))
    await button(p, '关闭设置').click()
    await p.evaluate(() => window.confirmLater())
    await tick(p)
    assert.equal(binary.length, 0)
  }))

test('手机横屏、前后台显示和终端返回键互不发出命令', () =>
  terminal(async (ctx) => {
    const { panel, p, binary, header, openFrames } = ctx
    await header.tap()
    await panel.getByText('tester@host.invalid:22').waitFor()
    await p.setViewportSize({ width: 860, height: 400 })
    await tick(p)
    await p.evaluate(() => {
      window.visualViewport.dispatchEvent(new Event('scroll'))
      window.visualViewport.dispatchEvent(new Event('resize'))
    })
    await tick(p)
    // CHECK term-landscape
    assert.ok(
      await panel.evaluate(
        (el) => el.classList.contains('compact') && el.getBoundingClientRect().width <= 860,
      ),
    )
    await p.goBack()
    await gone(panel)
    await header.tap()
    await panel.waitFor()
    // CHECK term-back
    assert.deepEqual([openFrames().length, binary], [1, []])
  }, phone))
