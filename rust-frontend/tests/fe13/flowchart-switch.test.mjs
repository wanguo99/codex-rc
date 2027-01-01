import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { assertChartCancellation } from '../workspace/flowcharts.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

test('W13-144/148 · switching cancels the active chart before the other target replies', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    // Start with B already clear so the fixture's attention update cannot move it during the click.
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await ctx
      .sessionRow('项目 B')
      .locator('.thread-row')
      .evaluate((button) => {
        button.addEventListener(
          'click',
          () => {
            window.jobsAtSwitch = [...window.chartJobs]
          },
          { capture: true, once: true },
        )
      })
    const reads = []
    await page.route('**/targets/west/threads/shared/transcript?*', async (route) => {
      const state = await page.evaluate(() => ({
        selected: document.querySelector('.thread-row[aria-current="true"] .session-title-text')?.textContent,
        atClick: window.jobsAtSwitch,
        jobs: window.chartJobs,
        slots: document.querySelectorAll('.flowchart-slot').length,
      }))
      reads.push({ request: route.request(), state })
      await route.fallback()
    })

    await assertChartCancellation(ctx)
    assert.ok(reads.length)
    const { request, state } = reads[0]
    assert.deepEqual(state, { selected: '项目 B', atClick: ['running'], jobs: ['cancelled'], slots: 0 })
    assert.equal(request.method(), 'GET')
    const response = await request.response()
    assert.ok(response?.ok())
    const { targetId, epoch, threadId } = await response.json()
    assert.deepEqual([targetId, epoch, threadId], ['west', 'west-epoch', 'shared'])
    const fallback = page.locator('.message.agent').filter({ hasText: '流程图暂不可用，已保留源码' })
    assert.ok(await fallback.getByRole('button', { name: '复制代码', exact: true }).isVisible())
    assert.doesNotMatch(await fallback.innerText(), /Synthetic worker unavailable/)
    assert.deepEqual([ctx.commandWrites, ctx.windowWrites, ctx.interactionWrites], [[], [], []])
  }))
