// W09-102/239. Keep the old two-frame assertion in the historical suite.
// Exercise the account boundary and the two new catalog responses independently.
import assert from 'node:assert/strict'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const initial = ['项目 A', '项目 B', '辅助项目']
const targets = ['west', 'east']
const notice = 'west · 其他设备已更新偏好，已刷新，请重新应用本次修改。'
const labels = '.thread-list .thread-entry .session-title-text'
const endpoint = (target, name) => '/api/v2/targets/' + target + '/' + name
const active = (target) => endpoint(target, 'active-threads')
const history = (target) => endpoint(target, 'threads')
const preference = (target) => endpoint(target, 'preferences')
const order = '/api/v2/session-order'
const pathname = (req) => new URL(req.url()).pathname
const response = (page, path, method = 'GET') =>
  page.waitForResponse((r) => r.request().method() === method && pathname(r) === path, { timeout: 12000 })
const tick = (p) =>
  p.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )

// The initial event stream can schedule a second catalog refresh after login.
// Drain those requests before changing scope. All requests after this barrier count.
async function start(ctx) {
  const { page } = ctx
  const pending = new Set()
  let last = performance.now()
  function issued(request) {
    if (/\/targets\/(east|west)\/(active-threads|threads|preferences)$/.test(pathname(request)))
      pending.add(request)
  }
  function settled(request) {
    if (pending.delete(request)) last = performance.now()
  }
  page.on('request', issued).on('requestfinished', settled).on('requestfailed', settled)
  try {
    await Promise.all([...targets.map((t) => response(page, history(t))), loginWorkspace(ctx)])
    await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
    const signal = AbortSignal.timeout(12000)
    while (pending.size || performance.now() - last < 750) await delay(50, undefined, { signal })
  } finally {
    page.off('request', issued).off('requestfinished', settled).off('requestfailed', settled)
  }
}

async function checkpoint(page, expected) {
  await page.waitForFunction(
    ([selector, titles]) => {
      const now = Array.from(document.querySelectorAll(selector), (n) => n.textContent)
      return now.length === titles.length && now.every((s, i) => s === titles[i])
    },
    [labels, expected],
  )
  assert.deepEqual(await page.locator(labels).allTextContents(), expected)
}

// Observe the actual request before releasing a synthetic response.
function hold() {
  const gate = Promise.withResolvers()
  let waiting = false
  return {
    async block() {
      waiting = true
      await gate.promise
    },
    async entered() {
      const signal = AbortSignal.timeout(5000)
      while (!waiting) await delay(10, undefined, { signal })
    },
    release: gate.resolve,
  }
}

