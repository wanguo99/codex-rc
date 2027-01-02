import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

// The old FE11 probe published a returning page before detecting its cursor.
// Rebuild the same chain and include actual rows and search hits on the bad page.
test('FE13.14 W08-015/064 history wins duplicates and refresh rejects a cycle before publication', async (t) => {
  const page = await component(t)
  const observed = await page.evaluate(async () => {
    const { mergeActiveCatalog } = await import('/src/domain/environment.ts')
    const { continueCatalog } = await import('/src/features/catalog/catalogRefresh.ts')
    const scope = { target: 'east', epoch: 'one' }
    const merge = (live, history) =>
      mergeActiveCatalog(
        {
          ...scope,
          rows: [{ id: 'live' }, { id: 'same', status: 'active' }],
          loadedIds: ['live', 'same'],
          loadedComplete: live,
          nextCursor: null,
        },
        {
          ...scope,
          rows: [{ id: 'same', status: 'notLoaded' }, { id: 'cold' }],
          loadedIds: [],
          loadedComplete: history,
          nextCursor: 'a',
        },
      )
    const first = merge(true, true)
    const complete = [first, merge(true, false), merge(false, true), merge(false, false)].map(
      (p) => p.loadedComplete,
    )
    const sent = [],
      published = []
    let reason
    try {
      await continueCatalog(
        first,
        5,
        async (_, cursor) => {
          sent.push(cursor)
          const id = cursor === 'a' ? 'valid' : 'rejected'
          return {
            ...scope,
            loadedComplete: true,
            rows: [{ id }],
            loadedIds: [id],
            indexedHits: [id],
            nextCursor: cursor === 'a' ? 'b' : 'a',
          }
        },
        (p) => published.push(p),
        () => true,
      )
    } catch (e) {
      reason = e.message
    }
    return { first, complete, sent, published, reason }
  })
  assert.deepEqual(observed.first.rows, [{ id: 'live' }, { id: 'same', status: 'notLoaded' }, { id: 'cold' }])
  assert.deepEqual(observed.first.loadedIds, ['live'])
  assert.equal(observed.first.nextCursor, 'a')
  assert.deepEqual(observed.complete, [true, false, false, false])
  assert.deepEqual(observed.sent, ['a', 'b'])
  assert.deepEqual(
    observed.published.map((p) => p.nextCursor),
    ['b'],
  )
  assert.equal(observed.reason, '会话分页未推进。')
  const only = observed.published[0]
  assert.deepEqual(only.rows.map((r) => r.id).sort(), ['cold', 'live', 'same', 'valid'])
  assert.deepEqual(only.loadedIds, ['live', 'valid'])
  assert.deepEqual(only.indexedHits, ['valid'])
})

test('FE13.14 W08-064 the list keeps verified rows and retries the last valid cursor on demand', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, row, versions } = ctx
      const sent = []
      const replies = [
        ['中间页', 'next'],
        ['无效页', 'older'],
        ['末页', null],
      ]
      await page.route('**/targets/west/threads?*', async (route) => {
        const request = route.request()
        const cursor = new URL(request.url()).searchParams.get('cursor')
        if (!cursor) return route.fallback()
        sent.push([request.method(), cursor])
        if (sent.length > replies.length) return route.abort()
        const [title, nextCursor] = replies[sent.length - 1]
        return route.fulfill({
          json: {
            targetId: 'west',
            epoch: versions.west.epoch,
            loadedIds: [],
            loadedComplete: true,
            nextCursor,
            threads: [{ ...row('history-' + sent.length, title), status: 'notLoaded', attached: false }],
          },
        })
      })
      await loginWorkspace(ctx)
      const more = page.getByRole('button', { name: /加载更多会话/ })
      const alert = page.locator('.thread-list [role=alert]')
      await more.click()
      await sessionRow('中间页').waitFor()
      await more.click()
      await alert.filter({ hasText: '会话分页未推进。' }).waitFor()
      assert.deepEqual(sent, [
        ['GET', 'older'],
        ['GET', 'next'],
      ])
      assert.ok(await more.isEnabled())
      assert.ok(await sessionRow('项目 B').isVisible())
      assert.ok(await sessionRow('中间页').isVisible())
      assert.equal(await sessionRow('无效页').count(), 0)
      await more.click()
      await sessionRow('末页').waitFor()
      assert.deepEqual(sent, [
        ['GET', 'older'],
        ['GET', 'next'],
        ['GET', 'next'],
      ])
      assert.equal(await sessionRow('中间页').count(), 1)
      assert.equal(await sessionRow('无效页').count(), 0)
      assert.equal(await more.count(), 0)
      assert.equal(await alert.count(), 0)
      assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites], [[], []])
    },
    { holdVersions: () => true },
  ))
