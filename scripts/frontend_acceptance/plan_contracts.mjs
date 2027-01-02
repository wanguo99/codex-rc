// Focused checks for outcomes beyond the four historical W19 stops.
// Use only the isolated SFC harness and the workspace API simulator.
import assert from 'node:assert/strict'
import test from 'node:test'
import { panel } from '../../frontend/tests/tasks/panel.mjs'
import { button, draft, prepare } from '../../frontend/tests/tasks/review/workspace.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'

const settle = async (page, index, expected, result = {}) => {
  await page.waitForFunction((count) => task.reads.length >= count, index + 1)
  assert.deepEqual(await page.evaluate(() => task.reads.map((read) => read.section)), expected)
  await page.evaluate(([index, result]) => task.resolve(index, result), [index, result])
}

test('W19-027/029/030 only the captured primary title drag owns position and ends it on release', async (t) => {
  const page = await panel(t)
  page.setDefaultTimeout(5000)
  await settle(page, 0, ['plan'])
  const plan = page.locator('.plan-window')
  const heading = plan.locator('h2')
  await plan.evaluate((el) => {
    task.pointer = []
    el.addEventListener('gotpointercapture', (e) => {
      task.contact = e.pointerId
      task.pointer.push([e.pointerType, el.hasPointerCapture(e.pointerId)])
    })
    el.addEventListener('lostpointercapture', (e) => {
      if (e.pointerId === task.contact) task.pointer.push([e.pointerType, el.hasPointerCapture(e.pointerId)])
    })
  })
  const begin = async (target) => {
    const { x, y } = await target.boundingBox()
    await page.mouse.move(x + 6, y + 6)
    await page.mouse.down()
    await page.mouse.move(x - 44, y + 30, { steps: 3 })
    return { x, y }
  }
  const origin = await plan.boundingBox()
  await heading.dispatchEvent('pointerdown', { isPrimary: false, button: 0, pointerId: 9 })
  for (const target of [button(plan, '刷新'), plan.locator('.dialog-body')]) {
    await begin(target)
    await page.mouse.up()
    assert.deepEqual(await plan.boundingBox(), origin)
  }
  assert.deepEqual(await page.evaluate(() => task.pointer), [])
  const title = await begin(heading)
  await page.waitForFunction(() => task.pointer.length > 0)
  const held = await plan.boundingBox()
  assert.ok(held.x < origin.x && held.y > origin.y)
  await plan.evaluate((el) =>
    el.dispatchEvent(new PointerEvent('lostpointercapture', { pointerId: task.contact + 1 })),
  )
  await page.mouse.move(title.x - 80, title.y + 48)
  const end = await plan.boundingBox()
  assert.ok(end.x < held.x && end.y > held.y, JSON.stringify({ origin, title, held, end }))
  await page.mouse.up()
  await page.mouse.move(origin.x + 20, origin.y + 20)
  assert.deepEqual(await plan.boundingBox(), end)
  assert.deepEqual(await page.evaluate(() => task.pointer), [
    ['mouse', true],
    ['mouse', false],
  ])
  assert.deepEqual(await plan.evaluate((el) => [el.onpointermove, el.onlostpointercapture, el.ondragstart]), [
    null,
    null,
    null,
  ])
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-035/036 child keys preserve custom layout, Home on the panel resets across a goal round trip', async (t) => {
  const page = await panel(t)
  page.setDefaultTimeout(5000)
  await settle(page, 0, ['plan'])
  const plan = page.locator('.plan-window')
  const geometry = () =>
    plan.evaluate((el) => [
      el.offsetLeft,
      el.offsetTop,
      el.offsetWidth,
      el.offsetHeight,
      localStorage.getItem('rc.planSize'),
    ])
  const initial = await geometry()
  assert.equal(initial[4], null)
  await plan.press('Shift+ArrowLeft')
  await plan.press('ArrowDown')
  const custom = await geometry()
  assert.equal(custom[1], initial[1] + 24)
  assert.equal(custom[2], initial[2] + 24)
  assert.deepEqual(JSON.parse(custom[4]), [custom[2], custom[3]])
  const refresh = button(plan, '刷新')
  for (const key of ['Home', 'ArrowLeft', 'ArrowUp', 'ArrowRight', 'ArrowDown']) {
    await refresh.press(key)
    assert.ok(await refresh.evaluate((el) => el === document.activeElement))
    assert.deepEqual(await geometry(), custom)
  }
  await plan.press('Home')
  assert.deepEqual(await geometry(), initial)
  await button(plan, '创建或执行').click()
  await settle(page, 1, ['plan', 'goal'], { hasGoals: true })
  await button(page, '查看工作计划').click()
  await settle(page, 2, ['plan', 'goal', 'plan'])
  assert.deepEqual(await geometry(), initial)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

for (const [mode, revision] of [
  [null, null],
  ['plan', null],
  [null, '3'.repeat(32)],
]) {
  test(
    revision
      ? 'W19-519 known revision allows enabling Plan without a mode name'
      : mode
        ? 'W19-520 missing revision disables exiting the known discussion'
        : 'W19-520 missing mode and revision keep a disabled Plan action without a second hint',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, row, toggle, plan, ready, input, writes } = await prepare(ctx, { mode, open: false })
        page.setDefaultTimeout(5000)
        ctx.a.modeRevision = revision
        ctx.controls.controlStatusOverride = { serialMessages: true, inputVersion: 'a'.repeat(64) }
        const [response] = await Promise.all([
          page.waitForResponse(
            (r) => r.request().method() === 'GET' && r.url().endsWith('/targets/east/threads/shared/control'),
          ),
          row.click(),
        ])
        const { thread } = await response.json()
        assert.deepEqual(
          [response.status(), thread.collaborationMode, thread.modeRevision],
          [200, mode, revision],
        )
        await input.fill(draft)
        await toggle.click()
        await ready.waitFor()
        const action = button(plan, mode ? '关闭 Plan' : '开启 Plan')
        assert.ok(await action.isVisible())
        assert.equal(
          await action.getAttribute('title'),
          mode ? '退出方案讨论，切回普通模式' : '只讨论方案，不执行任务',
        )
        assert.equal(await action.isEnabled(), !!revision)
        assert.equal(await plan.locator('.plan-request').isEnabled(), !!revision)
        assert.deepEqual(
          await plan.locator('.plan-controls > [role=status]').allTextContents(),
          revision ? [] : ['请核对会话模式、待办和权限'],
        )
        assert.equal(await plan.getByText(/模式待核对|模式尚未核对/).count(), 0)
        if (!revision) await action.evaluate((el) => el.click())
        await button(plan, '关闭工作计划').click()
        assert.deepEqual([writes, ctx.commandWrites, await input.inputValue()], [[], [], draft])
      }),
  )
}

