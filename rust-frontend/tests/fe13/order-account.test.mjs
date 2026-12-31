import test from 'node:test'
import assert from 'node:assert/strict'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const initial = ['项目 A', '项目 B', '辅助项目']
const titles = (page) => page.locator('.thread-list .thread-entry .session-title-text').allTextContents()

for (const target of ['west', 'east']) {
  test(
    'W09-102/239 a conflicted reorder withdraws rebound rows until their replacement is verified · ' + target,
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, preferences, versions, sessionOrderWrites } = ctx
          page.setDefaultTimeout(5000)
          ctx.updateAttention(false, undefined, false)
          ctx.b.lastInputAt = 20
          for (const version of Object.values(versions)) version.preferencesRevision = 0
          await loginWorkspace(ctx)
          await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
          assert.deepEqual(await titles(page), initial)
          const hold = Promise.withResolvers()
          const reading = page.waitForRequest('**/targets/' + target + '/active-threads')
          await page.route('**/targets/' + target + '/active-threads', async (route) => {
            await hold.promise
            return route.fallback()
          })
          const changed = 'c'.repeat(64)
          try {
            preferences[target].scope = changed
            const [conflict, west, east] = await Promise.all([
              page.waitForResponse('**/session-order'),
              page.waitForResponse('**/targets/west/preferences'),
              page.waitForResponse('**/targets/east/preferences'),
              ctx.sessionRow('项目 A').locator('.thread-row').press('ArrowDown'),
            ])
            assert.equal(conflict.status(), 409)
            assert.deepEqual(
              sessionOrderWrites[0].targets.map((row) => row.targetId),
              ['west', 'east'],
            )
            assert.deepEqual(
              [(await west.json()).scope === changed, (await east.json()).scope === changed],
              [target === 'west', target === 'east'],
            )
            await reading
            const retained = target === 'west' ? ['项目 A', '辅助项目'] : ['项目 B']
            const row = target === 'west' ? ctx.b : ctx.a
            await ctx.sessionRow(row.title).waitFor({ state: 'detached' })
            assert.deepEqual(await titles(page), retained)
            const notices = page.getByRole('status').filter({ hasText: '其他设备已更新偏好' })
            assert.deepEqual(
              await notices.allTextContents(),
              target === 'west' ? [] : ['west · 其他设备已更新偏好，已刷新，请重新应用本次修改。'],
            )
            const replacement = '换绑后可见'
            const expected = initial.map((name) => (name === row.title ? replacement : name))
            row.title = replacement
            const suffix = '/targets/' + target + '/threads'
            const read = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith(suffix))
            hold.resolve()
            assert.equal((await read).status(), 200)
            await ctx.sessionRow(replacement).waitFor()
            await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
            assert.deepEqual(await titles(page), expected)
            assert.equal(await page.getByLabel('会话排序', { exact: true }).inputValue(), 'recent')
            assert.deepEqual([ctx.preferenceWrites.length, sessionOrderWrites.length], [0, 1])
          } finally {
            hold.resolve()
          }
        },
        { holdVersions: () => true },
      ),
  )
}

test('F09-067 W09-215 a pending keyboard move cannot follow a newly bound account', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, b, preferences, versions, sessionOrderWrites, sessionRow } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      a.lastAgentVersion = 'a'.repeat(24)
      b.lastInputAt = 20
      for (const version of Object.values(versions)) version.preferencesRevision = 0
      const edit = Promise.withResolvers()
      await page.route('**/targets/east/preferences', async (route) => {
        if (route.request().method() === 'PATCH') await edit.promise
        await route.fallback()
      })
      await loginWorkspace(ctx)
      const source = sessionRow(a.title).locator('.thread-row')
      const reorderable = page.locator('.thread-row.row-reorderable')
      const patch = (r) => r.method() === 'PATCH' && r.url().endsWith('/targets/east/preferences')
      const replacement = '同号新账号'
      const directory = Promise.withResolvers()
      let seen
      try {
        await reorderable.nth(2).waitFor()
        assert.deepEqual(await titles(page), initial)
        await Promise.all([page.waitForRequest(patch), source.click()])
        await source.press('ArrowDown')
        await reorderable.first().waitFor({ state: 'detached' })
        assert.equal(sessionOrderWrites.length, 0)
        preferences.west.scope = 'c'.repeat(64)
        preferences.west.revision = 7
        versions.west.preferencesRevision = 1
        // The active projection precedes the preference read. Give only the
        // rechecked directory the new title, after the old row is withdrawn.
        let rechecking = false
        await page.route('**/targets/west/preferences', (route) => {
          rechecking = true
          return route.fallback()
        })
        await page.route('**/targets/west/active-threads', async (route) => {
          if (rechecking) await directory.promise
          return route.fallback()
        })
        const updated = page.waitForResponse('**/targets/west/preferences')
        ctx.publish()
        assert.equal((await (await updated).json()).scope, preferences.west.scope)
        await sessionRow(initial[1]).waitFor({ state: 'detached' })
        assert.deepEqual(await titles(page), [a.title, initial[2]])
        assert.deepEqual(sessionOrderWrites, [])
        const verified = page.waitForResponse('**/targets/west/active-threads')
        b.title = replacement
        directory.resolve()
        assert.equal((await verified).status(), 200)
        await sessionRow(replacement).waitFor()
        assert.deepEqual(await titles(page), [a.title, replacement, initial[2]])
        seen = page.waitForResponse((r) => patch(r.request()))
      } finally {
        directory.resolve()
        edit.resolve()
      }
      assert.equal((await seen).status(), 200)
      await reorderable.nth(2).waitFor()
      assert.equal(preferences.east.data.seen[a.id], a.lastAgentVersion)
      assert.deepEqual(sessionOrderWrites, [])
      assert.equal(await page.getByLabel('会话排序', { exact: true }).inputValue(), 'recent')
      // A new gesture may act on the new binding with both current revisions.
      const [move] = await Promise.all([page.waitForResponse('**/session-order'), source.press('ArrowDown')])
      assert.equal(move.status(), 200)
      assert.equal(sessionOrderWrites.length, 1)
      assert.deepEqual(
        sessionOrderWrites[0].targets.map(({ targetId, scope, revision }) => [targetId, scope, revision]),
        [
          ['west', preferences.west.scope, 7],
          ['east', preferences.east.scope, 1],
        ],
      )
    },
    { holdVersions: () => true },
  ))
