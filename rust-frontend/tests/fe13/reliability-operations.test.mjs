import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

test('W21-023–025 H066 stops a visible operation history cycle before merging, retries in place and resets on refresh', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandRecords, commandWrites, sessionRow } = ctx
      page.setDefaultTimeout(6000)
      const record = () => ({
        operationId: crypto.randomUUID(),
        targetId: 'east',
        threadId: 'shared',
        state: 'confirmed',
        action: 'message',
        reviewed: false,
      })
      const head = { ...record(), state: 'unknown' }
      const middle = record(),
        rejected = record(),
        end = record()
      commandRecords.push(head)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const requests = []
      const replies = [
        [[head], 'a'],
        [[rejected], 'a'],
        [[middle], 'b'],
        [[{ ...head, state: 'confirmed' }, rejected], 'a'],
        [[middle, end], null],
        [[end], 'b'],
        [[middle], 'a'],
        [[head], null],
      ]
      await page.route('**/targets/east/operation-history?*', (route) => {
        const req = route.request()
        const [items, nextCursor] = replies[requests.length]
        requests.push([req.method(), Object.fromEntries(new URL(req.url()).searchParams)])
        return route.fulfill({ json: { items, nextCursor } })
      })
      await page.getByRole('button', { name: '核对上次操作', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '会话操作记录' })
      const more = panel.getByRole('button', { name: '加载更多操作' })
      const error = panel.getByRole('alert')
      const rows = panel.locator('.operation-history-item')
      const expectRows = async (...items) => {
        assert.deepEqual(
          await rows.locator('code').allTextContents(),
          items.map((item) => item.operationId),
        )
      }
      const expectStall = async (...items) => {
        await more.click()
        await error.or(panel.getByText(rejected.operationId)).waitFor()
        await expectRows(...items)
        assert.equal(await error.innerText(), '操作记录分页未推进。')
        assert.match(await rows.first().innerText(), /结果未知/)
        assert.ok(await more.isEnabled())
      }
      await expectStall(head)
      await more.click()
      await panel.getByText(middle.operationId).waitFor()
      assert.equal(await error.count(), 0)
      await expectStall(head, middle)
      await more.click()
      await panel.getByText(end.operationId).waitFor()
      await expectRows(head, middle, end)
      assert.equal((await more.count()) + (await error.count()), 0)

      await panel.getByRole('button', { name: '刷新操作记录' }).click()
      await more.waitFor()
      await expectRows(end)
      await more.click()
      await panel.getByText(middle.operationId).waitFor()
      await more.click()
      await panel.getByText(head.operationId).waitFor()
      await expectRows(end, middle, head)
      assert.equal((await more.count()) + (await error.count()), 0)
      assert.deepEqual(
        requests,
        [null, 'a', 'a', 'b', 'b', null, 'b', 'a'].map((cursor) => [
          'GET',
          { threadId: 'shared', ...(cursor ? { cursor } : {}) },
        ]),
      )
      assert.deepEqual(commandWrites, [])
    },
    { holdVersions: () => true },
  ))

test('W21-025–029 rejected or retired history pages cannot settle an actual pending command', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandRecords, commandWrites, controls, sessionRow } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      controls.loseNext = true
      await page.getByLabel('会话消息输入').fill('合成待核对消息')
      await page.getByRole('button', { name: '发送', exact: true }).click()
      await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
      const pending = commandRecords.at(-1)
      assert.equal(pending.state, 'unknown')
      assert.equal(commandWrites.length, 1)
      const confirmed = { ...pending, state: 'confirmed' }
      const peer = { ...pending, targetId: 'west', operationId: crypto.randomUUID() }
      commandRecords.push(peer)
      const cursors = []
      const replies = [
        [[pending], 'a'],
        [[], 'b'],
        [[confirmed], 'a'],
        [[pending], 'a'],
        [[confirmed], null],
      ]
      await page.route('**/targets/east/operation-history?*', (route) => {
        const [items, nextCursor] = replies[cursors.length]
        cursors.push(new URL(route.request().url()).searchParams.get('cursor'))
        return route.fulfill({ json: { items, nextCursor } })
      })
      await page.getByRole('button', { name: '核对上次操作', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '会话操作记录' })
      const row = dialog.locator('.operation-history-item').filter({ hasText: pending.operationId })
      const more = dialog.getByRole('button', { name: '加载更多操作' })
      await row.getByText('结果未知', { exact: true }).waitFor()
      await more.click()
      await more.click()
      await dialog.getByText('操作记录分页未推进。').waitFor()
      assert.match(await row.innerText(), /结果未知/)

      // Deliver the next result even after its controller has been aborted.
      await page.evaluate((item) => {
        const fetch = window.fetch.bind(window)
        window.fetch = (path, init) => {
          if (!String(path).includes('/east/operation-history?')) return fetch(path, init)
          window.fetch = fetch
          return new Promise((resolve) => {
            window.lateHistory = {
              signal: init.signal,
              cursor: new URL(path, location.href).searchParams.get('cursor'),
              finish: () => resolve(Response.json({ items: [item], nextCursor: null })),
            }
          })
        }
      }, confirmed)
      await more.click()
      await page.waitForFunction(() => !!window.lateHistory)
      const target = dialog.getByLabel('操作记录连接')
      await target.selectOption('west')
      await dialog.getByText(peer.operationId).waitFor()
      assert.deepEqual(
        await page.evaluate(async () => {
          const { cursor, signal, finish } = window.lateHistory
          finish()
          await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
          return [cursor, signal.aborted]
        }),
        ['b', true],
      )
      assert.equal((await row.count()) + (await dialog.getByRole('alert').count()), 0)
      await target.selectOption('east')
      await row.getByText('结果未知', { exact: true }).waitFor()
      await more.click()
      await row.getByText('已确认', { exact: true }).waitFor()
      assert.equal(await more.count(), 0)
      await dialog.getByRole('button', { name: '关闭操作记录' }).click()
      assert.equal(await page.getByRole('button', { name: '核对操作', exact: true }).count(), 0)
      assert.equal(commandWrites.length, 1)
      assert.deepEqual(cursors, [null, 'a', 'b', null, 'a'])
    },
    { holdVersions: () => true },
  ))
