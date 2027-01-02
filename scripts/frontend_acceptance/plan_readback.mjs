// The local API fixture reflects a synthetic H096 request into the user's transcript.
import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../../frontend/tests/fixtures/component.mjs'
import { button, draft, prepare } from '../../frontend/tests/tasks/review/workspace.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { onNextMessagePreflight } from '../../frontend/tests/workspace/message-preflight.mjs'

for (const active of [false, true]) {
  test(
    active
      ? 'W19-350/351/356 show exactly one message for the active turn'
      : 'W19-349/351/356 show exactly one message for a new turn',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const inputVersion = 'a'.repeat(64)
        const expectedTurnId = active ? 'fixture-active' : null
        ctx.controls.controlStatusOverride = { inputVersion, serialMessages: true }
        Object.assign(ctx.a, { status: active ? 'active' : 'idle', activeTurnId: expectedTurnId })
        const { page, input, toggle, plan, ready, path, writes } = await prepare(ctx)
        page.setDefaultTimeout(5000)
        await toggle.click()
        await ready.waitFor()
        const request = button(plan, '更新计划')
        assert.equal(await request.getAttribute('title'), active ? '追加消息核对进度' : '发消息整理阶段清单')
        const [response] = await Promise.all([
          page.waitForResponse(
            (r) =>
              r.request().method() === 'POST' && r.url().endsWith('/targets/east/threads/shared/messages'),
          ),
          request.click(),
        ])
        const body = response.request().postDataJSON()
        const receipt = await response.json()
        assert.deepEqual(
          [response.status(), receipt.state, receipt.operationId, body.expectedTurnId, body.inputVersion],
          [200, 'confirmed', body.operationId, expectedTurnId, inputVersion],
        )
        assert.ok(body.operationId && !body.followCurrent && !('files' in body) && !('images' in body))
        assert.ok(!body.text.includes(draft))
        const echo = page.locator('.chat .transcript .message.user').getByText(body.text, { exact: true })
        const waiting = plan.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true })
        await waiting.waitFor()
        assert.ok(await request.isDisabled())
        await request.evaluate((el) => el.click())
        await Promise.all([page.waitForResponse(path + 'details?*'), button(plan, '刷新').click()])
        await button(plan, '刷新').and(plan.locator('button:enabled')).waitFor()
        assert.ok(await waiting.isVisible())
        assert.ok(await request.isDisabled())
        await button(plan, '关闭工作计划').click()
        await echo.waitFor()
        assert.equal(await echo.count(), 1)
        assert.ok(await echo.isVisible())
        assert.equal(await echo.innerText(), body.text)
        assert.equal(await input.inputValue(), draft)
        assert.deepEqual(writes, [['POST', '/api/v2/targets/east/threads/shared/messages']])
        assert.deepEqual(ctx.commandWrites, [{ action: 'message', body }])
      }),
  )
}

test('W19-022 replacing or clearing management immediately retires a direct plan', async (t) => {
  const page = await component(t)
  const observed = await page.evaluate(async () => {
    const { useTaskNavigation } = await import('/src/features/navigation/useTaskNavigation.ts')
    const { ref, computed, effectScope } = window.Vue
    const scope = effectScope()
    try {
      return scope.run(() => {
        const current = ref({ target: 'east', epoch: 'one', threadId: 'shared' })
        const management = ref()
        let closed = 0
        const nav = useTaskNavigation({
          current,
          management,
          managedRow: computed(() => management.value?.row),
          mobile: ref(false),
          mobileChat: ref(true),
          canViewPlan: ref(true),
          prefersPlan: () => true,
          busy: () => false,
          anchor: () => null,
          sameSelection: (row) => row === current.value,
          openManagement: (row) => {
            management.value = { row }
          },
          closeManagement() {
            closed++
            management.value = undefined
          },
        })
        const snapshot = () => [
          nav.taskSection.value ?? null,
          nav.floatingPlan.value,
          nav.menuRow.value?.target ?? null,
          closed,
        ]
        nav.viewPlan(null)
        const states = [snapshot()]
        nav.backFromTask()
        states.push(snapshot())
        nav.viewPlan(null)
        management.value = { row: { ...current.value, target: 'west' } }
        states.push(snapshot())
        nav.taskSection.value = 'goal'
        nav.backFromTask()
        states.push(snapshot())
        nav.viewPlan(null)
        states.push(snapshot())
        management.value = undefined
        states.push(snapshot())
        return states
      })
    } finally {
      scope.stop()
    }
  })
  assert.deepEqual(observed, [
    ['plan', true, 'east', 0],
    [null, false, null, 1],
    [null, false, 'west', 1],
    [null, false, 'west', 1],
    ['plan', true, 'east', 1],
    [null, false, null, 1],
  ])
})

const switched = 'Plan 模式已变化，请核对后再发送。'
const stale = '该会话已有新输入或新一轮，请核对后再发送。'
const blocked = '会话状态已变化，请核对后再更新计划。'
for (const [id, reason, mode, notice] of [
  ['W19-352', 'input', 'default', stale],
  ['W19-352', 'turn', 'default', stale],
  ['W19-353/776', 'switch', 'default', switched],
  ['W19-353/776', 'switch', 'plan', switched],
  ['W19-354', 'pending', 'default', blocked],
  ['W19-354', 'pending', 'plan', blocked],
]) {
  test(id + ' ' + mode + ' preflight rejects changed ' + reason + ' without sending', () =>
    withWorkspaceFixture(async (ctx) => {
      const serial = (digit) => ({ inputVersion: digit.repeat(64), serialMessages: true })
      ctx.controls.controlStatusOverride = serial('a')
      if (notice === stale) Object.assign(ctx.a, { status: 'active', activeTurnId: 'original' })
      const { page, input, toggle, plan, ready, writes } = await prepare(ctx, { mode })
      page.setDefaultTimeout(5000)
      await toggle.click()
      await ready.waitFor()
      const request = button(plan, mode === 'plan' ? '更新方案' : '更新计划')
      assert.ok(await request.isEnabled())
      let intercepted = 0
      await onNextMessagePreflight(page, async (route) => {
        intercepted++
        if (reason === 'input') ctx.controls.controlStatusOverride = serial('b')
        else if (reason === 'turn') ctx.a.activeTurnId = 'next'
        else if (reason === 'pending') Object.assign(ctx.a, { pendingCount: 1, needsAttention: true })
        else
          Object.assign(ctx.a, {
            collaborationMode: mode === 'plan' ? 'default' : 'plan',
            modeRevision: '5'.repeat(32),
          })
        await route.fallback()
      })
      await request.click()
      const alert = plan.getByText(notice, { exact: true })
      await alert.waitFor()
      assert.ok(await alert.isVisible())
      assert.equal(intercepted, 1)
      await button(plan, '关闭工作计划').click()
      assert.deepEqual([writes, ctx.commandWrites, await input.inputValue()], [[], [], draft])
    }),
  )
}
