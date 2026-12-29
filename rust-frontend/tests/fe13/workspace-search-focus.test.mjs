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
