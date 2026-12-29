import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

test('W21-008,045–049: display old queue records read-only and retire a pending page on scope change', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandRecords, commandWrites, sessionRow } = ctx
      const labels = new Map([
        ['queue_add', '加入队列'],
        ['queue_update', '编辑队列'],
        ['queue_delete', '移除队列消息'],
        ['queue_reorder', '调整队列顺序'],
        ['queue_start', '启动队列'],
      ])
      const scope = { targetId: 'east', threadId: 'shared', reviewed: false }
      const prior = Array.from(labels.keys(), (action) => ({
        ...scope,
        action,
        state: 'confirmed',
        operationId: crypto.randomUUID(),
      }))
      commandRecords.push(...prior, {
        ...scope,
        operationId: crypto.randomUUID(),
        action: 'settings',
        state: 'unknown',
      })
      const queue = []
      page.on('request', (r) => {
        if (/\/queue(?:[/?]|$)/.test(r.url())) queue.push(r.method())
      })
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.getByRole('button', { name: '核对上次操作', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '会话操作记录' })
      const items = panel.locator('.operation-history-item')
      for (const item of prior) {
        const record = items.filter({ hasText: item.operationId })
        await record.getByText(labels.get(item.action), { exact: true }).waitFor()
        assert.equal(await record.getByRole('button').count(), 0)
      }
      const gate = Promise.withResolvers()
      await page.route('**/targets/east/operation-history*', async (route) => {
        await gate.promise
        return route.fallback()
      })
      try {
        await Promise.all([
          page.waitForRequest('**/targets/east/operation-history*'),
          panel.getByRole('button', { name: '刷新操作记录' }).click(),
        ])
        // The modal normally covers the sidebar. Trigger a selection change
        // directly so this assertion measures retirement of the old panel.
        await sessionRow('辅助项目')
          .locator('.thread-row')
          .evaluate((el) => el.click())
        await page.locator('.chat-heading').getByText('辅助项目', { exact: true }).waitFor()
        assert.equal(await panel.count(), 0)
      } finally {
        gate.resolve()
      }
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(queue, [])
      assert.equal(await page.locator('.queue-button').count(), 0)
    },
    { holdVersions: () => true },
  ))
