// P2-07 F16-054. Real stock workbench geometry over an opaque H108 continuation.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../frontend/tests/workspace/login.mjs'

test('upward crossing below 40 px loads exactly once and preserves the visible message', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    page.setDefaultTimeout(7000)
    ctx.updateAttention(false, undefined, false)
    const reads = []
    const held = Promise.withResolvers()
    const endpoint = '**/targets/east/threads/shared/transcript?*'
    await page.route(endpoint, async (route) => {
      const cursor = new URL(route.request().url()).searchParams.get('cursor')
      reads.push(cursor)
      if (cursor === 'older') await held.promise
      const id = cursor ?? 'opening'
      await route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: ctx.versions.east.epoch,
          turns: [
            {
              id,
              status: 'completed',
              items: Array.from({ length: 21 }, (_, n) => ({
                id: 'a' + n,
                type: 'userMessage',
                text: id + ' row ' + n,
              })),
            },
          ],
          nextCursor: cursor === 'manual' ? null : cursor ? 'manual' : 'older',
          prefetchOlder: false,
        },
      })
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const pane = page.locator('.transcript')
    const paint = () =>
      page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      )
    const scroll = async (top) => {
      await pane.evaluate((el, y) => {
        el.dispatchEvent(new WheelEvent('wheel', { deltaY: -10 }))
        el.scrollTop = y
        el.dispatchEvent(new Event('scroll'))
      }, top)
      await paint()
    }
    const marker = pane.getByText('opening row 2', { exact: true })
    const offset = () =>
      marker.evaluate(
        (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
      )
    await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 500)
    await paint()
    try {
      await scroll(72)
      await scroll(40)
      assert.deepEqual(reads, [null])
      const requested = page.waitForRequest(endpoint)
      await scroll(39)
      await requested
      await scroll(32)
      await scroll(28)
      assert.deepEqual(reads, [null, 'older'])
      const before = await offset()
      held.resolve()
      await pane.getByText('older row 0', { exact: true }).waitFor()
      await paint()
      assert.ok(Math.abs((await offset()) - before) < 3)
      assert.deepEqual(reads, [null, 'older'])
      await pane.getByRole('button', { name: '加载更早消息', exact: true }).evaluate((el) => el.click())
      await pane.getByText('manual row 0', { exact: true }).waitFor()
      assert.deepEqual(reads, [null, 'older', 'manual'])
      assert.equal(ctx.lifecycleWrites.length, 0)
    } finally {
      held.resolve()
    }
  })
})
