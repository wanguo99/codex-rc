// P2-06 F16-035/048. Chromium, original frontend and stock workspace test fixture.
import assert from 'node:assert/strict'
import test from 'node:test'
import { openSessionActions } from '../frontend/tests/session-inspection.mjs'
import { withWorkspaceFixture } from '../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../frontend/tests/workspace/login.mjs'

const path = '**/targets/east/threads/shared'
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const opening = (ctx, n, nextCursor) => ({
  targetId: 'east',
  epoch: ctx.versions.east.epoch,
  threadId: 'shared',
  turns: [
    {
      id: 'turn-' + n,
      status: 'completed',
      items: [{ id: 'answer', type: 'agentMessage', text: 'fixture page ' + n }],
    },
  ],
  nextCursor,
  prefetchOlder: false,
})

for (const [scenario, depth, expected] of [
  ['found', 3, 4],
  ['allowance', 2, 4],
  ['maximum', 80, 32],
  ['repeated', 5, 2],
  ['temporary', 5, 2],
  ['denied', 5, 2],
]) {
  test('restore bounded history · ' + scenario, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow } = ctx
      page.setDefaultTimeout(8500)
      ctx.updateAttention(false, undefined, false)
      const requests = []
      const marker = {
        turn: 'turn-' + (scenario === 'found' ? 4 : 100),
        item: 'answer',
        block: 0,
        fraction: 0,
        pages: depth,
        width: 0,
        offset: 0,
      }
      await page.route(path + '/reading?*', (route) => route.fulfill({ json: { revision: 3, mark: marker } }))
      const attempted = Promise.withResolvers()
      await page.route(path + '/transcript?*', async (route) => {
        const pos = new URL(route.request().url()).searchParams.get('cursor')
        const n = pos ? Number(pos) : 1
        requests.push(n)
        if (n === expected) attempted.resolve()
        if (n === 2 && scenario === 'temporary')
          return route.fulfill({ status: 503, json: { code: 'TARGET_READ_UNAVAILABLE' } })
        if (n === 2 && scenario === 'denied')
          return route.fulfill({ status: 403, json: { code: 'FORBIDDEN' } })
        const next = scenario === 'repeated' ? '2' : String(n + 1)
        await route.fulfill({ json: opening(ctx, n, next) })
      })
      await loginWorkspace(ctx)
      const row = sessionRow('项目 A')
      await row.locator('.thread-row').click()
      await Promise.race([
        attempted.promise,
        page.waitForTimeout(8000).then(() => {
          throw Error('missing continuation')
        }),
      ])
      const first = page.locator('.transcript').getByText('fixture page 1', { exact: true })
      if (scenario === 'denied') {
        await row.waitFor({ state: 'detached' })
        assert.equal(await first.count(), 0)
      } else {
        await first.waitFor()
        const older = page.locator('.transcript').getByText('fixture page 4', { exact: true })
        if (scenario === 'found') await older.waitFor()
        else assert.equal(await older.count(), 0)
      }
      assert.deepEqual(
        requests,
        Array.from({ length: expected }, (_, i) => i + 1),
      )
      assert.equal(ctx.lifecycleWrites.length, 0)
    })
  })
}

test('independent preview cancels old chunks and leaves the chat position unchanged', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    let reads = 0,
      writes = 0
    page.on('request', (r) => {
      if (r.method() === 'PATCH' && r.url().includes('/reading?')) writes++
    })
    await page.route(path + '/transcript?*', (route) => {
      reads++
      return route.fulfill({ json: opening(ctx, 1, 'older') })
    })
    await page.route(path + '/history-search', (route) =>
      route.fulfill({
        json: {
          scanned: 3,
          partialCount: 0,
          nextCursor: null,
          limitReached: false,
          matches: ['one', 'two', 'failed'].map((turnId) => ({
            turnId,
            itemId: 'same',
            role: 'agent',
            excerpt: 'match in ' + turnId,
          })),
        },
      }),
    )
    const held = Promise.withResolvers()
    const chunks = []
    await page.route(path + '/items/same?*', async (route) => {
      const params = new URL(route.request().url()).searchParams
      const turn = params.get('turnId'),
        offset = Number(params.get('offset'))
      chunks.push([turn, offset])
      if (turn === 'failed') return route.fulfill({ status: 503, json: { code: 'TARGET_READ_UNAVAILABLE' } })
      if (turn === 'one') await held.promise
      const text = turn === 'one' ? 'obsolete' : offset ? ' second' : 'first'
      await route.fulfill({ json: { text, totalLength: 12, nextOffset: offset ? null : 5 } }).catch(() => {})
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const latest = page.locator('.transcript').getByText('fixture page 1', { exact: true })
    await latest.waitFor()
    const footprint = [reads, writes]
    await button(await openSessionActions(page), '查找消息').click()
    await page.getByLabel('查找已加载消息').fill('match')
    await button(page, '搜索更早历史').click()
    const panel = page.getByRole('dialog', { name: '搜索会话历史' })
    await button(panel, '开始搜索').click()
    const open = button(panel, '查看原消息')
    try {
      const started = page.waitForRequest(path + '/items/same?*')
      await open.first().click()
      await started
      const abandoned = page.waitForEvent('requestfailed', {
        predicate: (r) => r.url().includes('/items/same?'),
      })
      await open.nth(1).click()
      assert.equal((await abandoned).failure().errorText, 'net::ERR_ABORTED')
      held.resolve()
      const preview = panel.locator('.history-search-preview')
      await button(preview, '加载更多原文').click()
      await preview.getByText('first second', { exact: true }).waitFor()
      assert.deepEqual(chunks, [
        ['one', 0],
        ['two', 0],
        ['two', 5],
      ])
      await open.last().click()
      await panel.locator('.error').waitFor()
      await preview.getByText('first second', { exact: true }).waitFor()
      await button(preview, '关闭').click()
      await preview.waitFor({ state: 'detached' })
      await button(panel, '关闭历史搜索').click()
      await latest.waitFor()
      assert.deepEqual([reads, writes], footprint)
      assert.equal(ctx.commandWrites.length, 0)
    } finally {
      held.resolve()
    }
  })
})
