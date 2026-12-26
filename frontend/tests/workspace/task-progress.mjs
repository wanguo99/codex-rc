import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

test('task progress: swipe opens the scoped child transcript, plan and explicit goal controls', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, versions, a } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      const base = '**/targets/east/threads/shared'
      const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
      const calls = []
      let reads = 0
      await page.route(base + '/details', (route) =>
        route.fulfill({
          json: {
            ...scope,
            thread: a,
            children: {
              items: [{ id: 'sub', title: '合成检查员', role: 'reviewer', status: 'active' }],
              more: false,
            },
            goal: {
              goal: {
                objective: '检查发送操作',
                updatedAt: 12,
                status: calls.length ? 'paused' : 'active',
                timeUsedSeconds: 4,
                tokensUsed: 90,
                tokenBudget: 100,
              },
            },
            plan: {
              turnId: 'test',
              steps: [
                { step: '核对输出', status: 'completed' },
                { step: '验证并发', status: 'inProgress' },
              ],
            },
          },
        }),
      )
      await page.route(base + '/children/sub/transcript?*', (route) => {
        reads++
        assert.equal(new URL(route.request().url()).searchParams.get('epoch'), scope.epoch)
        return route.fulfill({
          json: {
            ...scope,
            threadId: 'sub',
            nextCursor: null,
            turns: [
              {
                id: 'child-turn',
                status: 'completed',
                items: [{ type: 'agentMessage', id: 'reply', text: '子智能体已核验' }],
              },
            ],
          },
        })
      })
      await page.route(base + '/goal', (route) => {
        assert.equal(route.request().method(), 'PATCH')
        const body = route.request().postDataJSON()
        calls.push(body)
        return route.fulfill({
          json: {
            ...scope,
            action: 'goal',
            state: 'confirmed',
            operationId: body.operationId,
            reviewed: false,
            updatedAt: 3,
          },
        })
      })
      await loginWorkspace(ctx)
      const entry = sessionRow('项目 A')
      await entry.locator('.thread-row').evaluate((el) => {
        for (const [type, x] of [
          ['touchstart', 230],
          ['touchmove', 160],
          ['touchend', 65],
        ]) {
          const e = new Event(type, { bubbles: true, cancelable: true })
          const points = [{ identifier: 7, clientX: x, clientY: 200 }]
          Object.defineProperties(e, {
            touches: { value: type === 'touchend' ? [] : points },
            changedTouches: { value: points },
          })
          el.dispatchEvent(e)
        }
      })
      await entry.getByRole('button', { name: '任务进度' }).click()
      const panel = page.getByRole('dialog', { name: '任务进度' })
      await panel.getByText('检查发送操作', { exact: true }).waitFor()
      await panel.getByText('进行中 · 验证并发').waitFor()
      assert.equal(reads, 0)
      await panel.getByRole('button', { name: /合成检查员/ }).click()
      await panel.getByText('子智能体已核验').waitFor()
      assert.equal(reads, 1)
      assert.equal(await panel.locator('textarea').count(), 0)
      await panel.getByRole('button', { name: '返回任务进度' }).click()
      await panel.getByRole('button', { name: '暂停目标' }).click()
      assert.equal(calls.length, 0)
      await panel.getByRole('button', { name: '确认暂停目标' }).click()
      await panel.getByRole('button', { name: '恢复目标' }).waitFor()
      assert.equal(calls.length, 1)
      assert.equal(calls[0].expectedUpdatedAt, 12)
      assert.equal(calls[0].change, 'pause')
      await panel.getByRole('button', { name: '关闭任务进度' }).click()
      await entry.waitFor()
      assert.deepEqual(ctx.lifecycleWrites, [])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { viewport: { width: 375, height: 667 }, hasTouch: true },
  ))
