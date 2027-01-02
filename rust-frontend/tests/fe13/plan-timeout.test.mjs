import assert from 'node:assert/strict'
import test from 'node:test'
import { performance } from 'node:perf_hooks'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { button, draft, prepare } from '../tasks/review/workspace.mjs'

// The production bundle must run its own 60 s timer. Only HTTP and WebSocket
// peers are simulated here. No browser clock installation or time scaling.
test(
  'FE13.5 W19-350/356/358/778 a real minute triggers one read, no resend, then accepts a late identical report',
  { timeout: 100000 },
  (t) =>
    withWorkspaceFixture(async (ctx) => {
      const { a, controls, commandWrites, versions } = ctx
      const turnId = 'fixture-active'
      const planRevision = 'd'.repeat(64)
      Object.assign(a, { status: 'active', activeTurnId: turnId, planRevision, planReportId: 'a'.repeat(32) })
      controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
      const { page, input, toggle, plan, path, scope, writes } = await prepare(ctx)
      const reads = []
      await page.route(path + 'details?*', (route) => {
        const req = route.request()
        assert.equal(req.method(), 'GET')
        assert.equal(new URL(req.url()).searchParams.get('section'), 'plan')
        reads.push({ id: a.planReportId, at: performance.now() })
        return route.fulfill({
          json: { ...scope, thread: a, plan: { turnId, steps: [{ step: '阶段甲', status: 'inProgress' }] } },
        })
      })
      await toggle.click()
      const request = button(plan, '更新计划')
      const regenerate = button(plan, '重新生成计划')
      await plan.getByText('已完成 0 / 1', { exact: true }).waitFor()
      await request.and(plan.locator(':enabled')).waitFor()
      const start = performance.now()
      await request.click()
      await plan.getByText(/已发送，等待 Codex 上报/).waitFor()
      assert.ok(await request.isDisabled())
      assert.ok(await regenerate.isDisabled())
      assert.equal(reads.length, 1)
      assert.equal(commandWrites.length, 1)
      assert.equal(commandWrites[0].body.expectedTurnId, turnId)
      assert.equal(ctx.commandRecords.at(-1).state, 'confirmed')
      await plan.getByText(/已等待 60 秒/).waitFor({ timeout: 75000 })
      await request.and(plan.locator(':enabled')).waitFor()
      assert.ok(await regenerate.isEnabled())
      assert.deepEqual(
        reads.map((read) => read.id),
        ['a'.repeat(32), 'a'.repeat(32)],
      )
      const elapsed = reads[1].at - start
      t.diagnostic('Elapsed from click to the readback: ' + Math.round(elapsed) + ' ms')
      assert.ok(elapsed >= 60000, 'A read before 60 seconds is premature')
      assert.equal(await input.inputValue(), draft)
      a.planReportId = 'b'.repeat(32)
      versions.east.revision++
      ctx.publish()
      await plan.getByText('已收到本轮清单，阶段和进度未变。', { exact: true }).waitFor()
      assert.equal(await plan.getByText(/已等待 60 秒/).count(), 0)
      assert.equal(a.planRevision, planRevision)
      assert.equal(reads.length, 3)
      assert.equal(reads[2].id, a.planReportId)
      assert.deepEqual(writes, [['POST', '/api/v2/targets/east/threads/shared/messages']])
      assert.equal(commandWrites.length, 1)
      assert.equal(await input.inputValue(), draft)
    }),
)
