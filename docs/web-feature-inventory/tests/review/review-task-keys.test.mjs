import { active, assert, button, test } from '../harness.mjs'
import { gone, workbench } from '../workbench.mjs'
import { send, slot, terminal } from '../terminal-fixture.mjs'

const groups = ['全部操作', '常用操作']
const actions = [
  ['工作计划', 'plan', '设置任务目标'],
  ['任务目标', 'goal', '创建目标'],
  ['子智能体', 'children', /暂无子智能体/],
]
const order = 'goal children plan copyId mute rename pin search details copyResume unarchive delete'.split(
  ' ',
)
const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const region = (menu, name) => menu.getByRole('region', { name, exact: true })

async function press(p, tool, key) {
  await tool.focus()
  await active(tool)
  await tool.evaluate((node) => {
    window.activation = []
    for (const type of ['keydown', 'click']) {
      node.addEventListener(
        type,
        (event) => window.activation.push([type, event.code ?? event.detail, event.isTrusted]),
        { once: true },
      )
    }
  })
  await p.keyboard.press(key)
  // CHECK task-keys-native
  assert.deepEqual(await p.evaluate(() => window.activation), [
    ['keydown', key, true],
    ['click', 0, true],
  ])
}

for (const group of groups) {
  for (const key of ['Enter', 'Space']) {
    test('桌面' + group + '依次用 ' + key + ' 打开工作计划、任务目标和子智能体', async () => {
      const reads = []
      const settings = { sessionMenuActions: ['children', 'plan', 'goal'] }
      if (key === 'Space') settings.sessionMenuOrder = order
      await workbench(
        async ({ page: p, open, menu, commandWrites, lifecycleWrites }) => {
          await open()
          const trigger = button(p, '当前会话更多操作')
          const all = region(menu, '全部操作')
          const chosen = region(menu, group)
          for (const [label, section, ready] of actions) {
            await trigger.click()
            await menu.waitFor()
            if (key === 'Enter') {
              // CHECK task-keys-expand
              assert.equal(await button(all, label).count(), 0)
              await button(all, '展开全部操作').press('Enter')
            } else {
              // CHECK task-keys-first-four
              assert.equal(await all.locator('.menu-grid button').count(), 4)
            }
            // Both regions contain the same label. Focus the requested button and use a real key event.
            // CHECK task-keys-pair
            assert.equal(await button(menu, label).count(), 2)
            const tool = button(chosen, label)
            assert.equal(await tool.getAttribute('data-action'), section)
            await press(p, tool, key)
            const panel = dialog(p, label)
            await panel.getByText(ready, { exact: true }).first().waitFor()
            // CHECK task-keys-section
            assert.deepEqual(reads.splice(0), [['GET', '?section=' + section]])
            assert.equal(await menu.count(), 0)
            const underlay = p.locator('.session-menu-scrim')
            if (section === 'children') {
              // CHECK task-keys-children
              assert.equal(await underlay.count(), 0)
            } else {
              // CHECK task-keys-covered
              assert.equal(await underlay.getAttribute('aria-hidden'), 'true')
              assert.ok(await underlay.evaluate((el) => el.inert))
            }
            await button(panel, '关闭' + label).click()
            await gone(panel)
            await active(trigger)
            // CHECK task-keys-no-write
            assert.deepEqual([commandWrites, lifecycleWrites, reads], [[], [], []])
          }
        },
        { personal: { revision: 7, settings } },
        async ({ page, a, versions }) => {
          a.proposalRevision = 'b'.repeat(64)
          await page.route('**/targets/east/threads/shared/details*', (route) => {
            reads.push([route.request().method(), new URL(route.request().url()).search])
            return route.fulfill({
              json: {
                targetId: 'east',
                threadId: a.id,
                epoch: versions.east.epoch,
                thread: a,
                children: { items: [] },
                goal: { goal: null },
                proposal: { text: '合成测试方案', revision: a.proposalRevision, truncated: false },
              },
            })
          })
        },
      )
    })
  }
}

test('桌面未接入历史中两组按钮均允许键盘查看工作计划，隐藏目标和子智能体', () =>
  workbench(async (ctx) => {
    const { page: p, open, menu, commandWrites, lifecycleWrites } = ctx
    const reads = []
    await p.route('**/targets/west/threads/older-id/details*', (route) => {
      reads.push([route.request().method(), new URL(route.request().url()).search])
      return route.fulfill({
        json: {
          targetId: 'west',
          epoch: ctx.versions.west.epoch,
          threadId: 'older-id',
          thread: { ...ctx.row('older-id', '历史项目'), attached: false, status: 'notLoaded' },
          lastPlan: { turnId: 'older', steps: [{ step: '先前记录', status: 'completed' }] },
          lastPlanConfirmedAt: Date.UTC(2026, 4, 24, 12),
        },
      })
    })
    await button(p, '加载更多会话 · west').click()
    await open('历史项目')
    await button(p, '恢复会话').waitFor()
    const trigger = button(p, '当前会话更多操作')
    for (const group of groups) {
      for (const key of ['Enter', 'Space']) {
        await trigger.click()
        await button(menu, '展开全部操作').click()
        // CHECK task-keys-history-gate
        assert.equal(await menu.getByRole('button', { name: /^(任务目标|子智能体)$/ }).count(), 0)
        await press(p, button(region(menu, group), '工作计划'), key)
        const panel = dialog(p, '工作计划')
        await panel.getByText(/历史 · 上次确认/).waitFor()
        // CHECK task-keys-history-read
        assert.deepEqual(reads.splice(0), [['GET', '?section=plan']])
        assert.equal(await panel.getByRole('button', { name: /更新工作计划|任务目标|继续讨论/ }).count(), 0)
        await button(panel, '关闭工作计划').click()
        await gone(panel)
        await active(trigger)
        assert.deepEqual([commandWrites, lifecycleWrites], [[], []])
      }
    }
  }))

test('桌面单击常用操作中的终端摘要仅核对当前会话，清单返回后就地更新', () =>
  terminal(
    async ({ p, menu, messages, openFrames, binary, sockets, panel, versions }) => {
      await button(p, '当前会话更多操作').click()
      await button(menu, '展开全部操作').click()
      const common = region(menu, '常用操作')
      const inspect = common.getByRole('button', { name: /刷新终端状态，终端/ })
      await inspect.filter({ hasText: '运行中' }).waitFor()
      // CHECK task-keys-inspect-place
      assert.equal(await region(menu, '全部操作').locator('.terminal-summary').count(), 0)
      assert.equal(sockets.length, 0)
      await inspect.click()
      await inspect.filter({ hasText: '前台空闲' }).waitFor()
      // CHECK task-keys-inspect-click
      assert.deepEqual(
        messages.map(({ type, targetId, threadId, epoch }) => [type, targetId, threadId, epoch]),
        [['inspect', 'east', 'shared', versions.east.epoch]],
      )
      assert.equal(sockets.length, 1)
      assert.deepEqual([openFrames(), binary], [[], []])
      assert.ok(await inspect.isEnabled())
      assert.equal(await inspect.getAttribute('aria-busy'), 'false')
      assert.equal(await panel.count(), 0)
    },
    {},
    (ws, frame) => {
      if (frame.type === 'inspect') send(ws, { type: 'inventory', slots: [slot(2, 'idle', 1700000000005)] })
    },
    ({ a }) => {
      a.terminalSlots = [slot(2, 'active')]
    },
  ))
