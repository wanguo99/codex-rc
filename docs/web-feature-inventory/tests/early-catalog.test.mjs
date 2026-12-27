import { test, assert, button } from './harness.mjs'
import { workbench, phone, swipe, tick } from './workbench.mjs'

const desktop = { holdVersions: () => true }
const next = (p) => button(p, /加载更多会话/)
const continuation = '**/targets/west/threads?*cursor=*'

test('page rejection keeps the cursor for a manual retry', () =>
  workbench(async ({ page: p, sessionRow }) => {
    const cursors = []
    await p.route(continuation, (r) => {
      cursors.push(new URL(r.request().url()).searchParams.get('cursor'))
      if (cursors.length === 1) return r.fulfill({ status: 400, json: { detail: 'fixture page rejected' } })
      return r.fallback()
    })
    await next(p).click()
    await p.getByRole('alert').filter({ hasText: 'fixture page rejected' }).waitFor()
    // CHECK early-next-rejected
    assert.ok(await next(p).isEnabled())
    assert.ok(await sessionRow('项目 B').isVisible())
    await next(p).click()
    await sessionRow('历史项目').waitFor()
    // CHECK early-next-retry
    assert.deepEqual(cursors, ['older', 'older'])
  }, desktop))

test('abort the separate 12 second continuation signal, wait for unlock and request the same page', () =>
  workbench(async ({ page: p, sessionRow }) => {
    await next(p).waitFor()
    const seen = Promise.withResolvers(),
      release = Promise.withResolvers()
    await p.route(
      continuation,
      async (r) => {
        seen.resolve()
        await release.promise
        await r.abort()
      },
      { times: 1 },
    )
    await p.evaluate(() => {
      const original = AbortSignal.timeout
      AbortSignal.timeout = (ms) => {
        if (ms !== 12000) return original.call(AbortSignal, ms)
        AbortSignal.timeout = original
        window.pageTimeout = new AbortController()
        return window.pageTimeout.signal
      }
    })
    await next(p).click()
    await seen.promise
    try {
      assert.equal(await next(p).getAttribute('aria-busy'), 'true')
      await p.evaluate(() => window.pageTimeout.abort(new DOMException('fixture', 'TimeoutError')))
      await p.locator('.thread-list .reader-row:enabled').waitFor()
      // CHECK early-next-timeout
      assert.equal(await next(p).getAttribute('aria-busy'), 'false')
      assert.equal(await sessionRow('历史项目').count(), 0)
      assert.equal(await p.locator('.thread-list [role=alert]').count(), 0)
    } finally {
      release.resolve()
    }
    await next(p).click()
    await sessionRow('历史项目').waitFor()
  }, desktop))

test('row-based pull refresh rejects action controls, multiple touches and stale device scopes', () =>
  workbench(
    async ({ page: p, deviceFilter, sessionRow, scanWrites, api }) => {
      const entry = sessionRow('项目 A')
      const row = entry.locator('.thread-row')
      const pull = p.locator('.pull-refresh')
      const list = p.locator('.thread-list')
      const hold = () => swipe(row, 110, 0, 180, 'hold')
      const finish = () =>
        list.evaluate((el) => {
          const event = new Event('touchend', { bubbles: true, cancelable: true })
          Object.defineProperties(event, {
            touches: { value: [] },
            changedTouches: { value: [{ identifier: 8, clientX: 110, clientY: 360 }] },
          })
          el.dispatchEvent(event)
        })
      await swipe(entry.locator('.row-more'), 110, 0, 180)
      // CHECK early-pull-control
      assert.equal(await pull.count(), 0)
      assert.equal(scanWrites.length, 0)
      await hold()
      await pull.filter({ hasText: '松开刷新' }).waitFor()
      await list.evaluate((el) => {
        const event = new Event('touchmove', { bubbles: true, cancelable: true })
        Object.defineProperty(event, 'touches', { value: [{ identifier: 8 }, { identifier: 9 }] })
        el.dispatchEvent(event)
      })
      await finish()
      // CHECK early-pull-multi
      assert.equal(await pull.count(), 0)
      assert.equal(scanWrites.length, 0)
      await hold()
      await pull.waitFor()
      await deviceFilter.selectOption('east')
      await finish()
      await tick(p)
      // CHECK early-pull-stale
      assert.equal(scanWrites.length, 0)
      await Promise.all([p.waitForResponse('**/targets/east/scan'), swipe(row, 110, 0, 148)])
      await pull.waitFor({ state: 'hidden' })
      // CHECK early-pull-row
      assert.deepEqual(scanWrites, [api + '/targets/east/scan'])
      assert.equal(await p.locator('.workspace.mobile-chat').count(), 0)
    },
    { ...desktop, ...phone },
  ))

test('archived rows use a read-only pull, independent of the normal scan control', () =>
  workbench(
    async ({ page: p, statusFilter, sessionRow, scanWrites }) => {
      await statusFilter.selectOption('archived')
      const row = sessionRow('归档样例').locator('.thread-row')
      await row.waitFor()
      const refreshed = p.waitForRequest((r) => new URL(r.url()).searchParams.get('archived') === 'true')
      await swipe(row, 120, 0, 184)
      await refreshed
      await p.locator('.pull-refresh').waitFor({ state: 'hidden' })
      // CHECK early-pull-archive-row
      assert.equal(scanWrites.length, 0)
      assert.ok(await row.isVisible())
    },
    { ...desktop, ...phone },
    (ctx) => {
      ctx.created.push({ target: 'west', thread: ctx.row('created-1', '归档样例'), archived: true })
    },
  ))