for (const account of targets) {
  test('W09-239: ' + account + ' account changed after a cross-target reorder conflict', () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, preferences, versions, sessionOrderWrites, preferenceWrites } = ctx
      ctx.updateAttention(false, undefined, false)
      ctx.b.lastInputAt = 20
      for (const t of targets) versions[t].preferencesRevision = 0
      page.setDefaultTimeout(5000)
      const sort = page.getByLabel('会话排序', { exact: true })
      const incoming = page.getByRole('status').filter({ hasText: '其他设备已更新偏好' })
      const resolved = account === 'west' ? [] : [notice]
      const switched = 'c'.repeat(64)
      const rows = account === 'west' ? [ctx.b] : [ctx.a, ctx.a2]
      const original = rows.map((r) => r.title)
      const held = initial.filter((name) => !original.includes(name))
      const fresh = initial.map((name) => (original.includes(name) ? '重新核验 ' + name : name))
      await start(ctx)
      await checkpoint(page, initial)
      assert.equal(await sort.inputValue(), 'recent')
      const old = targets.map((targetId, i) => ({
        targetId,
        scope: preferences[targetId].scope,
        connectionEpoch: versions[targetId].epoch,
        revision: 0,
        positions: i ? { [ctx.a.id]: 1, [ctx.a2.id]: 2 } : { [ctx.b.id]: 0 },
      }))
      const writes = () => [preferenceWrites.length, sessionOrderWrites.length]
      assert.deepEqual(writes(), [0, 0])
      const paths = []
      const blocks = new Map(
        [order, ...targets.map(preference), active(account), history(account)].map((path) => [path, hold()]),
      )
      await page.route(
        /\/api\/v2\/(session-order|targets\/(east|west)\/(active-threads|threads|preferences))(?:\?|$)/,
        async (route) => {
          const path = pathname(route.request())
          paths.push(path)
          await blocks.get(path)?.block()
          await route.fallback()
        },
      )
      function release(path, method) {
        const pending = response(page, path, method)
        blocks.get(path).release()
        return pending
      }
      async function confirmed() {
        assert.equal(await sort.inputValue(), 'recent')
        assert.deepEqual(await incoming.allTextContents(), resolved)
        assert.deepEqual(writes(), [0, 1])
      }
      try {
        preferences[account].scope = switched
        await ctx.sessionRow(initial[0]).locator('.thread-row').press('ArrowDown')
        await blocks.get(order).entered()
        await checkpoint(page, [initial[1], initial[0], initial[2]])
        assert.equal(await sort.inputValue(), 'manual')
        const conflict = await release(order, 'PATCH')
        assert.equal(conflict.status(), 409)
        assert.deepEqual(sessionOrderWrites, [{ pinned: false, targets: old }])
        // Neither back-read may depend on the other. Resolve east before west even
        // though west heads the write. The error must stay with the original first target.
        await Promise.all(targets.map((t) => blocks.get(preference(t)).entered()))
        const east = await release(preference('east'))
        assert.equal(await east.finished(), null)
        await tick(page)
        assert.deepEqual(await incoming.allTextContents(), [])
        const reads = [await release(preference('west')), east]
        for (const [i, r] of reads.entries()) {
          assert.equal(r.status(), 200)
          const body = await r.json()
          assert.equal(body.targetId, targets[i])
          assert.equal(body.scope, targets[i] === account ? switched : old[i].scope)
        }
        await page.waitForFunction(() => document.querySelector('[aria-label="会话排序"]').value === 'recent')
        await tick(page)
        await confirmed()
        // The same raw thread ID remains on the other account. No stale row may be visible or actionable.
        assert.deepEqual(await page.locator(labels).allTextContents(), held)
        await blocks.get(active(account)).entered()
        assert.deepEqual(await page.locator(labels).allTextContents(), held)
        for (const name of original) assert.equal(await ctx.sessionRow(name).count(), 0)
        assert.equal(paths.includes(history(account)), false)
        assert.deepEqual(paths.slice(0, 3), [order, preference('west'), preference('east')])
        // Distinct titles make a passing H052 projection insufficient to satisfy the H080 result.
        rows.forEach((r, i) => (r.title = '重新核验 ' + original[i]))
        const current = await release(active(account))
        assert.equal(current.status(), 200)
        assert.deepEqual(
          (await current.json()).threads.map((t) => t.title),
          rows.map((t) => t.title),
        )
        await blocks.get(history(account)).entered()
        await checkpoint(page, fresh)
        await confirmed()
        rows.forEach((r, i) => (r.title = original[i]))
        const complete = await release(history(account))
        assert.equal(complete.status(), 200)
        const body = await complete.json()
        assert.equal(body.targetId, account)
        assert.equal(body.epoch, versions[account].epoch)
        assert.deepEqual(
          body.threads.map((t) => [t.id, t.title, t.lastInputAt]),
          rows.map((t) => [t.id, t.title, t.lastInputAt]),
        )
        await checkpoint(page, initial)
        await tick(page)
        await confirmed()
        assert.deepEqual(await page.locator(labels).allTextContents(), initial)
        for (const path of [order, ...targets.map(preference), active(account), history(account)])
          assert.equal(paths.filter((x) => x === path).length, 1, path)
      } finally {
        for (const gate of blocks.values()) gate.release()
      }
    }),
  )
}
