import { assert, button, test } from './harness.mjs'
import { gone, phone, workbench } from './workbench.mjs'

for (const [label, options, use] of [
  ['手机', phone, 'tap'],
  ['桌面', {}, 'click'],
]) {
  test(label + '未加载历史可从标题栏看只读计划、从状态栏看目标额度，未显示终端也不能改模型', () =>
    workbench(
      async ({ page: p, versions, row, sessionRow, settingsWrites, commandWrites, lifecycleWrites }) => {
        const seen = []
        await p.route('**/targets/west/threads/older-id/details*', (route) => {
          seen.push(new URL(route.request().url()).searchParams.get('section'))
          return route.fulfill({
            json: {
              targetId: 'west',
              epoch: versions.west.epoch,
              threadId: 'older-id',
              thread: { ...row('older-id', '历史项目'), attached: false, status: 'notLoaded' },
              lastPlan: { turnId: 'history', steps: [{ step: '合成历史阶段', status: 'completed' }] },
              lastPlanConfirmedAt: 1700000000000,
            },
          })
        })
        await button(p, '加载更多会话 · west')[use]()
        await sessionRow('历史项目').locator('.thread-row')[use]()
        await button(p, '恢复会话').waitFor()
        const header = p.locator('.chat-header')
        // CHECK probe-history-terminal-hidden
        assert.equal(await button(header, 'SSH 终端').count(), 0)
        await button(header, '工作计划')[use]()
        const disclosure = p.getByRole('dialog', { name: '工作计划', exact: true })
        await disclosure.getByText('上次阶段', { exact: true })[use]()
        // CHECK probe-history-header-plan
        await disclosure.getByText('合成历史阶段', { exact: true }).waitFor()
        assert.equal(await button(disclosure, /更新工作计划|任务目标|继续讨论|应用到原会话/).count(), 0)
        assert.deepEqual(seen, ['plan'])
        await button(disclosure, '关闭工作计划')[use]()
        await gone(disclosure)
        const state = p.getByRole('group', { name: '会话状态栏' })
        const quota = button(state, /额度 30%/)
        await quota.waitFor()
        // CHECK probe-history-model-readonly
        assert.ok(await button(state, /模型与权限/).isDisabled())
        assert.ok(await button(state, /推理强度/).isDisabled())
        const permission = button(state, /选择权限模式/)
        if (await permission.isHidden()) await button(state, '展开会话状态')[use]()
        assert.ok(await permission.isDisabled())
        await quota[use]()
        const panel = p.getByRole('dialog', { name: '账户额度', exact: true })
        // CHECK probe-history-quota-open
        await panel.getByText('合成额度').waitFor()
        assert.match(await panel.innerText(), /剩余 30%/)
        await button(panel, '关闭额度详情')[use]()
        await gone(panel)
        assert.ok(await button(p, '恢复会话').isVisible())
        assert.deepEqual([settingsWrites, commandWrites, lifecycleWrites], [[], [], []])
      },
      { ...options, terminal: true },
    ),
  )
}

test('仅启用无可显示内容的状态项时保留状态栏容器，隐藏额度按钮和折叠控件', () =>
  workbench(
    async ({ page: p, open }) => {
      const limits = p.waitForResponse('**/targets/east/limits')
      await open()
      await limits
      const bar = p.getByRole('group', { name: '会话状态栏' })
      await bar.waitFor()
      // CHECK probe-usage-empty-available-fields
      assert.equal(await bar.innerText(), '')
      assert.equal(await bar.getByRole('button').count(), 0)
    },
    { personal: { revision: 3, settings: { statusFields: ['quota'] } } },
    async ({ page: p }) => {
      await p.route('**/targets/east/limits', (r) => r.fulfill({ json: { available: false, items: [] } }))
    },
  ))
