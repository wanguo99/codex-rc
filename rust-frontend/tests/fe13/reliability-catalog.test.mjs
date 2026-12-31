import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

test('W08-058/120/121 FE12 R52 keeps the page on timeout, reports it and clears it on explicit retry', (t) =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, commandWrites, lifecycleWrites } = ctx
      await loginWorkspace(ctx)
      const more = page.getByRole('button', { name: /加载更多会话/ })
      const alert = page.locator('.thread-list [role=alert]')
      const history = sessionRow('历史项目')
      await more.waitFor()
      await page.evaluate(() => {
        // Isolate the real 12 s continuation timer from the foreground workspace refresh.
        Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
        const send = window.fetch.bind(window)
        const reads = (window.pageReads = [])
        window.fetch = async (url, init) => {
          const target = new URL(url, location.href)
          if (!target.pathname.endsWith('/west/threads') || !target.searchParams.has('cursor')) {
            return send(url, init)
          }
          reads.push([init.method, target.searchParams.get('cursor')])
          if (reads.length > 1) return send(url, init)
          const start = performance.now()
          const deadline = new Promise((resolve) => {
            init.signal.addEventListener('abort', () => resolve(performance.now() - start), { once: true })
          })
          // The page has arrived successfully. Hand the body to the client *after* cancellation.
          const response = await send(url, init)
          const data = await response.json()
          window.delayedPage = [response.status, data.threads.length, await deadline]
          return Response.json(data, { status: response.status })
        }
      })
      const top = await page.locator('.thread-list').evaluate((el) => el.scrollTop)
      await more.click()
      await page.locator('.thread-list [aria-busy=true]').waitFor()
      assert.ok(await more.isDisabled())
      assert.equal(await history.count(), 0)
      await alert.filter({ hasText: '会话加载超时，请重试' }).waitFor({ timeout: 16800 })
      const [status, rows, elapsed] = await page.evaluate(() => window.delayedPage)
      t.diagnostic('received response withheld for a ' + Math.round(elapsed) + ' ms deadline')
      assert.deepEqual([status, rows], [200, 1])
      assert.ok(elapsed >= 11600 && elapsed < 16500)
      assert.equal(await more.getAttribute('aria-busy'), 'false')
      assert.match(await more.innerText(), /重试/)
      assert.equal(await page.locator('.thread-list').evaluate((el) => el.scrollTop), top)
      assert.ok((await more.isEnabled()) && (await sessionRow('项目 B').isVisible()))
      assert.equal(await history.count(), 0)
      assert.deepEqual(await page.evaluate(() => window.pageReads), [['GET', 'older']])
      await more.click()
      await history.waitFor()
      assert.equal(await alert.count(), 0)
      assert.equal(await more.count(), 0)
      assert.equal(await history.count(), 1)
      assert.deepEqual(await page.evaluate(() => window.pageReads), [
        ['GET', 'older'],
        ['GET', 'older'],
      ])
      assert.deepEqual([commandWrites, lifecycleWrites], [[], []])
    },
    { holdVersions: () => true },
  ))

test('W08-121: a slow first page cannot hide an interrupted user continuation deadline', (t) =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, commandWrites, lifecycleWrites } = ctx
    await loginWorkspace(ctx)
    const more = page.getByRole('button', { name: /加载更多会话/ })
    const alert = page.locator('.thread-list [role=alert]')
    await more.waitFor()
    await page.getByText('实时', { exact: true }).first().waitFor()
    await page.evaluate(() => {
      // Trigger one refresh explicitly. Keep unrelated polling out of the timing window.
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
      const send = window.fetch.bind(window)
      const trace = (window.pageTrace = { cursors: [] })
      window.fetch = async (url, init) => {
        const target = new URL(url, location.href)
        if (!target.pathname.endsWith('/west/threads')) return send(url, init)
        const cursor = target.searchParams.get('cursor')
        if (cursor) trace.cursors.push(cursor)
        if (cursor && !trace.started) trace.started = performance.now()
        const response = await send(url, init)
        if (!cursor && trace.started && !trace.release) {
          await new Promise((resolve) => {
            trace.release = resolve
          })
        } else if (cursor && trace.cursors.length === 1) {
          await new Promise((resolve) =>
            init.signal.addEventListener(
              'abort',
              () => {
                trace.interrupted = performance.now()
                resolve()
              },
              { once: true },
            ),
          )
        }
        return response
      }
    })
    await more.click()
    // Start the refresh well inside the user's real 12 s deadline.
    await page.waitForFunction(() => performance.now() - pageTrace.started >= 3000)
    await page.getByRole('button', { name: '扫描会话', exact: true }).first().click()
    await page.waitForFunction(() => !!pageTrace.release)
    assert.ok(await page.evaluate(() => pageTrace.interrupted - pageTrace.started >= 3000))
    assert.ok(await more.isDisabled())
    try {
      await alert.filter({ hasText: '会话加载超时，请重试' }).waitFor({ timeout: 12000 })
      const elapsed = await page.evaluate(() => performance.now() - pageTrace.started)
      t.diagnostic('continuation expired during refresh at ' + Math.round(elapsed) + ' ms')
      assert.ok(elapsed >= 11600 && elapsed < 14500)
      assert.ok(await more.isEnabled())
      assert.equal(await sessionRow('历史项目').count(), 0)
      await more.click()
      assert.ok(await more.isDisabled())
      assert.deepEqual(await page.evaluate(() => pageTrace.cursors), ['older'])
    } finally {
      await page.evaluate(() => pageTrace.release())
    }
    await sessionRow('历史项目').waitFor()
    assert.equal(await alert.count(), 0)
    assert.deepEqual(await page.evaluate(() => pageTrace.cursors), ['older', 'older'])
    assert.deepEqual([commandWrites, lifecycleWrites], [[], []])
  }))
