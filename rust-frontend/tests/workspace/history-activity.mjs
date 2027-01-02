import assert from 'node:assert/strict'

import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

export async function assertHistoryActivity() {
  for (const width of [375, 1280]) {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, updateAttention } = ctx
        page.setDefaultTimeout(6000)
        updateAttention(false)
        const reads = []
        const scope = { targetId: 'east', epoch: 'east-epoch', threadId: 'shared' }
        const turn = (id, n, hasActivity) => ({
          id,
          status: 'completed',
          hasActivity,
          items: Array.from({ length: n }, (_, i) => ({ id: id + i, type: 'agentMessage', text: id + i })),
        })
        await page.route('**/threads/shared/transcript*', (r) =>
          r.fulfill({
            json: {
              ...scope,
              turns: [
                turn('old', 16, true),
                turn('empty', 1, false),
                turn('unknown', 31),
                turn('last', 1, true),
              ],
              nextCursor: null,
            },
          }),
        )
        await page.route('**/turns/*/activity*', (r) => {
          reads.push('activity')
          return r.fulfill({
            json: {
              ...scope,
              items: [
                {
                  id: 'diff',
                  type: 'fileChange',
                  text: 'sample',
                  status: 'completed',
                  output: '+added\n-removed\n'.repeat(90),
                },
                ...['one', 'two'].map((id) => ({
                  id,
                  type: 'commandExecution',
                  text: id,
                  status: 'completed',
                  truncatedOutput: true,
                  output: id === 'one' ? 'preview' : '',
                })),
              ],
              nextCursor: 'older',
            },
          })
        })
        await page.route('**/items/*', (r) => {
          const url = new URL(r.request().url())
          assert.equal(url.searchParams.get('field'), 'output')
          const offset = Number(url.searchParams.get('offset'))
          reads.push(url.pathname.split('/').pop() + offset)
          return r.fulfill({
            json: {
              ...scope,
              ...(offset ? { text: 'end', nextOffset: null } : { text: 'start', nextOffset: 5 }),
            },
          })
        })
        await loginWorkspace(ctx)
        await sessionRow('项目 A').click()
        const buttons = page.getByRole('button', { name: '执行记录', exact: true })
        await buttons.nth(1).waitFor()
        assert.equal(await buttons.count(), 2)
        assert.deepEqual(reads, [])
        await buttons.first().press('Enter')
        const more = page.getByRole('button', { name: '查看完整输出' })
        await more.first().waitFor()
        assert.equal(await more.count(), 2)
        assert.deepEqual(reads, ['activity'])
        await more.first().click()
        await page.getByText('startend', { exact: true }).waitFor()
        const reviews = page.getByRole('button', { name: '查看输出详情' })
        const review = reviews.nth(1)
        await review.click()
        const detail = page.getByRole('dialog', { name: '输出详情' })
        await detail.getByText('startend', { exact: true }).waitFor()
        for (const w of [width, width === 375 ? 1280 : 375, width]) {
          await page.setViewportSize({ width: w, height: 780 })
          const box = await detail.boundingBox()
          assert.ok(box && Math.abs(box.x + box.width - w) <= 1)
          assert.ok(w === 375 ? box.x < 1 : box.x > 400)
        }
        await page.keyboard.press('Escape')
        await detail.waitFor({ state: 'detached' })
        assert.ok(await review.evaluate((button) => document.activeElement === button))
        await reviews.first().click()
        await detail.locator('.diff-add').first().waitFor()
        assert.equal(await detail.locator('.diff-delete').count(), 90)
        await detail.evaluate((el) => (el.scrollTop = el.scrollHeight))
        await detail.getByRole('button', { name: '关闭详情' }).click()
        await detail.waitFor({ state: 'detached' })
        assert.ok(await reviews.first().evaluate((el) => document.activeElement === el))
        assert.deepEqual(reads, ['activity', 'one0', 'one5'])
        await buttons.first().press('Enter')
        assert.equal(await buttons.first().getAttribute('aria-expanded'), 'false')
        assert.ok(await buttons.first().evaluate((el) => el === document.activeElement))
        const editor = page.getByLabel('会话消息输入')
        await editor.fill('draft')
        await editor.evaluate((el) => el.setSelectionRange(1, 3))
        // Hold the actual transport after it receives the signal. Even when
        // abort cannot stop delivery, the replacement must own the panel.
        await page.evaluate(() => {
          const fetch = window.fetch.bind(window)
          window.fetch = (path, init) => {
            if (!window.holdPath || !String(path).includes(window.holdPath)) return fetch(path, init)
            window.holdPath = null
            return new Promise((resolve, reject) => {
              window.pendingRead = {
                signal: init.signal,
                release(fail) {
                  if (fail) reject(new Error('obsolete'))
                  else
                    resolve(
                      Response.json({
                        items: [{ id: 'obsolete', type: 'commandExecution', text: 'obsolete' }],
                        text: 'obsolete',
                        nextOffset: null,
                        nextCursor: null,
                      }),
                    )
                },
              }
            })
          }
        })
        for (const output of [false, true])
          for (const fail of [false, true]) {
            await page.evaluate((output) => {
              window.pendingRead = null
              window.holdPath = output ? '/items/one' : '/activity'
            }, output)
            await buttons.first().click()
            if (output) await more.first().click()
            await page.waitForFunction(() => !!window.pendingRead)
            await buttons.first().click()
            assert.equal(await page.evaluate(() => window.pendingRead.signal.aborted), true)
            await buttons.first().click()
            await more.first().waitFor()
            if (output) {
              await more.first().click()
              await page.getByText('startend', { exact: true }).waitFor()
            }
            await buttons.first().focus()
            await page.evaluate(async (fail) => {
              window.pendingRead.release(fail)
              await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
            }, fail)
            const panel = page.locator('.turn-activity')
            assert.doesNotMatch(await panel.innerText(), /obsolete|失败|正在加载/)
            assert.match(await panel.innerText(), output ? /startend/ : /preview/)
            assert.ok(await buttons.first().evaluate((el) => el === document.activeElement))
            await buttons.first().click()
          }
        assert.deepEqual(await editor.evaluate((el) => [el.value, el.selectionStart, el.selectionEnd]), [
          'draft',
          1,
          3,
        ])
        await buttons.nth(1).click()
        await page.getByRole('button', { name: '加载更早执行记录' }).click()
        await page.getByText('执行记录分页游标未推进。').waitFor()
        assert.equal(await more.count(), 2)
        await buttons.nth(1).click()
        // A request from the east target must not settle into the same IDs on west.
        await page.evaluate(() => {
          window.pendingRead = null
          window.holdPath = '/items/one'
        })
        await buttons.first().click()
        await more.first().click()
        await page.waitForFunction(() => !!window.pendingRead)
        await ctx.showSessionList()
        scope.targetId = 'west'
        scope.epoch = ctx.versions.west.epoch
        await sessionRow('项目 B').click()
        await buttons.nth(1).waitFor()
        assert.equal(await buttons.first().getAttribute('aria-expanded'), 'false')
        assert.ok(await page.evaluate(() => window.pendingRead.signal.aborted))
        await buttons.first().click()
        await more.first().waitFor()
        await page.evaluate(() => window.pendingRead.release(false))
        await page.route('**/items/one*', (r) => r.fulfill({ json: { text: 'bad', nextOffset: 0 } }))
        await more.first().click()
        await page.getByText(/输出分页位置未推进/).waitFor()
        assert.doesNotMatch(await page.locator('.turn-activity').innerText(), /obsolete|startend/)
        await page.unroute('**/items/one*')
        await more.first().click()
        await page.getByText('startend', { exact: true }).waitFor()
        ctx.versions.west = { ...ctx.versions.west, epoch: 'next-west' }
        scope.epoch = 'next-west'
        await page.route('**/threads/shared/transcript*', (r) =>
          r.fulfill({
            json: { ...scope, turns: [turn('long', 135, true), turn('tail', 1, false)], nextCursor: null },
          }),
        )
        ctx.publish()
        await page.locator('.turn-activity').waitFor({ state: 'detached' })
        await page.waitForFunction(() => history.state?.codexRcOpenSession?.epoch === 'next-west')
        await page.getByText('tail0', { exact: true }).waitFor()
        const viewport = page.locator('.transcript')
        await page.locator('.turn-placeholder').first().waitFor({ state: 'attached' })
        await buttons.first().click()
        await more.first().waitFor()
        const count = reads.length
        await viewport.evaluate((el) => (el.scrollTop = 0))
        await page.getByText('long0', { exact: true }).waitFor()
        assert.equal(await buttons.first().getAttribute('aria-expanded'), 'true')
        await viewport.evaluate((el) => (el.scrollTop = el.scrollHeight))
        await page.getByText('tail0', { exact: true }).waitFor()
        assert.equal(reads.length, count)
        assert.equal(await more.count(), 2)
      },
      { viewport: { width, height: 812 } },
    )
  }
}
