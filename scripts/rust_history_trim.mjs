// P2-08 F16-060. A later live snapshot can push the oldest H108 page out.
import assert from 'node:assert/strict'
import test from 'node:test'
import { sendLiveFrame } from '../frontend/tests/live-transcript.mjs'
import { withWorkspaceFixture } from '../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../frontend/tests/workspace/login.mjs'

test('a trimmed top stays manual across scrolling, then reloads by the original cursor', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, controls } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      const requests = []
      const endpoint = '**/targets/east/threads/shared/transcript?*'
      const turn = (id, count, size) => ({
        id,
        status: 'completed',
        items: Array.from({ length: count }, (_, i) => ({
          id: 'row-' + i,
          type: 'userMessage',
          text: id + ' / ' + i + '  ' + '读'.repeat(size),
        })),
      })
      const latest = turn('tail', 1, 10)
      let bytes = 0
      await page.route(endpoint, (route) => {
        const n = Number(new URL(route.request().url()).searchParams.get('cursor'))
        requests.push(n)
        const turns = [n ? turn('old-' + n, 24, 2860) : latest]
        bytes += Buffer.byteLength(JSON.stringify(turns))
        assert.ok(Buffer.byteLength(JSON.stringify(turns)) < 256 * 1024)
        return route.fulfill({
          json: {
            targetId: 'east',
            epoch: ctx.versions.east.epoch,
            threadId: 'shared',
            turns,
            nextCursor: String(n + 1),
            prefetchOlder: false,
          },
        })
      })
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      await controls.waitForLiveSelection('east', 'shared')
      const pane = page.locator('.transcript')
      const older = pane.getByRole('button', { name: '加载更早消息', exact: true })
      const reload = pane.getByRole('button', { name: '重新加载已收起的更早消息', exact: true })
      const paint = () =>
        page.evaluate(
          () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
        )
      const press = async (b) => {
        const got = page.waitForResponse(endpoint)
        await b.evaluate((el) => el.click())
        await got
        await paint()
      }
      await older.waitFor()
      for (let i = 1; i <= 20; i++) await press(older)
      assert.deepEqual(
        requests,
        Array.from({ length: 21 }, (_, i) => i),
      )
      const extra = turn('new', 6, 6000)
      const budget = 4 * 1024 * 1024
      assert.ok(bytes < budget && bytes + Buffer.byteLength(JSON.stringify(extra)) > budget)
      sendLiveFrame(controls, true, [latest, extra])
      await reload.waitFor()
      await pane.evaluate((el) => {
        el.dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))
        el.scrollTop = 0
        el.dispatchEvent(new Event('scroll'))
      })
      await paint()
      assert.equal(requests.length, 21)
      assert.equal(await pane.getByRole('button', { name: /尚未同步/ }).count(), 0)
      await press(reload)
      assert.equal(requests.at(-1), 20)
      assert.equal(requests.length, 22)
      await pane.locator('[data-message-key*="old-20"]').first().waitFor()
      await older.waitFor()
      assert.equal(await reload.count(), 0)
      assert.equal(ctx.lifecycleWrites.length, 0)
    },
    { personal: { revision: 1, settings: { renderAllMessages: true } } },
  )
})
