import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

async function order(page, count) {
  await page.waitForFunction(
    (n) => document.querySelectorAll('.thread-entry .session-title-text').length === n,
    count,
  )
  return page.locator('.thread-entry .session-title-text').allTextContents()
}

test('F09-069/082 F21-031 filtered keyboard move keeps hidden slots before the receipt and after reload', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, preferences, sessionRow, deviceFilter, a, a2, b, created, row } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    created.push(
      { target: 'west', thread: row('hidden', '第三行') },
      { target: 'west', thread: row('last', '项目 C') },
    )
    preferences.west.manualRanks = { [b.id]: 0, hidden: 2, last: 3 }
    preferences.west.data.manualOrder = [b.id, 'hidden', 'last']
    preferences.east.manualRanks = { [a.id]: 1, [a2.id]: 4 }
    const other = structuredClone(preferences.east)
    await loginWorkspace(ctx, { expectedRows: 5 })
    await page.getByLabel('会话排序', { exact: true }).selectOption('manual')
    assert.deepEqual(await order(page, 5), ['项目 B', '项目 A', '第三行', '项目 C', '辅助项目'])
    await deviceFilter.selectOption('west')
    await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    const search = page.getByRole('textbox', { name: '搜索会话' })
    await search.fill('项目')
    await search.press('Enter')
    assert.deepEqual(await order(page, 2), ['项目 B', '项目 C'])
    const gate = Promise.withResolvers()
    await page.route('**/session-order', async (route) => {
      await gate.promise
      await route.fallback()
    })
    const source = sessionRow('项目 B').locator('.thread-row')
    const expected = ['项目 C', '项目 A', '第三行', '项目 B', '辅助项目']
    const response = page.waitForResponse('**/session-order')
    try {
      const [request] = await Promise.all([
        page.waitForRequest('**/session-order'),
        source.press('ArrowDown'),
      ])
      assert.deepEqual(request.postDataJSON(), {
        pinned: false,
        targets: [
          {
            targetId: 'west',
            connectionEpoch: ctx.versions.west.epoch,
            scope: preferences.west.scope,
            revision: 0,
            positions: { last: 0, [b.id]: 1 },
          },
        ],
      })
      assert.deepEqual(await order(page, 2), ['项目 C', '项目 B'])
      await source.press('ArrowUp')
      await search.fill('')
      await search.press('Enter')
      await deviceFilter.selectOption('')
      assert.deepEqual(await order(page, 5), expected)
      assert.deepEqual(ctx.sessionOrderWrites, [])
    } finally {
      gate.resolve()
      assert.equal((await response).status(), 200)
    }
    await page.locator('.thread-row.row-reorderable').nth(4).waitFor()
    assert.deepEqual(await order(page, 5), expected)
    assert.deepEqual(preferences.east, other)
    assert.deepEqual(preferences.west.manualRanks, { last: 0, hidden: 2, [b.id]: 3 })
    assert.deepEqual(preferences.west.data.manualOrder, ['last', 'hidden', b.id])
    assert.equal(preferences.west.revision, 1)
    await page.reload()
    await page.locator('.thread-row.row-reorderable').nth(4).waitFor()
    assert.deepEqual(await order(page, 5), expected)
    assert.equal(ctx.sessionOrderWrites.length, 1)
    assert.deepEqual(ctx.preferenceWrites, [])
  })
})
