import { assert, button, fromProject, test } from './harness.mjs'
import { gone, tick } from './workbench.mjs'
import { openReady, ready, send, slot, terminal } from './terminal-fixture.mjs'

const { allSessionActions, commonSessionActions, openSessionMenu } = await fromProject(
  'tests/session-inspection.mjs',
)
const selectMenu = async (ctx) => {
  const menu = await openSessionMenu(ctx.p)
  const common = commonSessionActions(menu)
  const report = common.locator('.terminal-summary')
  return { menu, common, report }
}
const observed = ({ a }) => {
  a.terminalSlots = [slot(2, 'active')]
}
const by = async (p, condition) => {
  const timeout = AbortSignal.timeout(3000)
  while (!condition() && !timeout.aborted) await tick(p)
  assert.ok(condition())
}

test('空常用操作也保留独立观测。键盘触发、编辑与返回，不在全部操作或列表重复', () =>
  terminal(
    async (ctx) => {
      const { p, messages, last, sockets, closed } = ctx
      const { menu, common, report } = await selectMenu(ctx)
      const actions = await allSessionActions(menu)
      await common.getByText('点「编辑」添加常用操作。').waitFor()
      await report.waitFor()
      // CHECK refresh-term-menu-location
      assert.deepEqual(
        [
          await common.locator('button.menu-action').count(),
          await actions.locator('.terminal-summary').count(),
          await p.locator('.terminal-summary').count(),
          sockets.length,
        ],
        [1, 0, 1, 0],
      )
      for (const [i, key] of ['Enter', 'Space'].entries()) {
        await report.press(key)
        await by(p, () => messages.length === i + 1)
        // CHECK refresh-term-menu-key
        assert.deepEqual(
          [
            messages[i].type,
            messages[i].threadId,
            messages[i].targetId,
            await report.getAttribute('aria-busy'),
            await report.isDisabled(),
            await report.innerText(),
          ],
          ['inspect', 'shared', 'east', 'true', true, '正在核对终端…'],
        )
        await report.evaluate((el) => el.click())
        const label = i ? '运行中' : '前台空闲'
        await button(common, '编辑常用操作').click()
        await gone(report)
        await tick(p)
        // CHECK refresh-term-menu-editor
        assert.deepEqual([closed.length, sockets.length, messages.length], [i, i + 1, i + 1])
        send(last(), { type: 'inventory', slots: [slot(2, i ? 'active' : 'idle', 1700000000001 + i)] })
        await by(p, () => closed.length === i + 1)
        await button(menu, '取消').click()
        await report.filter({ hasText: label }).waitFor()
        // CHECK refresh-term-menu-return
        assert.deepEqual(
          [
            await report.getAttribute('aria-busy'),
            await report.isEnabled(),
            await report.locator('svg').count(),
          ],
          ['false', true, 1],
        )
      }
      assert.deepEqual(
        messages.map((m) => m.type),
        ['inspect', 'inspect'],
      )
    },
    { personal: { revision: 2, settings: { sessionMenuActions: [] } } },
    undefined,
    observed,
  ))

for (const action of ['工作计划', '重命名'])
  test('只读核对期间打开' + action + '立即撤销原探测，不请求终端', () =>
    terminal(
      async (ctx) => {
        const { p, messages, closed } = ctx
        const { menu, report } = await selectMenu(ctx)
        const actions = await allSessionActions(menu)
        await report.click()
        await by(p, () => messages.length === 1)
        assert.equal(closed.length, 0)
        await button(actions, action).click()
        await by(p, () => closed.length === 1)
        // CHECK refresh-term-menu-cancel-action
        assert.deepEqual(
          [messages.map((m) => m.type), await p.getByText('终端状态未知，已保留上次记录。').count()],
          [['inspect'], 0],
        )
      },
      {},
      undefined,
      observed,
    ),
  )

test('有历史观测的控制专用环境仍有摘要，显式核对时拦截', () =>
  terminal(
    async (ctx) => {
      const { report } = await selectMenu(ctx)
      await report.click()
      await tick(ctx.p)
      // CHECK refresh-term-menu-restricted
      assert.deepEqual(
        [await report.isEnabled(), await report.getAttribute('aria-busy'), ctx.sockets.length],
        [true, 'false', 0],
      )
    },
    { controlOnly: 'east' },
    undefined,
    observed,
  ))

for (const ended of [false, true])
  test('临时 PTY 的只读标签不可手动核对，旧持久实例' + (ended ? '已结束' : '不存在'), () =>
    terminal(
      async (ctx) => {
        const { panel, p, openFrames, sockets } = ctx
        const { menu, report } = await selectMenu(ctx)
        assert.equal(await report.count(), 0)
        await button(menu, '关闭会话管理').click()
        await openReady(ctx)
        await button(panel, '收起终端').click()
        await selectMenu(ctx)
        await report.waitFor()
        // CHECK refresh-term-menu-local
        assert.deepEqual(
          [
            await report.innerText(),
            await report.getAttribute('aria-label'),
            await report.isDisabled(),
            await report.locator('svg').count(),
          ],
          ['终端 · 已连接', '终端 · 已连接', true, 0],
        )
        await button(menu, '关闭会话管理').click()
        await openReady(ctx)
        p.once('dialog', (dialog) => dialog.accept())
        await button(panel, '断开终端').click()
        await gone(panel)
        await selectMenu(ctx)
        await tick(p)
        // CHECK refresh-term-menu-clear
        assert.deepEqual([await report.count(), sockets.length, openFrames().length], [0, 1, 1])
      },
      {},
      (ws, frame) => {
        if (frame.type === 'open') ready(ws, { persistent: false })
      },
      ({ a }) => {
        if (ended) a.terminalSlots = [slot(2, 'ended')]
      },
    ),
  )
