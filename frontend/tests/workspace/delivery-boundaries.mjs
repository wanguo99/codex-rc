import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { onNextMessagePreflight } from './message-preflight.mjs'

async function select(ctx, name) {
  await ctx.showSessionList()
  await ctx.sessionRow(name).locator('.thread-row').click()
  await ctx.page.locator('.chat-heading').getByText(name, { exact: true }).waitFor()
}

for (const width of [390, 1280])
  test('W17-010–012: pending, muted and nonblocking input hints at ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, menu, commandWrites } = ctx
        page.setDefaultTimeout(8000)
        ctx.updateAttention(false, undefined, false)
        controls.controlStatusOverride = {
          canSend: false,
          needsAttention: true,
          blockingAttention: width === 390 ? undefined : true,
        }
        await loginWorkspace(ctx)
        await select(ctx, '项目 A')
        const input = page.getByPlaceholder('等待交互后发送 · Shift+Enter 换行')
        await input.fill('稍后再发送')
        await input.press('Enter')
        assert.equal(await page.locator('button.send').isDisabled(), true)
        await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
        await menu.getByRole('button', { name: '会话勿扰', exact: true }).click()
        await page.getByPlaceholder('暂不可发送 · Shift+Enter 换行').waitFor()
        await menu.getByLabel('关闭会话管理').click()
        assert.deepEqual(commandWrites, [])
        controls.controlStatusOverride = { canSend: true, needsAttention: true, blockingAttention: false }
        await select(ctx, '辅助项目')
        await page.getByPlaceholder('Enter 发送 · Shift+Enter 换行').fill('非阻塞待办')
        await page.locator('button.send:enabled').waitFor()
        assert.deepEqual(commandWrites, [])
      },
      { viewport: { width, height: 820 }, hasTouch: width === 390, holdVersions: () => true },
    ),
  )

test('W17-052,083–084,117: reopening the same row never releases a delayed send', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await select(ctx, '项目 A')
      const release = Promise.withResolvers()
      await onNextMessagePreflight(page, async (route) => {
        await page.evaluate(() => (window.deliveryPreflight = true))
        await release.promise
        await route.fallback()
      })
      try {
        await page.getByLabel('会话消息输入').fill('切换前的输入')
        await page.locator('button.send:enabled').click()
        await page.waitForFunction(() => window.deliveryPreflight)
        await select(ctx, '辅助项目')
        assert.equal(await page.getByText('切换前的输入', { exact: true }).count(), 0)
        await select(ctx, '项目 A')
      } finally {
        release.resolve()
      }
      await page.getByRole('button', { name: '发送失败', exact: true }).waitFor()
      assert.equal(await page.getByText('切换前的输入', { exact: true }).count(), 1)
      assert.deepEqual(commandWrites, [])
    },
    { holdVersions: () => true },
  ))
