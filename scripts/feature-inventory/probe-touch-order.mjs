// Isolate the pinned order from the number of history rows in the workspace fixture.
// Both runs use the unmodified frontend and its simulated API, never a live RC service.
import assert from 'node:assert/strict'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

for (const withHistory of [false, true]) {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, a, b, preferences, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      preferences.east.data.pins = [a.id]
      preferences.west.data.pins = [b.id]
      b.lastInputAt = 20
      let historyReads = 0
      page.on('request', (request) => {
        const url = new URL(request.url())
        if (url.pathname.endsWith('/targets/west/threads') && url.searchParams.get('cursor') === 'older')
          historyReads++
      })
      await loginWorkspace(ctx)
      const rows = page.locator('.thread-list .thread-entry .session-title-text')
      const pinned = page.locator('.thread-list .thread-entry.pinned .session-title-text')
      await pinned.nth(1).waitFor()
      assert.deepEqual(await rows.allTextContents(), ['项目 A', '项目 B', '辅助项目'])
      const source = sessionRow('项目 A')
      if (withHistory) {
        // Settle the continuation before moving the two pins. The touch fixture's
        // scroll can otherwise compete with its fixed three-row assertion.
        const scroller = await source.locator('.avatar').evaluateHandle((row) => {
          while (row && !/auto|scroll/.test(getComputedStyle(row).overflowY)) row = row.parentElement
          row.style.maxHeight = '125px'
          row.scrollTop = row.scrollHeight
          return row
        })
        await sessionRow('历史项目').waitFor()
        await scroller.evaluate((el) => {
          el.style.maxHeight = ''
          el.scrollTop = 0
        })
      }
      assert.equal(historyReads, Number(withHistory))
      await source.locator('.thread-row').tap()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await ctx.showSessionList()
      await source.locator('.row-reorderable').waitFor()
      const cdp = await page.context().newCDPSession(page)
      const touch = (type, ...touchPoints) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints })
      const from = await source.locator('.thread-text').boundingBox()
      const dest = await sessionRow('项目 B').boundingBox()
      await touch('touchStart', { x: from.x + 15, y: from.y + 10 })
      await page.locator('.session-dragging').waitFor()
      await touch('touchMove', { x: from.x + 23, y: dest.y + dest.height - 10 })
      await page.waitForFunction(
        (start) => document.querySelector('[data-drag-slot]')?.getBoundingClientRect().top > start,
        from.y,
      )
      const [response] = await Promise.all([page.waitForResponse('**/session-order'), touch('touchEnd')])
      assert.equal(response.status(), 200)
      const expected = ['项目 B', '项目 A', '辅助项目']
      const verifyPins = async () => {
        await page.waitForFunction(
          (titles) => {
            const pins = [
              ...document.querySelectorAll('.thread-list .thread-entry.pinned .session-title-text'),
            ]
            return pins.length === titles.length && pins.every((e, i) => e.textContent.trim() === titles[i])
          },
          expected.slice(0, 2),
        )
        assert.equal(await page.getByLabel('会话排序', { exact: true }).inputValue(), 'manual')
      }
      await verifyPins()
      const titles = (await rows.allTextContents()).map((x) => x.trim())
      assert.deepEqual(titles, withHistory ? [...expected, '历史项目'] : expected)
      const [request] = ctx.sessionOrderWrites
      assert.equal(request.pinned, true)
      assert.deepEqual(Object.fromEntries(request.targets.map((t) => [t.targetId, t.positions.shared])), {
        west: 0,
        east: 1,
      })
      assert.equal(preferences.west.manualRanks.shared, 0)
      assert.equal(preferences.east.manualRanks.shared, 1)
      const readsBeforeReload = historyReads
      await page.reload()
      await verifyPins()
      assert.equal(ctx.sessionOrderWrites.length, 1)
      assert.equal(ctx.preferenceWrites.length, 0)
      assert.equal(ctx.commandWrites.length + ctx.lifecycleWrites.length, 0)
      console.log(
        JSON.stringify({
          historyReads: readsBeforeReload,
          rows: titles.length,
          fixedThreeMatch: titles.length === 3,
          pinnedAfterReload: true,
          writes: 1,
          status: response.status(),
        }),
      )
    },
    { hasTouch: true, viewport: { width: 390, height: 740 } },
  )
}
