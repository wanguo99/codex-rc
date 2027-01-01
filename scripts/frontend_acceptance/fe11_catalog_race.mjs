// Synthetic fixture, production assets, no calls to any running RC instance.
import assert from 'node:assert/strict'
import test from 'node:test'
import { openDeleteConfirmation } from '../../frontend/tests/session-inspection.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

// Let the fixture serialize a real response, then delay only its delivery.
// The app's own signal, parser, account checks and Vue rendering remain in use.
function observe() {
  const Socket = window.WebSocket
  window.changes = 0
  window.WebSocket = class extends Socket {
    constructor(...args) {
      super(...args)
      if (this.url.endsWith('/api/v2/events'))
        this.addEventListener('message', (e) => {
          if (JSON.parse(e.data).type === 'targets.changed') window.changes++
        })
    }
  }
  const send = window.fetch.bind(window)
  window.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : input, location.href)
    const gate = window.gate
    const method = init?.method ?? (input instanceof Request ? input.method : 'GET')
    if (!gate || !url.pathname.endsWith(gate.path) || gate.once || method !== 'GET') return send(input, init)
    if (gate.continuation && !url.searchParams.has('cursor')) return send(input, init)
    gate.once = true
    const response = await send(input, init)
    const body = await response.clone().json()
    gate.rows = body.threads?.map((t) => [t.id, t.lastInputAt])
    gate.cursor = url.searchParams.get('cursor')
    gate.scope = body.scope
    await new Promise((release) => (gate.release = release))
    return response
  }
}

async function setup(ctx, count = 3) {
  ctx.updateAttention(false, undefined, false)
  const { page } = ctx
  page.setDefaultTimeout(5000)
  await page.addInitScript(observe)
  await page.clock.install()
  await loginWorkspace(ctx, { expectedRows: count })
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
}
const pause = (page, path, continuation = false) =>
  page.evaluate(
    (gate) => {
      window.gate = gate
    },
    { path: '/targets/' + path, continuation },
  )
async function held(page) {
  await page.waitForFunction(() => !!window.gate.release)
  return page.evaluate(() => {
    const { rows, cursor, scope } = window.gate
    return { rows, cursor, scope }
  })
}
async function release(page) {
  await page.evaluate(() => window.gate.release())
  await page.clock.runFor(60)
}
async function watchList(page, forbidden, first) {
  await page.evaluate(
    ({ forbidden, first }) => {
      window.stale = false
      const inspect = () => {
        const names = [...document.querySelectorAll('.thread-row .session-title-text')].map((n) =>
          n.textContent.trim(),
        )
        if (first ? names[0] === forbidden : names.includes(forbidden)) window.stale = true
      }
      new MutationObserver(inspect).observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true,
      })
      inspect()
    },
    { forbidden, first },
  )
}

for (const route of ['refresh', 'continuation']) {
  test('W10-073/088 confirmed deletion survives a late ' + route, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, row, created, menu, managementRow, lifecycleWrites } = ctx
      const title = '确认删除的合成会话'
      const id = 'created-99'
      const thread = row(id, title)
      created.push({ target: 'west', thread })
      await setup(ctx, 4)
      const paging = route === 'continuation'
      if (paging) {
        // A loaded row can recur on the native history page. It was present
        // when the cursor was consumed, before the user removed it.
        await page.route(
          '**/targets/west/threads?*cursor=older',
          (r) =>
            r.fulfill({
              json: {
                targetId: 'west',
                epoch: ctx.versions.west.epoch,
                loadedIds: [id],
                loadedComplete: true,
                nextCursor: null,
                threads: [thread],
              },
            }),
          { times: 1 },
        )
        await pause(page, 'west/threads', true)
        await page.getByRole('button', { name: '加载更多会话 · west', exact: true }).click()
        await held(page)
      }
      await ctx.openFullManagement(title)
      await openDeleteConfirmation(menu)
      const dialog = page.getByRole('dialog', { name: '永久删除会话', exact: true })
      await dialog.waitFor()
      if (!paging) {
        await pause(page, 'west/threads')
        // The ten-second poll schedules a 250 ms directory read.
        await page.clock.runFor(10250)
      }
      const { rows, cursor } = await held(page)
      assert.ok(rows.some(([key]) => key === id))
      assert.equal(cursor, paging ? 'older' : null)
      const entry = managementRow(title)
      assert.equal(await entry.count(), 1)
      const response = page.waitForResponse(
        (r) => r.request().method() === 'DELETE' && r.url().endsWith('/threads/' + id),
      )
      await dialog.getByRole('button', { name: '确认删除', exact: true }).click()
      assert.equal((await (await response).json()).state, 'confirmed')
      await dialog.waitFor({ state: 'detached' })
      await entry.waitFor({ state: 'detached' })
      assert.equal(created.length, 0)
      await watchList(page, title, false)
      const fresh = page.waitForResponse((r) => {
        const url = new URL(r.url())
        return url.pathname.endsWith('/targets/west/threads') && !url.searchParams.has('cursor')
      })
      await release(page)
      await page.clock.runFor(750)
      assert.equal(
        (await (await fresh).json()).threads.some((t) => t.id === id),
        false,
      )
      assert.equal(await entry.count(), 0)
      assert.deepEqual(
        lifecycleWrites.map((r) => [r.target, r.action, r.body.confirmId]),
        [['west', 'delete', id]],
      )
      assert.equal(
        await page.evaluate(() => window.stale),
        false,
        'deleted row reappeared before the new read',
      )
      assert.equal(await ctx.sessionRow(ctx.a.title).count(), 1)
    }),
  )
}

