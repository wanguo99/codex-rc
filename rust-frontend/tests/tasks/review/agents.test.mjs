import assert from 'node:assert/strict'
import { test } from 'node:test'
import { panel } from '../panel.mjs'
import { withWorkspaceFixture } from '../../workspace/fixture.mjs'
import { loginWorkspace } from '../../workspace/login.mjs'
import { openSessionMenu, allSessionActions, commonSessionActions } from '../../session-inspection.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })

test('W19-001 task entries agree in the title, favorites and full menu without opening, resuming or writing', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, created, sessionRow, statusFilter, lifecycleWrites, commandWrites } = ctx
    page.setDefaultTimeout(8500)
    ctx.updateAttention(false, undefined, false)
    created.push({
      target: 'west',
      archived: true,
      thread: { ...ctx.row('created-1', '已归档示例'), attached: false, status: 'notLoaded' },
    })
    const requests = []
    page.on('request', (request) => {
      const path = new URL(request.url()).pathname
      if (/\/(details|resume|goal|messages|plan-tool|plan-release)$/.test(path)) requests.push(path)
    })
    await loginWorkspace(ctx)
    const links = ['工作计划', '任务目标', '子智能体']
    for (const [name, available] of [
      ['项目 A', 3],
      ['历史项目', 1],
      ['已归档示例', 0],
    ]) {
      if (available === 1) await button(page, '加载更多会话 · west').click()
      if (!available) await statusFilter.selectOption('archived')
      await sessionRow(name).locator('.thread-row').click()
      await page.getByRole('heading', { name, exact: true }).waitFor()
      const header = button(page.locator('.chat-header'), '工作计划')
      if (available) await header.waitFor()
      assert.equal(await header.count(), available ? 1 : 0, name)
      const menu = await openSessionMenu(page)
      for (const group of [commonSessionActions(menu), await allSessionActions(menu)]) {
        const shown = await Promise.all(links.map((label) => button(group, label).count()))
        assert.deepEqual(
          shown,
          links.map((_, i) => Number(i < available)),
          name,
        )
      }
      await page.keyboard.press('Escape')
      await menu.waitFor({ state: 'hidden' })
    }
    assert.deepEqual([requests, lifecycleWrites, commandWrites], [[], [], []])
  }))

test('W19-068/069 a canceled, mismatched or non-primary backdrop gesture cannot close a task', async (t) => {
  for (const section of ['goal', 'children']) {
    const page = await panel(t, { section })
    const counts = await page.evaluate(async () => {
      let closed = 0
      task.props.onClose = () => closed++
      await task.resolve(0, { hasGoals: false, hasChildren: false })
      const backdrop = document.querySelector('.modal-scrim')
      const body = backdrop.querySelector('.dialog')
      function fire(node, type, pointerId = 1, isPrimary = true) {
        node.dispatchEvent(new PointerEvent(type, { pointerId, isPrimary, bubbles: true, button: 0 }))
      }
      const results = []
      for (const [start, end, primary, canceled] of [
        [body, 1, true, false],
        [backdrop, 2, true, false],
        [backdrop, 1, false, false],
        [backdrop, 1, true, true],
        [backdrop, 1, true, false],
      ]) {
        fire(start, 'pointerdown', 1, primary)
        if (canceled) fire(backdrop, 'pointercancel')
        fire(backdrop, 'pointerup', end, primary)
        backdrop.click()
        await window.Vue.nextTick()
        results.push(closed)
      }
      return [results, task.writes]
    })
    assert.deepEqual(counts, [[0, 0, 0, 0, 1], []], section)
  }
})

test('W19-077/078/091/092/093/096/098 capabilities, uncommon statuses and child errors remain distinct on refresh', async (t) => {
  const page = await panel(t, { section: 'children' })
  const read = async (data) => page.evaluate((data) => task.resolve(task.reads.length - 1, data), data)
  const refresh = button(page, '刷新')
  await read({ hasChildren: false })
  const unsupported = page.getByText('当前后台无法提供子智能体信息。', { exact: true })
  await unsupported.waitFor()
  assert.equal(await page.locator('.agent-row').count(), 0)
  await refresh.click()
  await read({ hasChildren: true })
  assert.equal(await unsupported.count(), 0)
  assert.ok(await page.getByText(/暂无子智能体/).isVisible())
  const rows = [
    { id: 'failed', title: '出错任务', status: 'systemError' },
    { id: 'unknown', title: '待查任务' },
    { id: 'future', title: '其他任务', status: 'freshState' },
  ]
  await refresh.click()
  await read({ hasChildren: true, children: rows })
  assert.deepEqual(await page.locator('.agent-row > span:last-child').allTextContents(), [
    '异常 ›',
    '未知 ›',
    'freshState ›',
  ])
  assert.equal(await page.getByText(/暂无子智能体/).count(), 0)
  for (const { id, title } of rows) {
    await page.getByText(title, { exact: true }).click()
    assert.equal(await page.evaluate(() => task.reads.at(-1).child), id)
    const empty = page.getByText('暂无可显示的消息', { exact: true })
    assert.equal(await empty.count(), 0)
    await read({ turns: [] })
    assert.ok(await empty.isVisible())
    await refresh.click()
    await read({
      turns: [
        {
          id: 'one',
          items: [{ id: 'm', type: 'agentMessage', text: '回复 ' + id }],
          failureMessage: '失败 ' + id,
        },
      ],
    })
    assert.equal(await empty.count(), 0)
    assert.deepEqual(
      await page
        .locator(
          '.progress-body section article strong,.progress-body section article p,.progress-body section > .error',
        )
        .allTextContents(),
      [title, '回复 ' + id, '失败 ' + id],
    )
    assert.equal(await page.locator('.progress-body textarea,.progress-body input').count(), 0)
    await button(page, '返回子智能体').click()
    assert.equal(await page.locator('.progress-body section article').count(), 0)
  }
  assert.deepEqual(await page.evaluate(() => [task.reads.slice(3).map((r) => r.child), task.writes]), [
    ['failed', 'failed', 'unknown', 'unknown', 'future', 'future'],
    [],
  ])
})
