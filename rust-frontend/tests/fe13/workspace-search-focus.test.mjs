import assert from 'node:assert/strict'
import test from 'node:test'
import { openSessionActions } from '../session-inspection.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (area, name) => area.getByRole('button', { name, exact: true })
const focused = (item) => item.evaluate((node) => node === document.activeElement)
test('FE13.12 closing search restores lost focus without overriding another control', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await ctx.sessionRow('项目 A').locator('.thread-row').click()
    const input = page.getByLabel('会话消息输入', { exact: true })
    await input.fill('保留搜索之前的草稿')
    const query = page.getByLabel('查找已加载消息')
    const trigger = button(page, '当前会话更多操作')
    for (const moved of [false, true]) {
      await button(await openSessionActions(page), '查找消息').click()
      await query.waitFor()
      assert.equal(await focused(query), true)
      if (moved) {
        await button(page, '关闭消息查找').evaluate((control) => {
          control.click()
          document.querySelector('textarea[aria-label="会话消息输入"]').focus()
        })
      } else await query.press('Escape')
      await query.waitFor({ state: 'detached' })
      await page.evaluate(() => new Promise((done) => requestAnimationFrame(done)))
      assert.equal(await focused(moved ? input : trigger), true)
      assert.equal(await input.inputValue(), '保留搜索之前的草稿')
      assert.deepEqual(ctx.commandWrites, [])
    }
  }))

for (const archived of [false, true]) {
  test('W12-278 mobile local search restores menu focus · ' + (archived ? 'archive' : 'current'), () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, menu } = ctx
        page.setDefaultTimeout(5000)
        ctx.updateAttention(false, undefined, false)
        const title = archived ? '归档样例' : '项目 A'
        if (archived)
          ctx.created.push({ target: 'west', archived: true, thread: ctx.row('created-1', title) })
        await loginWorkspace(ctx)
        if (archived) await ctx.statusFilter.selectOption('archived')
        await ctx.sessionRow(title).locator('.thread-row').tap()
        await page.locator('.chat-heading').getByText(title, { exact: true }).waitFor()
        const requests = []
        page.on('request', (request) => {
          if (/\/(details|history-search)$/.test(new URL(request.url()).pathname))
            requests.push(request.method())
        })
        const trigger = button(page, '当前会话更多操作')
        await trigger.tap()
        await button(menu.getByRole('region', { name: '全部操作', exact: true }), '查找消息').tap()
        const query = page.getByLabel('查找已加载消息', { exact: true })
        await query.waitFor()
        assert.equal(await focused(query), true)
        await button(page, '关闭消息查找').tap()
        await query.waitFor({ state: 'detached' })
        await page.evaluate(
          () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
        )
        assert.deepEqual(
          [requests, ctx.commandWrites, ctx.lifecycleWrites, ctx.interactionWrites],
          [[], [], [], []],
        )
        assert.equal(await focused(trigger), true)
      },
      {
        viewport: { width: 390, height: 820 },
        hasTouch: true,
        holdVersions: () => true,
        personal: { revision: 3, settings: { sessionMenuActions: ['search', 'details'] } },
      },
    ),
  )
}
