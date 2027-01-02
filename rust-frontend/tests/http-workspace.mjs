import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

test('optional placeholder reads leave chat, SSH enrollment and authorized user management usable', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, commandWrites, windowWrites, environmentWrites } = ctx
      page.setDefaultTimeout(9000)
      ctx.updateAttention(false, undefined, false)
      const seen = new Set()
      const empty = { items: [] }
      const stubs = {
        'admin/account-tickets': empty,
        'admin/open-invitations': empty,
        'admin/updates': { configurable: false, managed: false, state: 'idle' },
        'environment-requests': empty,
        'targets/east/limits': { available: false, items: [], updatedAt: 0 },
        notifications: { enabled: false, bark: false, publicKey: '' },
      }
      await page.route('**/api/v2/**', async (route) => {
        const req = route.request()
        const name = new URL(req.url()).pathname.slice('/api/v2/'.length)
        if (name === 'admin/users')
          return route.fulfill({
            json: {
              items: [
                {
                  id: 'fixture',
                  username: 'synthetic-manager',
                  platformRole: 'admin',
                  enabled: true,
                  createdAt: 1,
                },
              ],
            },
          })
        if (!(name in stubs)) return route.fallback()
        seen.add(req.method() + ' ' + name)
        return route.fulfill({ headers: { 'X-RC-Stub': 'true' }, json: stubs[name] })
      })
      await loginWorkspace(ctx)
      const button = (name) => page.getByRole('button', { name, exact: true })
      await sessionRow('项目 A').locator('.thread-row').click()
      const input = page.getByLabel('会话消息输入', { exact: true })
      await input.fill('未发送的合成草稿')
      await page.locator('.chat .transcript').getByText('项目 A 最近消息', { exact: true }).waitFor()
      await button('连接管理').click()
      await button('添加 Codex 设备').click()
      await page.getByRole('dialog', { name: '新增 SSH 连接' }).waitFor()
      await button('关闭新增连接').click()
      await button('关闭管理面板').click()
      await button('用户管理').click()
      await page.getByText('synthetic-manager', { exact: true }).waitFor()
      await button('关闭管理面板').click()
      await button('系统设置').click()
      const panel = page.getByRole('dialog', { name: '系统设置' })
      await panel.getByRole('tab', { name: '通知' }).click()
      await panel.getByText(/操作未确认/).waitFor()
      assert.equal(await button('开启推送').count(), 0)
      await button('关闭设置').click()
      assert.equal(await input.inputValue(), '未发送的合成草稿')
      assert.deepEqual(seen, new Set(Object.keys(stubs).map((path) => 'GET ' + path)))
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(windowWrites, [])
      assert.deepEqual(environmentWrites, [])
    },
    { updates: [] },
  ))
