import { assert, button, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

async function discussion({ page: p, open }) {
  const text = ['~~~js', 'answer()', '~~~', '', '|名称|说明|', '|---|---|', '|示例|普通文字|'].join('\n')
  await p.route('**/targets/east/threads/shared/transcript*', (r) =>
    r.fulfill({
      json: {
        targetId: 'east',
        threadId: 'shared',
        epoch: 'east-epoch',
        nextCursor: null,
        turns: ['earlier', 'current'].map((id) => ({
          id,
          status: 'completed',
          hasActivity: true,
          items: [{ id: id + '-r', type: 'agentMessage', text: id === 'current' ? text : '先前讨论' }],
        })),
      },
    }),
  )
  await p.route('**/turns/*/activity?*', (r) => {
    const title = r.request().url().includes('/earlier/') ? '历史' : '最新'
    return r.fulfill({
      json: {
        items: [
          {
            id: 'fixture-' + title,
            type: 'commandExecution',
            status: 'completed',
            text: title + '模拟命令',
            output: title + '模拟输出',
          },
        ],
        nextCursor: null,
      },
    })
  })
  await open()
  await p.getByText('先前讨论', { exact: true }).waitFor()
}

test('mobile markdown table content consumes reading taps, code body does not', () =>
  workbench(async (ctx) => {
    const { page: p, chat, input, commandWrites } = ctx
    await discussion(ctx)
    const code = chat.locator('pre code')
    const table = chat.getByRole('cell', { name: '示例' })
    await table.tap()
    await tick(p)
    // CHECK probes-mid-table-body
    assert.ok(await input.isVisible())
    assert.equal(await table.evaluate((el) => el.closest('.table-scroll').tabIndex), 0)
    await code.tap()
    await gone(input)
    // CHECK probes-mid-code-body
    assert.ok(await p.locator('.workspace.chat-reading').isVisible())
    await button(chat, '复制代码').tap()
    await tick(p)
    assert.equal(await input.isVisible(), false)
    await table.tap()
    await tick(p)
    assert.equal(await input.isVisible(), false)
    await code.tap()
    await input.waitFor()
    assert.equal(commandWrites.length, 0)
  }, phone))

for (const historical of [true, false]) {
  test(`mobile activity tap target differs for historical=${historical}`, () =>
    workbench(async (ctx) => {
      const { page: p, chat, input, commandWrites } = ctx
      await discussion(ctx)
      const row = historical ? button(chat, '执行记录') : chat.getByRole('switch', { name: '实时执行记录' })
      await row.tap()
      const title = historical ? '历史' : '最新'
      const panel = chat.locator('.turn-activity')
      const command = panel.getByText(title + '模拟命令', { exact: true })
      await command.tap()
      await tick(p)
      // CHECK probes-mid-activity-tap
      assert.equal(await input.isVisible(), !historical)
      assert.equal(await command.evaluate((el) => !!el.closest('[tabindex]:not(.transcript)')), !historical)
      if (historical) {
        await command.tap()
        await input.waitFor()
      }
      const openDetails = button(panel, '查看输出详情')
      await openDetails.tap()
      const detail = p.getByRole('dialog', { name: '输出详情' })
      await detail.getByText(title + '模拟输出', { exact: true }).tap()
      await tick(p)
      // CHECK probes-mid-activity-dialog
      assert.ok(await detail.isVisible())
      assert.equal(await p.locator('.workspace.chat-reading').count(), historical ? 1 : 0)
      await button(detail, '关闭详情').tap()
      await gone(detail)
      assert.equal(await input.isVisible(), !historical)
      assert.equal(commandWrites.length, 0)
    }, phone))
}
