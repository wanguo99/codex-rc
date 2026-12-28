import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { swipe } from './touch.mjs'

// The pending index refreshes before the coalesced catalog (six seconds
// for two targets). Measure rendering from the updated first page.
function firstPage({ page, api }, target, matches) {
  return page.waitForResponse(
    async (response) => {
      const url = new URL(response.url())
      return (
        url.pathname === api + '/targets/' + target + '/threads' &&
        !url.searchParams.has('cursor') &&
        response.ok() &&
        matches((await response.json()).threads)
      )
    },
    { timeout: 12000 },
  )
}

test('catalog: show one empty state only when the combined filtered list is empty', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow, deviceFilter } = ctx
    await loginWorkspace(ctx)
    controls.omitWestPage = true
    const emptyWestPage = firstPage(ctx, 'west', (rows) => rows.length === 0)
    ctx.updateAttention(false)
    await emptyWestPage
    await sessionRow('项目 B').waitFor({ state: 'detached', timeout: 5000 })
    const empty = page.getByText('没有匹配的会话', { exact: true })
    await page
      .getByRole('button', { name: /^加载更多会话/ })
      .first()
      .waitFor({ timeout: 5000 })
    await sessionRow('项目 A').waitFor()
    assert.equal(await empty.count(), 0)
    await deviceFilter.selectOption('west')
    await empty.waitFor({ timeout: 5000 })
    assert.equal(await page.locator('.thread-row').count(), 0)
    ctx.updateAttention(true)
    const pending = page.getByRole('region', { name: '待处理交互列表' })
    await pending.waitFor({ timeout: 5000 })
    assert.equal(await empty.count(), 0)
    ctx.updateAttention(false)
    await pending.waitFor({ state: 'detached', timeout: 5000 })
    await deviceFilter.selectOption('')
    await sessionRow('项目 A').waitFor()
    assert.equal(await empty.count(), 0)
    await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
    await search.fill('不存在的会话名称')
    await search.press('Enter')
    await empty.waitFor({ timeout: 5000 })
    assert.equal(await empty.count(), 1)
    await search.fill('项目 A')
    await search.press('Enter')
    await sessionRow('项目 A').waitFor()
    assert.equal(await empty.count(), 0)
  })
})

test('catalog: empty new session comes first until another message arrives', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, a, a2, b, versions } = ctx
    ctx.updateAttention(false, undefined, false)
    Object.assign(a, { lastMessageAt: 1700000001, lastInputAt: 1700000001 })
    Object.assign(a2, { lastMessageAt: 1700000002, lastInputAt: 1700000002 })
    Object.assign(b, {
      initialCreatedAt: 1700000003,
      lastMessageAt: null,
      lastInputAt: null,
      lastMessage: null,
    })
    await loginWorkspace(ctx)
    const first = (name) =>
      page.waitForFunction(
        (text) => document.querySelector('.thread-entry .session-title-text')?.textContent.trim() === text,
        name,
        { timeout: 5000 },
      )
    await page.getByLabel('会话排序', { exact: true }).selectOption('message-recent')
    await first(b.title)
    await page.setViewportSize({ width: 375, height: 680 })
    await first(b.title)
    a.lastMessageAt = 1700000004
    const updated = firstPage(ctx, 'east', (rows) =>
      rows.some((row) => row.id === a.id && row.lastMessageAt === a.lastMessageAt),
    )
    versions.east.revision++
    ctx.publish()
    await updated
    await first(a.title)
  })
})

test('catalog: a pull stays armed across a refresh of the same two targets', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, api, a, b, publish, sessionRow, scanWrites } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow(a.title).waitFor()
      await sessionRow(b.title).waitFor()
      await page.getByRole('button', { name: /加载更多会话/ }).waitFor()
      const list = page.locator('.thread-list')
      const preview = page.locator('.pull-refresh').filter({ hasText: '松开刷新' })
      await swipe(list, 140, 0, 180, 'hold')
      await preview.waitFor()

      // Publishing both projections in either order keeps target IDs and epochs intact.
      a.title = '更新东侧'
      b.title = '更新西侧'
      const refresh = Promise.all([
        firstPage(ctx, 'east', (rows) => rows.some((row) => row.title === a.title)),
        firstPage(ctx, 'west', (rows) => rows.some((row) => row.title === b.title)),
      ])
      publish()
      await refresh
      await sessionRow(a.title).waitFor()
      await sessionRow(b.title).waitFor()
      assert.ok(await preview.isVisible())
      assert.deepEqual(scanWrites, [])
      await list.evaluate((el) => {
        const release = new Event('touchend', { bubbles: true, cancelable: true })
        el.dispatchEvent(Object.assign(release, { touches: [], changedTouches: [{ identifier: 7 }] }))
      })
      await page.locator('.list-heading').getByText('扫描完成', { exact: true }).waitFor()
      assert.deepEqual(scanWrites.slice().sort(), [api + '/targets/east/scan', api + '/targets/west/scan'])
    },
    { hasTouch: true, viewport: { width: 390, height: 820 }, holdVersions: () => true },
  )
})
