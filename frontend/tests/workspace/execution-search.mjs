import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { openSessionActions } from '../session-inspection.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

for (const width of [375, 1280])
  test('EX15 prepend and live append preserve expanded reading position ' + width, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, controls, interactionWrites } = ctx
      // The unrelated west approval must be absent from the initial workspace snapshot.
      ctx.updateAttention(false, undefined, false)
      await page.setViewportSize({ width, height: 800 })
      await loginWorkspace(ctx)
      page.setDefaultTimeout(6500)
      const scope = { targetId: 'east', epoch: 'east-epoch', threadId: 'shared' }
      const turn = (id, n, hasActivity = false) => ({
        id,
        status: 'completed',
        hasActivity,
        items: Array.from({ length: n }, (_, i) => ({ type: 'agentMessage', id: id + i, text: id + i })),
      })
      let pages = 0,
        activities = 0
      await page.route('**/threads/shared/transcript*', (route) => {
        const older = new URL(route.request().url()).searchParams.has('cursor')
        if (older) pages++
        return route.fulfill({
          json: {
            ...scope,
            turns: older
              ? [turn('prior', 6)]
              : [turn('read', 12, true), { ...turn('turn', 9), status: 'inProgress' }],
            nextCursor: older ? null : 'previous',
          },
        })
      })
      await page.route('**/turns/*/activity*', (route) => {
        activities++
        return route.fulfill({
          json: {
            ...scope,
            items: [{ id: 'cmd', type: 'commandExecution', status: 'completed', text: 'anchor command' }],
            nextCursor: null,
          },
        })
      })
      await sessionRow('项目 A').click()
      const entry = page.getByRole('button', { name: '执行记录', exact: true })
      await entry.click()
      const anchor = page.getByText('anchor command', { exact: true })
      await anchor.waitFor()
      await anchor.evaluate(async (el) => {
        await document.fonts.ready
        el.scrollIntoView({ block: 'center' })
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      const latest = page.getByRole('button', { name: '跳到最新消息' })
      await latest.waitFor()
      const y = (await anchor.boundingBox()).y
      await page.getByRole('button', { name: '加载更早消息' }).evaluate((el) => el.click())
      await page.getByText('prior0', { exact: true }).waitFor()
      assert.ok(Math.abs((await anchor.boundingBox()).y - y) < 8)
      sendLiveFrame(controls, true, [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'live', type: 'agentMessage', text: 'appended text', status: 'inProgress' }],
        },
      ])
      const appended = page.getByText('appended text', { exact: true })
      await appended.waitFor()
      assert.ok(Math.abs((await anchor.boundingBox()).y - y) < 8)
      assert.equal(await entry.getAttribute('aria-expanded'), 'true')
      await latest.click()
      await latest.waitFor({ state: 'detached' })
      assert.equal(pages, 1)
      assert.equal(activities, 1)
      assert.equal(interactionWrites.length, 0)
      assert.equal(controls.mostSockets, 1)
    })
  })

