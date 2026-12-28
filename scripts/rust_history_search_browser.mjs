// F16-027/028. UI-only checks with the original workspace's synthetic server.
// Run with node --test beside a frozen frontend/dist and frontend/node_modules.
import assert from 'node:assert/strict'
import test from 'node:test'
import { openSessionActions } from '../frontend/tests/session-inspection.mjs'
import { withWorkspaceFixture } from '../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../frontend/tests/workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
function pageData(excerpt, nextCursor = null) {
  return {
    matches: excerpt ? [{ turnId: 'turn', itemId: 'hit', role: 'agent', excerpt }] : [],
    nextCursor,
    scanned: 1,
    partialCount: 0,
    limitReached: false,
  }
}

test('a new row is searched before older pages and a summary stops further scans', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, b, created } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    for (let n = 0; n < 4; n++) {
      created.push({ target: 'west', thread: { ...b, id: 'more-' + n, title: 'fixture-' + n } })
    }
    await loginWorkspace(ctx, { expectedRows: 7 })
    const calls = []
    await page.route('**/threads/*/history-search', async (route) => {
      const { cursor, keywords, query } = route.request().postDataJSON()
      assert.equal(keywords, true)
      assert.equal(query, 'fixture-query')
      const key = new URL(route.request().url()).pathname
      calls.push({ key, cursor })
      if (calls.length === 1) return route.fulfill({ json: pageData('fixture-query excerpt', 'skip') })
      if (calls.length === 2) return route.fulfill({ json: pageData(null, 'second') })
      if (calls.length === 3) return route.fulfill({ json: { ...pageData(null), limitReached: true } })
      if (calls.length === 4) return route.fulfill({ status: 503, json: { code: 'TARGET_READ_UNAVAILABLE' } })
      return route.fulfill({ json: pageData(null) })
    })
    await button(page, '搜索会话').click()
    const query = page.getByRole('textbox', { name: '搜索会话' })
    await query.fill('fixture-query')
    await query.press('Enter')
    await page.getByText('没有匹配的会话', { exact: true }).waitFor()
    assert.equal(calls.length, 0)
    await button(page, '搜索历史消息').click()
    await page.getByText(/已查 6 个会话 · 部分内容未能检查/).waitFor()
    assert.equal(calls.length, 6)
    await button(page, '继续搜索').click()
    await page.getByText(/已查 7 个会话 · 部分内容未能检查/).waitFor()
    assert.equal(calls.length, 8)
    assert.equal(new Set(calls.slice(0, 7).map((c) => c.key)).size, 7)
    assert.ok(calls.slice(0, 7).every((c) => !c.cursor))
    assert.deepEqual(calls[7], { key: calls[1].key, cursor: 'second' })
    assert.equal(await page.locator('.thread-row').filter({ hasText: 'fixture-query excerpt' }).count(), 1)
  })
})

test('stop and close cancel only the outstanding history page; editing starts a new search', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const calls = [],
      gates = [Promise.withResolvers(), Promise.withResolvers()]
    const path = '**/targets/east/threads/shared/history-search'
    await page.route(path, async (route) => {
      const { query, cursor } = route.request().postDataJSON()
      calls.push([query, cursor])
      if (cursor) {
        const gate = gates[query === 'first' ? 0 : 1]
        await gate.promise
        await route.fulfill({ json: pageData('late') }).catch(() => {})
      } else await route.fulfill({ json: pageData(query + ' result', query + '-more') })
    })
    await sessionRow('项目 A').locator('.thread-row').click()
    await button(await openSessionActions(page), '查找消息').click()
    await page.getByLabel('查找已加载消息').fill('initial')
    await button(page, '搜索更早历史').click()
    const panel = page.getByRole('dialog', { name: '搜索会话历史' })
    const input = panel.getByLabel('历史搜索词')
    const start = button(panel, '开始搜索')
    const more = button(panel, '继续搜索更早历史')
    try {
      for (const [n, term] of ['first', 'second'].entries()) {
        await input.fill(term)
        if (n) assert.ok(await more.isDisabled())
        await start.click()
        await panel.getByText(term + ' result', { exact: true }).waitFor()
        const sent = page.waitForRequest(path)
        await more.click()
        await sent
        assert.ok((await more.isDisabled()) && (await start.isDisabled()))
        const aborted = page.waitForEvent('requestfailed', {
          predicate: (r) => r.url().endsWith('/history-search'),
        })
        await button(panel, n ? '关闭历史搜索' : '停止').click()
        assert.equal((await aborted).failure().errorText, 'net::ERR_ABORTED')
        gates[n].resolve()
        if (n) await panel.waitFor({ state: 'detached' })
        else {
          await panel.getByText('first result', { exact: true }).waitFor()
          await panel.getByText(/已扫描 1 项，匹配 1 条/).waitFor()
        }
      }
      assert.deepEqual(calls, [
        ['first', null],
        ['first', 'first-more'],
        ['second', null],
        ['second', 'second-more'],
      ])
      assert.equal(await page.getByText('late', { exact: true }).count(), 0)
      assert.ok(await page.getByLabel('查找已加载消息').isVisible())
      assert.equal(ctx.commandWrites.length, 0)
    } finally {
      for (const gate of gates) gate.resolve()
    }
  })
})
