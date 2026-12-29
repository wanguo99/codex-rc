// Manual run after npm run build: PLAYWRIGHT_BROWSER=webkit node --test tests/reading-history-webkit.mjs
// Use WebKit's actual History limit in a disposable account and a fresh browser.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

async function scroll(page, top) {
  const actual = await page.locator('.transcript').evaluate((el, y) => {
    el.dispatchEvent(new WheelEvent('wheel', { deltaY: -100 }))
    el.scrollTop = y
    el.dispatchEvent(new Event('scroll'))
    return el.scrollTop
  }, top)
  assert.ok(Math.abs(actual - top) <= 1)
}

test('W08-035 W12-228 WebKit native History throttling during revocation', async (t) => {
  assert.equal(engine, 'webkit', 'Use PLAYWRIGHT_BROWSER=webkit for this manual check')
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, versions } = ctx
      const writes = []
      ctx.updateAttention(false, undefined, false)
      await page.route('**/targets/east/threads/shared/transcript?*', (route) =>
        route.fulfill({
          json: {
            targetId: 'east',
            epoch: versions.east.epoch,
            threadId: 'shared',
            nextCursor: null,
            turns: [
              {
                id: 'long',
                status: 'completed',
                items: [{ type: 'agentMessage', id: 'reply', text: '读到这里。\n\n'.repeat(60) }],
              },
            ],
          },
        }),
      )
      const path = '**/targets/east/threads/shared/reading?*'
      await page.route(path, (route) => {
        const request = route.request()
        if (request.method() === 'GET') return route.fulfill({ json: { revision: 3, mark: null } })
        assert.equal(request.method(), 'PATCH')
        const body = request.postDataJSON()
        writes.push(body)
        return route.fulfill({ json: { revision: 4, mark: body.mark } })
      })
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
      await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
      await page.evaluate(() => {
        const replace = history.replaceState
        const probe = (window.historyProbe = {
          attempts: 0,
          rejected: 0,
          restore() {
            history.replaceState = replace
          },
        })
        history.replaceState = function (state, ...args) {
          const previous = history.state?.codexRcReadingPositions?.[0]
          const next = state?.codexRcReadingPositions?.[0]
          if (!previous?.pending || previous.change !== next?.change || next.pending)
            return replace.call(this, state, ...args)
          try {
            // Fill the native quota exactly at the dispatch boundary. No synthetic errors.
            if (++probe.attempts === 1) for (let i = 0; i < 600; i++) replace.call(this, history.state, '')
            return replace.call(this, state, ...args)
          } catch (error) {
            if (error.name === 'SecurityError') probe.rejected++
            throw error
          }
        }
      })
      await scroll(page, 420)
      await page.waitForFunction(() => window.historyProbe.attempts > 0)
      assert.ok(
        await page.evaluate(() => window.historyProbe.rejected > 0),
        'WebKit did not enforce its native History quota',
      )
      const oldMark = await page.evaluate(() => history.state.codexRcReadingPositions[0].mark)
      const endpoint = '**/targets/east/pending*'
      await page.route(endpoint, (route) => route.fulfill({ status: 403, json: { detail: 'denied' } }))
      const denied = page.waitForResponse(endpoint)
      versions.east.revision++
      ctx.publish()
      assert.equal((await denied).status(), 403)
      await sessionRow('项目 A').waitFor({ state: 'detached' })
      await page.waitForFunction(() => window.historyProbe.rejected >= 2)
      const rejections = await page.evaluate(() => {
        window.historyProbe.restore()
        return window.historyProbe.rejected
      })
      const started = Date.now()
      await page.waitForFunction(
        () => {
          try {
            history.replaceState(history.state, '')
            return true
          } catch (error) {
            if (error.name !== 'SecurityError') throw error
            return false
          }
        },
        undefined,
        { polling: 1000, timeout: 60000 },
      )
      t.diagnostic(
        JSON.stringify({
          webkit: page.context().browser().version(),
          rejections,
          waitMs: Date.now() - started,
        }),
      )
      assert.deepEqual(writes, [])
      await page.unroute(endpoint)
      const repaired = await page.evaluate(() => {
        window.dispatchEvent(new Event('online'))
        return history.state.codexRcReadingPositions[0]
      })
      const opened = page.waitForResponse(
        (r) => r.request().method() === 'GET' && r.url().includes('/threads/shared/reading?'),
      )
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await sessionRow('项目 A').locator('.thread-row').click()
      await (await opened).finished()
      await page.waitForFunction(() => {
        const entry = history.state?.codexRcReadingPositions?.[0]
        return entry?.pending === false && Number.isInteger(entry.version)
      })
      assert.deepEqual(writes, [])
      assert.equal(repaired.pending, false)
      assert.equal(repaired.version, null)
      assert.deepEqual(repaired.mark, oldMark)
      const sent = page.waitForResponse(
        (r) => r.request().method() === 'PATCH' && r.url().includes('/threads/shared/reading?'),
      )
      await scroll(page, 230)
      assert.equal((await sent).status(), 200)
      assert.equal(writes.length, 1)
      assert.equal(writes[0].revision, 3)
      assert.notDeepEqual(writes[0].mark, oldMark)
    },
    { personal: { revision: 1, settings: { syncReading: true } } },
  )
})
