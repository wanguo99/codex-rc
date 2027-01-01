import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

test('W23-064,071,101,111: an incomplete ready message never enables input', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      ctx.updateAttention(false, undefined, false)
      let opens = 0,
        bytes = 0
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((frame) => {
          if (typeof frame !== 'string') {
            bytes += frame.length
            return
          }
          if (JSON.parse(frame).type === 'open') {
            opens++
            ws.send(JSON.stringify({ type: 'ready' }))
          }
        })
      })
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
      const pane = page.getByRole('region', { name: 'SSH 终端' })
      await pane
        .locator('.notice,header button:enabled')
        .filter({ hasText: /终端数据格式不正确|粘贴/ })
        .first()
        .waitFor()
      assert.equal(await pane.getByRole('button', { name: '粘贴', exact: true }).isDisabled(), true)
      assert.equal(await pane.getByRole('button', { name: '回车', exact: true }).isDisabled(), true)
      assert.equal(await pane.getByRole('button', { name: '恢复会话', exact: true }).count(), 0)
      await pane.getByText('终端数据格式不正确。', { exact: false }).waitFor()
      assert.deepEqual([opens, bytes], [1, 0])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { terminal: true },
  ))
