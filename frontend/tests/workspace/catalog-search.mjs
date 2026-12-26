import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

test('catalog search: partial names, paths, devices, IDs and paged message results', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    const input = page.getByRole('textbox', { name: '搜索会话' })
    const search = async (text) => {
      await input.fill(text)
      await input.press('Enter')
    }
    const rows = page.locator('.thread-row')
    const history = []
    await page.route('**/threads/*/history-search', async (route) => {
      const body = route.request().postDataJSON()
      history.push(body)
      const east = route.request().url().includes('/east/threads/shared/')
      await route.fulfill({
        json: {
          matches:
            east && body.cursor
              ? [{ turnId: 't', itemId: 'i', role: 'agent', excerpt: 'NETWORK：连接异常' }]
              : [],
          scanned: 1,
          partialCount: 0,
          nextCursor: east && !body.cursor ? 'older' : null,
        },
      })
    })
    for (const [term, count, title] of [
      ['辅助', 1, '辅助项目'],
      ['LIARY', 1, '辅助项目'],
      ['FIXT proj', 3, '项目 B'],
      ['WeS', 1, '项目 B'],
      ['A 项', 1, '项目 A'],
    ]) {
      await search(term)
      await page.waitForFunction((n) => document.querySelectorAll('.thread-row').length === n, count)
      await rows.filter({ hasText: title }).first().waitFor()
    }
    await search('network 异常')
    await page.getByText('没有匹配的会话', { exact: true }).waitFor()
    assert.equal(history.length, 0)
    await page.getByRole('button', { name: '搜索历史消息', exact: true }).click()
    await page.getByRole('button', { name: '继续搜索', exact: true }).click()
    await rows.filter({ hasText: 'NETWORK：连接异常' }).waitFor()
    assert.equal(await rows.count(), 1)
    assert.ok(history.every((q) => q.keywords && q.query === 'network 异常'))
    await search('LIARY')
    await rows.filter({ hasText: '辅助项目' }).waitFor()
    assert.equal(await rows.filter({ hasText: 'NETWORK：连接异常' }).count(), 0)
  })
})

test('catalog search: mobile pagination and delayed history stay scoped to the query', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const { page } = ctx
      const input = page.getByRole('textbox', { name: '搜索会话' })
      const search = async (text) => {
        await input.fill(text)
        await input.press('Enter')
      }
      const rows = page.locator('.thread-row')
      const continuations = []
      page.on('request', (req) => {
        const url = new URL(req.url())
        if (url.pathname.endsWith('/threads') && url.searchParams.has('cursor'))
          continuations.push(url.searchParams.get('search'))
      })
      await search('历史')
      await page.getByText('没有匹配的会话', { exact: true }).waitFor()
      await page.getByRole('button', { name: /加载更多会话/ }).click()
      await rows.filter({ hasText: '历史项目' }).waitFor()
      assert.deepEqual(continuations.sort(), ['', '历史'])
      let release, started
      const gate = new Promise((resolve) => (release = resolve))
      const seen = new Promise((resolve) => (started = resolve))
      await page.route('**/threads/*/history-search', async (route) => {
        started()
        await gate
        await route
          .fulfill({
            json: { matches: [{ excerpt: '过期的搜索片段' }], scanned: 1, nextCursor: null, partialCount: 0 },
          })
          .catch(() => {})
      })
      try {
        await page.getByRole('button', { name: '搜索历史消息', exact: true }).click()
        await seen
        await search('LIARY')
        await rows.filter({ hasText: '辅助项目' }).waitFor()
      } finally {
        release()
      }
      await page.waitForFunction(() => document.querySelectorAll('.thread-row').length === 1)
      assert.equal(await page.getByText(/过期的搜索片段/).count(), 0)
      assert.ok(await page.locator('.catalog-search-info').evaluate((el) => el.scrollWidth <= el.clientWidth))
    },
    { viewport: { width: 375, height: 670 }, hasTouch: true },
  )
})
