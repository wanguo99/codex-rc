// Verify the two distinct unavailable messages and their precedence under overlapping locks.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { panel } from '../../frontend/tests/tasks/panel.mjs'

const messages = ['请核对会话模式、待办和权限', '本轮结束后可请求方案']
for (const [i, mode] of ['default', 'plan'].entries()) {
  test(
    [
      i ? 'W19-774' : 'W19-347',
      engine,
      mode,
      'no request or overlapping hint while changing or reading',
    ].join(' · '),
    async (t) => {
      const page = await panel(t)
      const request = page.getByRole('button', { name: i ? '生成方案' : '生成计划', exact: true })
      const changing = page.getByRole('button', { name: '切换中…', exact: true })
      const busy = page.getByText('正在处理…', { exact: true })
      const state = async (switching, loading) => {
        assert.ok(await request.isDisabled())
        assert.equal(await changing.isVisible(), switching)
        assert.equal(await busy.isVisible(), loading)
        assert.equal(await page.getByText(messages[i], { exact: true }).isVisible(), !loading && !switching)
        assert.equal(await page.getByText(messages[1 - i], { exact: true }).count(), 0)
        await request.evaluate((node) => node.click())
        assert.deepEqual(await page.evaluate(() => task.writes), [])
      }
      const toggle = (flag) =>
        page.evaluate(async (value) => {
          task.props.mode.changing = value
          await window.Vue.nextTick()
        }, flag)
      await page.evaluate(async (mode) => {
        const { planRequestKind } = await import('/src/domain/planRequest.ts')
        const { props, resolve, update } = task
        await update({
          collaborationMode: mode,
          modeRevision: 'initial',
          status: 'active',
          activeTurnId: 'ongoing',
        })
        if (!planRequestKind({ thread: props.thread, inputVersion: mode === 'plan' ? 'verified' : null }))
          props.requestPlan = undefined
        await resolve(0, {})
      }, mode)
      await state(false, false)
      await toggle(true)
      await state(true, false)
      await toggle(false)
      await state(false, false)
      await page.getByRole('button', { name: '刷新', exact: true }).click()
      await busy.waitFor()
      await state(false, true)
      await toggle(true)
      await state(true, true)
      await page.evaluate(() => task.resolve(1, {}))
      await busy.waitFor({ state: 'detached' })
      await state(true, false)
      await toggle(false)
      await state(false, false)
      assert.deepEqual(await page.evaluate(() => task.reads.map((read) => read.section)), ['plan', 'plan'])
    },
  )
}
