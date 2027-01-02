import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (container, name) => container.getByRole('button', { name, exact: true })
const timeout = {
  status: 503,
  json: { code: 'TARGET_READ_UNAVAILABLE', detail: '目标读取超时，请重试。' },
}

test('W11-040–044 H060 keeps the selected directory on a stall or timeout, distinguishes a cycle from a final page', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, lifecycleWrites, versions } = ctx
    page.setDefaultTimeout(6000)
    await loginWorkspace(ctx)
    const requests = []
    const head = '/fixture/first',
      second = '/fixture/second',
      third = '/fixture/third'
    const scope = { targetId: 'west', epoch: versions.west.epoch }
    const batch = (paths, nextCursor) => ({ json: { ...scope, paths, nextCursor } })
    const replies = [
      batch([head], 'a'),
      batch(['/fixture/invalid'], 'a'),
      timeout,
      batch([head, second], 'b'),
      batch([third], 'a'),
      batch([], 'a'),
      batch([second], 'b'),
      batch([second, third], null),
    ]
    await page.route('**/targets/west/directories*', (route) => {
      const req = route.request()
      requests.push([req.method(), new URL(req.url()).searchParams.get('cursor')])
      return route.fulfill(replies[requests.length - 1])
    })
    await button(page, '新建会话').click()
    const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
    await dialog.getByLabel('新建会话连接').selectOption('west')
    await button(dialog, '工作目录').click()
    const more = button(dialog, '加载更多目录')
    const finish = button(dialog, '选择此目录')
    const selected = dialog.getByLabel('已选工作目录')
    const hint = dialog.getByText(/目录超过读取预算/)
    const rows = dialog.locator('.workspace-choice small')
    await dialog.getByRole('radio', { name: /first/ }).check()
    for (const message of ['目录分页未推进。', timeout.json.detail]) {
      await more.click()
      await dialog.getByRole('alert').filter({ hasText: message }).waitFor()
      assert.deepEqual(await rows.allTextContents(), [head])
      assert.equal(await selected.innerText(), head)
      assert.ok((await finish.isEnabled()) && (await more.isEnabled()))
      assert.equal(await hint.count(), 0)
    }
    await more.click()
    await dialog.getByRole('radio', { name: /second/ }).waitFor()
    assert.deepEqual(await rows.allTextContents(), [head, second])
    assert.equal(await dialog.getByRole('alert').count(), 0)
    await more.click()
    await hint.waitFor()
    assert.deepEqual(await rows.allTextContents(), [head, second, third])
    assert.equal(await selected.innerText(), head)
    assert.ok(await finish.isEnabled())
    assert.equal(await more.count(), 0)

    await button(dialog, '刷新目录').click()
    await more.waitFor()
    assert.equal((await rows.count()) + (await selected.count()) + (await hint.count()), 0)
    assert.ok(await finish.isDisabled())
    await more.click()
    await dialog.getByRole('radio', { name: /second/ }).check()
    await more.click()
    await dialog.getByRole('radio', { name: /third/ }).waitFor()
    assert.equal(await selected.innerText(), second)
    assert.deepEqual(await rows.allTextContents(), [second, third])
    assert.equal((await more.count()) + (await hint.count()) + (await dialog.getByRole('alert').count()), 0)
    assert.deepEqual(
      requests,
      [null, 'a', 'a', 'a', 'b', null, 'a', 'b'].map((cursor) => ['GET', cursor]),
    )
    assert.deepEqual(lifecycleWrites, [])
  }))

test('W14-046,048–049,051 H109 rejects a repeated execution cursor before merging, retries the same turn through the last page', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, versions, commandWrites } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    const turns = ['past', 'latest'].map((id) => ({
      id,
      status: 'completed',
      hasActivity: id === 'past',
      items: [{ id: id + '-item', type: 'agentMessage', text: id }],
    }))
    await page.route('**/threads/shared/transcript*', (route) =>
      route.fulfill({
        json: { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared', turns, nextCursor: null },
      }),
    )
    const requests = []
    const item = (id, text = id) => ({ id, text, type: 'commandExecution', status: 'completed' })
    const batch = (items, nextCursor) => ({ json: { items, nextCursor } })
    const replies = [
      batch([item('newest')], 'a'),
      batch([item('invalid')], 'a'),
      batch([item('middle'), item('newest', 'stale copy')], 'b'),
      batch([item('invalid')], 'a'),
      timeout,
      batch([item('oldest'), item('middle', 'stale copy')], null),
    ]
    await page.route('**/turns/*/activity?*', (route) => {
      const req = route.request(),
        url = new URL(req.url())
      requests.push([req.method(), url.pathname, Object.fromEntries(url.searchParams)])
      return route.fulfill(replies[requests.length - 1])
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await button(page, '执行记录').click()
    const panel = page.locator('.turn-activity')
    const more = button(panel, '加载更早执行记录')
    const retry = button(panel, '重试')
    const rows = panel.locator('.tool-item pre')
    const alert = panel.getByRole('alert')
    const expectIssue = async (trigger, message, previous) => {
      await trigger.click()
      await alert.filter({ hasText: message }).waitFor()
      assert.deepEqual(await rows.allTextContents(), previous)
      assert.ok((await retry.isEnabled()) && (await more.isEnabled()))
    }
    const stalled = '执行记录分页游标未推进。'
    await expectIssue(more, stalled, ['newest'])
    await retry.click()
    await panel.getByText('middle', { exact: true }).waitFor()
    assert.equal(await alert.count(), 0)
    await expectIssue(more, stalled, ['middle', 'newest'])
    await expectIssue(retry, timeout.json.detail, ['middle', 'newest'])
    await retry.click()
    await panel.getByText('oldest', { exact: true }).waitFor()
    assert.deepEqual(await rows.allTextContents(), ['oldest', 'middle', 'newest'])
    assert.equal((await more.count()) + (await retry.count()) + (await alert.count()), 0)
    assert.deepEqual(
      requests,
      [null, 'a', 'a', 'b', 'b', 'b'].map((cursor) => [
        'GET',
        '/api/v2/targets/east/threads/shared/turns/past/activity',
        { limit: '30', archived: 'false', ...(cursor ? { cursor } : {}) },
      ]),
    )
    assert.deepEqual(commandWrites, [])
  }))
