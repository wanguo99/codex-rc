import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { swipe, touchDrag } from './touch.mjs'

const frames = (page) =>
  page.evaluate(
    () =>
      new Promise((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(done))),
      ),
  )

for (const mobile of [false, true]) {
  test('INT-081: withdraw denied chat before catalog refresh · ' + (mobile ? 'touch' : 'desktop'), () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, controls } = ctx
        page.setDefaultTimeout(7500)
        await loginWorkspace(ctx)
        const row = sessionRow('项目 B')
        await row.locator('.thread-row').click()
        const body = page.locator('.chat').getByText('项目 B 最近消息', { exact: true })
        await body.waitFor()
        await controls.waitForLiveSelection('west', 'shared')
        const input = page.getByLabel('会话消息输入', { exact: true })
        await input.fill('未提交')
        const gate = Promise.withResolvers()
        let denied = false
        await page.route(
          /\/targets(?:\/west\/(?:active-threads|threads|pending))?(\?.*)?$/,
          async (route) => {
            if (denied) await gate.promise
            await route.fallback()
          },
        )
        await page.route('**/targets/west/threads/shared/interactions', (route) => {
          denied = true
          return route.fulfill({ status: 404, json: { detail: '会话不存在' } })
        })
        try {
          ctx.versions.west.revision++
          ctx.publish()
          const alert = page.getByText('会话授权已变化，正在重新核对目录。', { exact: true })
          await alert.waitFor({ state: 'attached' })
          await frames(page)
          assert.equal(await body.count(), 0)
          assert.equal(await input.count(), 0)
          assert.equal(await row.count(), 0)
          assert.equal(await alert.isVisible(), true)
          assert.equal(await alert.evaluate((el) => !!el.closest('[inert]')), false)
          assert.equal(await page.evaluate(() => !!history.state?.codexRcOpenSession), false)
          assert.equal(controls.liveSelection?.scope ?? null, null)
          assert.equal(ctx.commandWrites.length, 0)
        } finally {
          gate.resolve()
        }
      },
      mobile ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {},
    ),
  )
}

for (const first of ['history', 'control']) {
  test('INT-049: warm chat reports the visible reply when ' + first + ' arrives first', () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, a, versions, preferences } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const open = async (title) => {
        await sessionRow(title).locator('.thread-row').click()
        await page.getByText(title + ' 最近消息', { exact: true }).waitFor()
      }
      await open('项目 A')
      await page.locator('.attach-button:enabled').waitFor()
      await page.waitForFunction(() => !!history.state?.codexRcOpenSession?.account)
      await open('项目 B')
      a.lastAgentVersion = 'd'.repeat(24)
      versions.east.revision++
      // The catalog follows the pending index on a separate six-second schedule.
      const updated = page.waitForResponse(
        async (r) =>
          r.url().includes('/targets/east/threads?') &&
          r.ok() &&
          (await r.json()).threads.some((t) => t.lastAgentVersion === a.lastAgentVersion),
        { timeout: 12000 },
      )
      ctx.publish()
      await updated
      const east = sessionRow('项目 A')
      await east.getByLabel('未读消息').waitFor()
      const base = '**/targets/east/threads/shared/'
      const release = Promise.withResolvers()
      const finish = Promise.withResolvers()
      let historyRead = false
      await page.route(base + 'transcript?*', async (route) => {
        if (historyRead) await finish.promise
        historyRead = true
        await route.fallback()
      })
      const path = first === 'history' ? 'control' : 'transcript?*'
      await page.route(base + path, async (route) => {
        await release.promise
        await route.fallback()
      })
      const done = Promise.withResolvers()
      await page.route(base + 'reading*', async (route) => {
        if (route.request().method() === 'GET') {
          await done.promise
        }
        await route.fallback()
      })
      try {
        const reading = first === 'history' ? page.waitForRequest(base + 'reading*') : null
        const head = page.waitForResponse(base + (first === 'history' ? 'transcript?*' : 'control'))
        await east.locator('.thread-row').click()
        assert.equal((await head).status(), 200)
        if (reading) await reading
        await frames(page)
        const control = reading ? page.waitForResponse(base + 'control') : null
        release.resolve()
        if (control) {
          await control
          await frames(page)
        }
        done.resolve()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await east.getByLabel('未读消息').waitFor({ state: 'detached' })
        assert.equal(preferences.east.data.seen[a.id], a.lastAgentVersion)
        assert.equal(ctx.preferenceWrites.length, 1)
      } finally {
        release.resolve()
        done.resolve()
        finish.resolve()
      }
    }),
  )
}

for (const mobile of [false, true])
  test(
    'INT-077: scrolling caused by a retry does not consume another cursor without input · ' +
      (mobile ? 'touch' : 'desktop'),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, created, row, versions } = ctx
          ctx.updateAttention(false, undefined, false)
          for (let i = 0; i < 16; i++)
            created.push({ target: 'west', thread: row('extra-' + i, '补充会话 ' + i) })
          await loginWorkspace(ctx, { expectedRows: 19 })
          // Let the initial subscription reconcile before counting explicit continuations.
          await page.waitForLoadState('networkidle', { timeout: 5000 })
          const cursors = []
          await page.route('**/west/threads?*', (route) => {
            const cursor = new URL(route.request().url()).searchParams.get('cursor')
            if (!cursor) return route.fallback()
            cursors.push(cursor)
            if (cursors.length === 1)
              return route.fulfill({
                status: 503,
                json: { code: 'TARGET_READ_UNAVAILABLE', detail: '暂时不可用' },
              })
            return route.fulfill({
              json: {
                targetId: 'west',
                epoch: versions.west.epoch,
                loadedIds: [],
                loadedComplete: true,
                threads: [
                  { ...row('page-' + cursor, '续页 ' + cursor), attached: false, status: 'notLoaded' },
                ],
                nextCursor: cursor === 'older' ? 'last' : null,
              },
            })
          })
          const list = page.locator('.thread-list')
          const press = (locator) => (mobile ? locator.tap() : locator.evaluate((button) => button.click()))
          await press(page.getByRole('button', { name: /加载更多会话/ }))
          await press(page.getByRole('button', { name: /重试加载更多会话/ }))
          await ctx.sessionRow('续页 older').waitFor()
          const scroll = async (bottom) => {
            await list.evaluate((el, end) => {
              el.scrollTop = end ? el.scrollHeight : 0
            }, bottom)
            await frames(page)
          }
          await scroll(true)
          assert.deepEqual(cursors, ['older', 'older'])
          await scroll(false)
          if (mobile) {
            const drag = await touchDrag(page)
            await drag(list, 215, -44)
            assert.equal(await list.evaluate((el) => el.scrollTop), 0)
            await scroll(true)
            assert.deepEqual(cursors, ['older', 'older'])
            await scroll(false)
            await swipe(list, 215, 0, -80, 'touchcancel')
            await scroll(true)
            assert.deepEqual(cursors, ['older', 'older'])
            await scroll(false)
            // A vertical swipe can reach the bottom after the finger has lifted.
            await swipe(list, 215, 0, -80)
            await scroll(true)
          } else {
            await list.hover()
            await page.mouse.wheel(0, 4000)
          }
          await ctx.sessionRow('续页 last').waitFor({ timeout: 5000 })
          assert.deepEqual(cursors, ['older', 'older', 'last'])
          assert.equal(ctx.commandWrites.length, 0)
        },
        mobile ? { hasTouch: true, viewport: { width: 390, height: 844 } } : {},
      ),
  )