const top = (page) => page.locator('.thread-row .session-title-text').first().innerText()
const bound = (ctx) =>
  ctx.page.waitForFunction(
    (scope) => history.state?.codexRcOpenSession?.account === scope,
    ctx.preferences.east.scope,
  )
async function open(ctx) {
  await setup(ctx)
  await ctx.sessionRow(ctx.a.title).locator('.thread-row').click()
  await bound(ctx)
}

test('W09-060 a delayed directory cannot restore another account’s input time', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a, b, preferences, sessionRow } = ctx
    b.lastInputAt = 20
    await open(ctx)
    assert.equal(await top(page), a.title)
    await pause(page, 'east/threads')
    await page.clock.runFor(10250)
    const { rows, cursor } = await held(page)
    assert.equal(cursor, null)
    assert.ok(rows.some(([key, at]) => key === a.id && at === 30))
    // The independent poll can receive new preferences during the preceding
    // directory read. No new epoch or thread ID distinguishes these accounts.
    const pref = page.waitForResponse('**/targets/east/preferences')
    preferences.east.scope = 'c'.repeat(64)
    const prior = a.title
    a.title = '重新授权的会话'
    a.lastInputAt = null
    const [r] = await Promise.all([pref, page.clock.runFor(10000)])
    assert.equal((await r.json()).scope, preferences.east.scope)
    await bound(ctx)
    assert.equal(await top(page), b.title)
    await watchList(page, prior, true)
    await release(page)
    await page.clock.runFor(750)
    await sessionRow(a.title).waitFor()
    assert.equal(
      await page.evaluate(() => window.stale),
      false,
      'obsolete active input time affected row order',
    )
    assert.equal(await top(page), b.title)
    assert.equal(await ctx.managementRow(b.title, 'west').count(), 1)
    assert.deepEqual(ctx.lifecycleWrites, [])
  }))

for (const change of ['configuration', 'preferences first', 'directory first'])
  test('W09-060 same refresh publishes the new authorized order · ' + change, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, a, b, preferences, sessionRow, versions, targets } = ctx
      b.lastInputAt = 40
      versions.east.preferencesRevision = 1
      await open(ctx)
      assert.equal(await top(page), b.title)
      const before = await page.evaluate(() => window.changes)
      const account = change !== 'configuration'
      const directoryFirst = change === 'directory first'
      // Let the H080 payload enter the page before changing the account.
      // Otherwise the application can cancel the transport before the
      // browser has received a body, leaving nothing to release or test.
      const pending = Promise.withResolvers()
      if (change === 'preferences first')
        await page.route(
          '**/targets/east/preferences',
          async (r) => {
            await pending.promise
            await r.fallback()
          },
          { times: 1 },
        )
      if (directoryFirst) {
        // Distinguish the active projection from the completed H080 page so
        // the latter must render before we release its preferences.
        await page.route(
          '**/targets/east/active-threads',
          (r) =>
            r.fulfill({
              json: {
                targetId: 'east',
                epoch: versions.east.epoch,
                loadedIds: [a.id, ctx.a2.id],
                loadedComplete: true,
                nextCursor: null,
                threads: [{ ...a, title: '活跃预览' }, ctx.a2],
              },
            }),
          { times: 1 },
        )
      }
      await pause(page, directoryFirst ? 'east/preferences' : 'east/threads')
      a.title = '已核验新目录'
      a.lastInputAt = 55
      if (account) {
        preferences.east.scope = 'd'.repeat(64)
        versions.east.preferencesRevision++
      } else targets.find((t) => t.id === 'east').configRevision++
      versions.east.revision++
      ctx.publish()
      await page.waitForFunction((n) => window.changes > n, before)
      await page.clock.runFor(6100)
      const gate = await held(page)
      pending.resolve()
      if (directoryFirst) {
        assert.equal(gate.scope, preferences.east.scope)
        await sessionRow(a.title).waitFor()
      } else {
        assert.ok(gate.rows.some(([key, at]) => key === a.id && at === 55))
        if (account) await bound(ctx)
        else await page.waitForFunction(() => history.state?.codexRcOpenSession?.revision === 2)
      }
      await release(page)
      if (account) await bound(ctx)
      // The same cycle can discover the binding after the new directory arrived.
      // A targeted fresh read is allowed to reestablish the native time.
      await page.clock.runFor(750)
      await sessionRow(a.title).waitFor()
      await page.waitForFunction(
        (title) => document.querySelector('.thread-row .session-title-text')?.textContent.trim() === title,
        a.title,
      )
      assert.equal(await top(page), a.title)
      assert.equal(await ctx.managementRow(b.title, 'west').count(), 1)
      assert.deepEqual(ctx.lifecycleWrites, [])
    }),
  )