for (const width of [375, 1280]) {
  test('EX01 EX04 EX05 EX17 EX18 archived execution search and retry ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, created, row, statusFilter, sessionRow, commandWrites, lifecycleWrites } = ctx
        page.setDefaultTimeout(6500)
        await page.addInitScript(() =>
          localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ renderAllMessages: true })),
        )
        ctx.updateAttention(false, undefined, false)
        created.push({
          target: 'west',
          archived: true,
          thread: { ...row('created-1', '归档执行夹具'), attached: false, status: 'notLoaded' },
        })
        const items = Array.from({ length: 135 }, (_, i) => ({
          id: 'm' + i,
          type: 'agentMessage',
          text: '归档正文' + i,
        }))
        const reads = []
        await page.route('**/threads/created-1/transcript*', (r) =>
          r.fulfill({
            json: {
              targetId: 'west',
              threadId: 'created-1',
              epoch: 'west-epoch',
              turns: [{ id: 'arch', status: 'completed', hasActivity: true, items }],
              nextCursor: null,
            },
          }),
        )
        await page.route('**/threads/created-1/turns/arch/activity*', (r) => {
          reads.push(new URL(r.request().url()).searchParams.get('archived'))
          if (reads.length === 1) return r.abort('timedout')
          if (reads.length === 2)
            return r.fulfill({
              status: 503,
              json: { code: 'TARGET_READ_UNAVAILABLE', detail: '合成设备暂时离线' },
            })
          return r.fulfill({ json: { items: [], nextCursor: null } })
        })
        await loginWorkspace(ctx)
        await ctx.showSessionList()
        await statusFilter.selectOption('archived')
        await sessionRow('归档执行夹具').locator('.thread-row').click()
        await page.getByText('归档正文134', { exact: true }).waitFor()
        assert.equal(await page.locator('.turn-placeholder').count(), 0)
        assert.equal(await page.locator('.message.agent').count(), 135)
        const actions = await openSessionActions(page)
        await actions.getByRole('button', { name: '查找消息', exact: true }).click()
        const query = page.getByLabel('查找已加载消息')
        await query.fill('归档正文')
        await page.getByText('135 / 135', { exact: true }).waitFor()
        await query.press('Enter')
        await page.getByText('1 / 135', { exact: true }).waitFor()
        await query.press('Escape')
        const entry = page.getByRole('button', { name: '执行记录', exact: true })
        assert.equal(await entry.count(), 1)
        assert.deepEqual(reads, [])
        await entry.press('Enter')
        const panel = page.locator('.turn-activity')
        await panel.getByRole('alert').waitFor()
        assert.deepEqual(reads, ['true', 'true'])
        await panel.getByRole('button', { name: '重试', exact: true }).click()
        await panel.getByText('本轮暂无可用执行记录。').waitFor()
        await entry.press('Enter')
        assert.equal(await entry.getAttribute('aria-expanded'), 'false')
        assert.ok(await entry.evaluate((el) => document.activeElement === el))
        assert.deepEqual(reads, ['true', 'true', 'true'])
        assert.equal(commandWrites.length + lifecycleWrites.length, 0)
        // Flush any deferred save without waiting for the debounce timer.
        // Keep search and activity panel navigation local to this view.
        const saved = await page.evaluate(() => {
          window.dispatchEvent(new Event('pagehide'))
          return !!history.state?.codexRcReadingPositions?.some((entry) => entry.mark)
        })
        assert.equal(saved, false, 'Only a manual scroll can store the new reading position')
        assert.equal(
          ctx.writes.some((path) => path.endsWith('/reading')),
          false,
        )
      },
      { viewport: { width, height: 800 } },
    ),
  )
}

