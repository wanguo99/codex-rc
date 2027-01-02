// The initial active projection can be usable before the historical read.
// Keep this ordering separate from shared.test's explicit scan on refresh.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

test('W08-113 first history read expires while the scan button is already available', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, api, writes, scanWrites, commandWrites, lifecycleWrites } = ctx
    const gate = Promise.withResolvers()
    const path = api + '/targets/east/threads'
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    try {
      const held = page.waitForRequest((r) => r.method() === 'GET' && new URL(r.url()).pathname === path)
      await page.route(
        '**/api/v2/targets/east/threads?*',
        async (route) => {
          await gate.promise
          return route.fallback()
        },
        { times: 1 },
      )
      const [read] = await Promise.all([held, loginWorkspace(ctx)])
      const offset = writes.length
      const scan = page.getByRole('button', { name: '扫描会话', exact: true })
      assert.ok(await scan.isEnabled())
      assert.ok((await page.locator('.thread-row').count()) > 0)
      const denied = page.waitForResponse((response) => response.request() === read)
      controls.expireOnRead = path
      gate.resolve()
      assert.equal((await denied).status(), 401)
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      await page.locator('.workspace').waitFor({ state: 'detached' })
      assert.equal(await scan.count(), 0)
      assert.equal(await page.locator('.thread-row').count(), 0)
      assert.equal(controls.expireOnRead, '')
      assert.deepEqual([commandWrites, lifecycleWrites, scanWrites, writes.slice(offset)], [[], [], [], []])
    } finally {
      gate.resolve()
    }
  }))
