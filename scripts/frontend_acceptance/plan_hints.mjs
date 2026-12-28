// A synthetic H086 transition per cause, followed by switching between two simulated targets.
import assert from 'node:assert/strict'
import test from 'node:test'
import { button, prepare } from '../../frontend/tests/tasks/review/workspace.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'

test('W19-775/020 each unavailable proposal explains why to check, then retires without stealing focus', () =>
  withWorkspaceFixture(async (ctx) => {
    const verified = { inputVersion: 'a'.repeat(64), serialMessages: true }
    ctx.controls.controlStatusOverride = verified
    const { page, toggle, plan, ready, path, writes } = await prepare(ctx, { mode: 'plan' })
    await toggle.click()
    await ready.waitFor()
    const request = button(plan, '更新方案')
    const notice = '请核对会话模式、待办和权限'
    const hint = plan.getByRole('status').and(plan.getByText(notice, { exact: true }))
    assert.ok(await request.isEnabled())
    async function recheck(change) {
      ctx.controls.controlStatusOverride = { ...verified, ...change }
      const [response] = await Promise.all([
        page.waitForResponse(path + 'control'),
        page.evaluate(() => {
          for (const value of ['hidden', 'visible']) {
            Object.defineProperty(document, 'visibilityState', { value, configurable: true })
            document.dispatchEvent(new Event('visibilitychange'))
          }
        }),
      ])
      const { thread, inputVersion } = await response.json()
      assert.equal(response.status(), 200)
      assert.equal(thread.id, ctx.a.id)
      for (const key of Object.keys(change))
        assert.deepEqual(key === 'inputVersion' ? inputVersion : thread[key], change[key])
    }
    for (const change of [
      { inputVersion: null },
      { pendingCount: 1 },
      { needsAttention: true },
      { flags: ['waitingOnApproval'] },
      { modeRevision: null },
      { proposalPending: true },
    ]) {
      await recheck(change)
      await hint.waitFor()
      assert.ok(await request.isDisabled())
      assert.ok(await hint.isVisible())
      assert.equal(await hint.innerText(), notice)
      await request.evaluate((el) => el.click())
      await recheck({})
      await hint.waitFor({ state: 'detached' })
      assert.equal(await hint.count(), 0)
      assert.ok(await request.isEnabled())
      assert.deepEqual([writes, ctx.commandWrites], [[], []])
    }

    await plan.focus()
    assert.ok(await plan.evaluate((el) => el === document.activeElement))
    await toggle.evaluate((original) => {
      window.planFocusReturns = 0
      document.addEventListener(
        'focusin',
        ({ target }) => {
          if (target === original || target.matches('.chat-header .plan-toggle')) window.planFocusReturns++
        },
        true,
      )
    })
    await ctx.sessionRow('项目 B').locator('.thread-row').click()
    await page.getByRole('heading', { name: '项目 B', exact: true }).waitFor()
    await plan.waitFor({ state: 'detached' })
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
    assert.equal(await page.evaluate(() => window.planFocusReturns), 0)
    assert.deepEqual([writes, ctx.commandWrites], [[], []])
  }))
