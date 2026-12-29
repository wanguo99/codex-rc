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
