import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })

test('W22-157 a device expiry retires late private reads before a new workspace administrator arrives', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, api, controls, reads, writes } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      await controls.waitForLiveSelection('east', 'shared')
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await page.locator('.quota-control').waitFor()
      const terminal = button(page, 'SSH 终端')
      await terminal.waitFor()
      assert.equal(await button(page, '用户管理').count(), 0)
      await page.evaluate(() => {
        const fetch = window.fetch.bind(window)
        window.fetch = (path, init) => {
          if (!String(path).endsWith('/targets/east/threads/shared/models')) return fetch(path, init)
          return new Promise((resolve) => {
            window.previousCatalog = {
              signal: init.signal,
              finish: () =>
                resolve(
                  Response.json({
                    available: true,
                    provider: 'fixture',
                    items: [
                      {
                        model: 'old-catalog',
                        displayName: '上一工作区模型',
                        supportedReasoningEfforts: [{ reasoningEffort: 'medium' }],
                      },
                    ],
                  }),
                ),
            }
          })
        }
      })
      const failedRead = api + '/targets/east/threads/shared/permission-profiles'
      controls.expireOnRead = failedRead
      const expired = page.waitForResponse(
        (response) => new URL(response.url()).pathname === failedRead && response.status() === 401,
      )
      const identityReads = () => reads.filter((path) => path === api + '/auth/session').length
      const before = identityReads()
      await page.getByRole('button', { name: /^模型与权限：.+/ }).click()
      await expired
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      assert.ok(identityReads() > before)
      assert.equal(await terminal.count(), 0)
      assert.equal(await page.locator('.quota-control,.thread-entry,.model-permissions-dialog').count(), 0)
      const offset = reads.length
      const writesBefore = writes.length
      controls.secondAccount = true
      await page.getByLabel('用户名', { exact: true }).fill('fixture')
      await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
      await button(page, '登录').click()
      await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
      await button(page, '用户管理').waitFor()
      assert.ok(
        await page.evaluate(async () => {
          const { signal, finish } = window.previousCatalog
          finish()
          await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
          return signal.aborted
        }),
      )
      assert.equal(await page.getByText(/项目 A 最近消息|上一工作区模型/).count(), 0)
      assert.equal(await page.locator('.quota-control,.thread-entry,.model-permissions-dialog').count(), 0)
      assert.equal(await terminal.count(), 0)
      assert.ok(!reads.slice(offset).some((p) => /\/targets\/(east|west)\//.test(p)))
      assert.deepEqual(writes.slice(writesBefore), [api + '/auth/login'])
      assert.deepEqual([ctx.settingsWrites, ctx.commandWrites, ctx.lifecycleWrites], [[], [], []])
    },
    { terminal: true },
  ))