async function pendingPanel(t) {
  const page = await panel(t)
  page.setDefaultTimeout(5000)
  await page.evaluate(() => {
    task.props.requestPlan = (scope, text, signal, kind) =>
      new Promise((resolve) => {
        task.finish = resolve
        task.signal = signal
        task.writes.push(kind)
      })
  })
  return page
}

test('W19-538/539 only a settled read or send unlocks the mode switch, independently of report status', async (t) => {
  const page = await pendingPanel(t)
  const mode = button(page, '开启 Plan')
  assert.equal(await mode.count(), 0)
  await settle(page, 0, ['plan'])
  assert.ok(await mode.isEnabled())
  await button(page, '刷新').click()
  await page.getByText('正在处理…', { exact: true }).waitFor()
  assert.ok(await mode.isDisabled())
  await mode.evaluate((el) => el.click())
  assert.deepEqual(await page.evaluate(() => task.writes), [])
  await settle(page, 1, ['plan', 'plan'])
  assert.ok(await mode.isEnabled())
  const request = button(page, '生成计划')
  await request.click()
  await button(page, '正在发送…').waitFor()
  assert.ok(await mode.isDisabled())
  await mode.evaluate((el) => el.click())
  assert.deepEqual(await page.evaluate(() => task.writes), ['steps'])
  await page.evaluate(() => task.finish(''))
  await page.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true }).waitFor()
  assert.ok(await mode.isEnabled())
  assert.ok(await request.isDisabled())
  await mode.click()
  assert.deepEqual(await page.evaluate(() => task.writes), ['steps', 'mode'])
})

test('W19-357/358/359 a rejected step stays visible across both mode changes until explicit retry', async (t) => {
  const page = await pendingPanel(t)
  await settle(page, 0, ['plan'])
  const request = button(page, '生成计划')
  const message = page.getByText('合成核对失败', { exact: true })
  await request.click()
  await page.evaluate(() => task.finish('合成核对失败'))
  await message.waitFor()
  for (const mode of ['plan', 'default']) {
    await page.evaluate((collaborationMode) => task.update({ collaborationMode }), mode)
    assert.ok(await message.isVisible())
    assert.ok(await button(page, mode === 'plan' ? '生成方案' : '生成计划').isEnabled())
    assert.deepEqual(await page.evaluate(() => task.writes), ['steps'])
  }
  await request.click()
  await button(page, '正在发送…').waitFor()
  assert.equal(await message.count(), 0)
  await page.evaluate(() => task.finish(''))
  await page.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true }).waitFor()
  assert.ok(await request.isDisabled())
  await page.evaluate(() => task.update({ collaborationMode: 'plan' }))
  assert.ok(await button(page, '生成方案').isEnabled())
  await page.evaluate(() => task.update({ collaborationMode: 'default' }))
  assert.ok(await request.isEnabled())
  assert.equal(await page.locator('.plan-controls > [role=status]').count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes), ['steps', 'steps'])
  await request.click()
  await button(page, '正在发送…').waitFor()
  assert.deepEqual(
    await page.evaluate(() => {
      const active = !task.signal.aborted
      task.app.unmount()
      task.finish('')
      return [active, task.signal.aborted, task.writes]
    }),
    [true, true, ['steps', 'steps', 'steps']],
  )
})
