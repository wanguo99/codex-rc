import assert from 'node:assert/strict'
import test from 'node:test'
import { openSessionActions } from '../session-inspection.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const first = '山谷中的首条结果'
const last = '山谷中的末条结果'
const fresh = '平原中的新结果'
const stalled = '山谷中的重复页内容'
const cursor = 'fixture-continuation'

async function checkLimit(ctx, touch) {
  const { page, sessionRow, a } = ctx
  const press = (where) => (touch ? where.tap() : where.click())
  page.setDefaultTimeout(7500)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const calls = []
  const path = ctx.api + '/targets/east/threads/' + a.id + '/history-search'
  await page.route('**/threads/*/history-search', (route) => {
    const request = route.request()
    const { query, cursor: following, archived, keywords } = request.postDataJSON()
    calls.push([request.method(), new URL(request.url()).pathname, query, following, archived, !!keywords])
    // The first continuation reports no forward progress. Only a manual
    // retry reaches the server's limit. A fresh search completes normally.
    if (following && calls.length === 2)
      return route.fulfill({
        json: {
          matches: [{ turnId: 'turn', itemId: 'stalled', role: 'agent', excerpt: stalled }],
          scanned: 5,
          partialCount: 0,
          nextCursor: cursor,
          limitReached: false,
        },
      })
    const restart = query === '平原'
    const limitReached = !restart && !!following
    const excerpt = restart ? fresh : limitReached ? last : first
    const itemId = restart ? 'new' : limitReached ? 'older' : 'recent'
    return route.fulfill({
      json: {
        matches: [{ turnId: 'turn', itemId, role: 'agent', excerpt }],
        scanned: restart ? 1 : 5,
        partialCount: 0,
        nextCursor: limitReached || restart ? null : cursor,
        limitReached,
      },
    })
  })
  await press(sessionRow('项目 A').locator('.thread-row'))
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await press(button(await openSessionActions(page), '查找消息'))
  await page.getByLabel('查找已加载消息', { exact: true }).fill('山谷')
  await press(button(page, '搜索更早历史'))
  const panel = page.getByRole('dialog', { name: '搜索会话历史', exact: true })
  const input = panel.getByLabel('历史搜索词')
  const start = button(panel, '开始搜索')
  const next = button(panel, '继续搜索更早历史')
  const result = (text) => panel.getByText(text, { exact: true })
  const warning = panel.getByText(/已达本次 100 页扫描上限.*结果不代表全部历史/)
  const status = panel.getByRole('status')
  const initial = ['POST', path, '山谷', null, false, false]
  const continued = ['POST', path, '山谷', cursor, false, false]
  await input.fill('山谷')
  await press(start)
  await result(first).waitFor()
  assert.ok(await next.isEnabled())
  assert.equal(await warning.count(), 0)
  assert.deepEqual(calls, [initial])
  await input.fill('平原')
  assert.ok(await next.isDisabled())
  assert.deepEqual(calls, [initial])
  await input.fill('山谷')
  await press(next)
  const error = result('历史搜索分页未推进。')
  await error.waitFor()
  assert.ok(await result(first).isVisible())
  assert.equal(await result(stalled).count(), 0)
  assert.match(await status.innerText(), /已扫描 5 项，匹配 1 条/)
  assert.equal(await warning.count(), 0)
  assert.ok(await next.isEnabled())
  assert.deepEqual(calls, [initial, continued])
  await press(next)
  await warning.waitFor()
  assert.equal(await error.count(), 0)
  assert.equal(await result(stalled).count(), 0)
  assert.ok(await result(first).isVisible())
  assert.ok(await result(last).isVisible())
  assert.match(await status.innerText(), /已扫描 10 项，匹配 2 条/)
  assert.equal(await next.count(), 0)
  assert.deepEqual(calls, [initial, continued, continued])
  await input.fill('平原')
  await press(start)
  await result(fresh).waitFor()
  assert.match(await status.innerText(), /已扫描 1 项，匹配 1 条/)
  assert.equal(await result(first).count(), 0)
  assert.equal(await result(last).count(), 0)
  assert.equal(await warning.count(), 0)
  assert.equal(await next.count(), 0)
  assert.deepEqual(calls, [initial, continued, continued, ['POST', path, '平原', null, false, false]])
  assert.deepEqual([ctx.lifecycleWrites, ctx.commandWrites, ctx.interactionWrites], [[], [], []])
}

for (const touch of [false, true]) {
  test(
    'F16-032 a bounded history search retains matches and warns until a fresh query · ' +
      (touch ? 'touch' : 'desktop'),
    () =>
      withWorkspaceFixture((ctx) => checkLimit(ctx, touch), {
        hasTouch: touch,
        viewport: touch ? { width: 390, height: 844 } : { width: 1360, height: 840 },
      }),
  )
}