for (const width of [375, 1280])
  test('EX03 EX05 append across execution block boundaries without prefetch ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, sessionRow } = ctx
        page.setDefaultTimeout(7000)
        ctx.updateAttention(false, undefined, false)
        const item = (i) => ({ id: 'chunk' + i, type: 'agentMessage', text: '分块正文' + i })
        const history = {
          id: 'saved',
          status: 'completed',
          hasActivity: true,
          items: Array.from({ length: 15 }, (_, i) => item(i)),
        }
        const last = { id: 'turn', status: 'inProgress', items: [item(99)] }
        const reads = []
        page.on('request', (r) => {
          if (/\/(activity\?|items\/)/.test(r.url())) reads.push(r.url())
        })
        await page.route('**/threads/shared/transcript*', (r) => {
          const older = new URL(r.request().url()).searchParams.has('cursor')
          return r.fulfill({
            json: {
              targetId: 'east',
              epoch: 'east-epoch',
              threadId: 'shared',
              turns: older
                ? [{ id: 'prior', status: 'completed', hasActivity: false, items: [item(100)] }]
                : [history, last],
              nextCursor: older ? null : 'prior',
            },
          })
        })
        await loginWorkspace(ctx)
        await sessionRow('项目 A').click()
        const toggle = page.getByRole('button', { name: '执行记录', exact: true })
        await toggle.waitFor()
        // Scrolling to the top can load this page before the button receives the click.
        await page.getByRole('button', { name: '加载更早消息' }).evaluate((el) => el.click())
        await page.getByText('分块正文100', { exact: true }).waitFor()
        const subscription = controls.liveSelection.subscription
        for (const end of [15, 16, 30, 31, 32]) {
          if (end > 15)
            sendLiveFrame(controls, true, [
              { ...history, items: Array.from({ length: end - 15 }, (_, i) => item(15 + i)) },
              last,
            ])
          const tail = page.getByText('分块正文' + (end - 1), { exact: true })
          await tail.waitFor()
          assert.equal(await toggle.count(), 1)
          assert.equal(
            await page
              .locator('section.turn')
              .filter({ has: tail })
              .getByRole('button', { name: '执行记录', exact: true })
              .count(),
            1,
          )
          assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
          assert.equal(controls.liveSelection.subscription, subscription)
        }
        assert.deepEqual(reads, [])
      },
      { viewport: { width, height: 800 } },
    ),
  )

for (const width of [375, 1280])
  test('PR-12 historical output stops after four pages until next segment ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow } = ctx
        page.setDefaultTimeout(8000)
        ctx.updateAttention(false, undefined, false)
        const scope = { targetId: 'east', threadId: 'shared', epoch: 'east-epoch' }
        const offsets = []
        const output = '示例🙂x'.repeat(7500)
        await page.route('**/threads/shared/transcript*', (r) =>
          r.fulfill({
            json: {
              ...scope,
              turns: ['history', 'turn'].map((id) => ({
                id,
                status: 'completed',
                hasActivity: true,
                items: [{ id, type: 'agentMessage', text: id }],
              })),
              nextCursor: null,
            },
          }),
        )
        await page.route('**/turns/history/activity*', (r) =>
          r.fulfill({
            json: {
              ...scope,
              items: [
                {
                  id: 'cmd',
                  type: 'commandExecution',
                  text: '合成分页',
                  status: 'completed',
                  output: '短预览',
                  truncatedOutput: true,
                },
              ],
              nextCursor: null,
            },
          }),
        )
        await page.route('**/items/cmd*', (r) => {
          const params = new URL(r.request().url()).searchParams
          assert.equal(params.get('turnId'), 'history')
          assert.equal(params.get('field'), 'output')
          const offset = Number(params.get('offset'))
          offsets.push(offset)
          return r.fulfill({
            json: {
              ...scope,
              text: offset < 120000 ? output : '示例🙂x',
              nextOffset: offset < 120000 ? offset + 30000 : null,
              totalLength: 120004,
            },
          })
        })
        await loginWorkspace(ctx)
        await sessionRow('项目 A').click()
        await page.getByRole('button', { name: '执行记录', exact: true }).click()
        const first = page.getByRole('button', { name: '查看完整输出' })
        await first.waitFor()
        assert.deepEqual(offsets, [])
        await first.click()
        const next = page.getByRole('button', { name: '查看下一段输出' })
        await next.waitFor()
        assert.deepEqual(offsets, [0, 30000, 60000, 90000])
        const panel = page.locator('.turn-activity')
        assert.ok((await panel.textContent()).includes(output.repeat(4)))
        await next.click()
        await panel.getByText(/从偏移 120000 开始/).waitFor()
        await panel.getByText('示例🙂x', { exact: true }).waitFor()
        assert.equal(await next.count(), 0)
        assert.deepEqual(offsets, [0, 30000, 60000, 90000, 120000])
        assert.ok(!(await panel.textContent()).includes(output))
      },
      { viewport: { width, height: 800 } },
    ),
  )
