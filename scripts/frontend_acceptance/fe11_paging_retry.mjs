// Synthetic v2 service refusal distinct from a transport timeout or loss of access.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

test('W08-119/120 explicit retry of a service-refused continuation uses the same cursor', (t) =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const load = page.getByRole('button', { name: /加载更多会话/ })
      const old = sessionRow('项目 B')
      const next = sessionRow('历史项目')
      const message = '本次续页暂不可用'
      const alert = page.getByRole('alert').filter({ hasText: message })
      await load.waitFor()
      const requests = []
      await page.route('**/targets/west/threads?*cursor=*', async (route) => {
        const req = route.request()
        requests.push([req.method(), Object.fromEntries(new URL(req.url()).searchParams)])
        if (requests.length === 1)
          return route.fulfill({ status: 503, json: { detail: message, code: 'TARGET_READ_UNAVAILABLE' } })
        await route.fallback()
      })
      const expected = ['GET', { archived: 'false', cursor: 'older', limit: '30', search: '' }]
      await load.click()
      await alert.waitFor()
      assert.deepEqual(requests, [expected])
      assert.equal(await old.isVisible(), true)
      assert.equal(await next.count(), 0)
      assert.equal(await load.isEnabled(), true)
      assert.equal(await load.getAttribute('aria-busy'), 'false')
      await load.click()
      await next.waitFor()
      assert.deepEqual(requests, [expected, expected])
      assert.equal(await next.count(), 1)
      assert.equal(await old.isVisible(), true)
      assert.equal(await load.count(), 0)
      const samples = [await alert.count()]
      await page.waitForTimeout(1100)
      samples.push(await alert.count())
      // Scan completion and reloading the previously reached depth are separate events.
      const [restored] = await Promise.all([
        page.waitForResponse('**/targets/west/threads?*cursor=*'),
        page.getByRole('button', { name: '扫描会话', exact: true }).click(),
      ])
      assert.equal(restored.status(), 200)
      assert.equal(await restored.finished(), null)
      await next.waitFor()
      await page.getByText('扫描完成', { exact: true }).waitFor()
      await alert.waitFor({ state: 'detached' })
      samples.push(await alert.count())
      t.diagnostic(JSON.stringify({ samples }))
      assert.equal(await next.count(), 1)
      assert.deepEqual(requests, [expected, expected, expected])
      assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites], [[], [], []])
      assert.deepEqual(samples, [0, 0, 0], 'a successful retry must retire its own alert immediately')
    },
    { holdVersions: () => true },
  ))

test('W08-119/120 retry affects one cursor only and a later 401 still expires the workspace', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, api, versions, a, a2, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      const queries = []
      await page.route('**/targets/east/threads?*', async (route) => {
        const req = route.request()
        const cursor = new URL(req.url()).searchParams.get('cursor')
        if (!cursor)
          return route.fulfill({
            json: {
              targetId: 'east',
              epoch: versions.east.epoch,
              threads: [a, a2],
              loadedIds: [a.id, a2.id],
              loadedComplete: true,
              nextCursor: 'earlier',
            },
          })
        queries.push(['east', cursor, req.method()])
        if (queries.length === 1)
          return route.fulfill({
            status: 503,
            json: { detail: '东侧续页暂不可用', code: 'TARGET_READ_UNAVAILABLE' },
          })
        return route.fallback()
      })
      await page.route('**/targets/west/threads?*cursor=*', async (route) => {
        const req = route.request()
        queries.push(['west', new URL(req.url()).searchParams.get('cursor'), req.method()])
        if (queries.length === 2)
          return route.fulfill({
            status: 503,
            json: { detail: '西侧续页暂不可用', code: 'TARGET_READ_UNAVAILABLE' },
          })
        return route.fallback()
      })
      await loginWorkspace(ctx)
      const east = page.getByRole('button', { name: /加载更多会话.*east/ })
      const west = page.getByRole('button', { name: /加载更多会话.*west/ })
      const alerts = page.getByRole('alert')
      const first = alerts.filter({ hasText: '东侧续页暂不可用' })
      const second = alerts.filter({ hasText: '西侧续页暂不可用' })
      await east.click()
      await first.waitFor()
      await west.click()
      await second.waitFor()
      assert.equal(await first.isVisible(), true)
      await west.click()
      await sessionRow('历史项目').waitFor()
      assert.equal(await west.count(), 0)
      assert.equal(await second.count(), 0)
      assert.ok(await first.isVisible())
      assert.ok(await east.isEnabled())
      controls.expireOnRead = api + '/targets/east/threads'
      const [expired] = await Promise.all([
        page.waitForResponse('**/targets/east/threads?*cursor=*'),
        east.click(),
      ])
      assert.equal(expired.status(), 401)
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      await page.locator('.workspace').waitFor({ state: 'detached' })
      assert.equal(await first.count(), 0)
      assert.deepEqual(queries, [
        ['east', 'earlier', 'GET'],
        ['west', 'older', 'GET'],
        ['west', 'older', 'GET'],
        ['east', 'earlier', 'GET'],
      ])
      assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites], [[], [], []])
    },
    { holdVersions: () => true },
  ))
