import assert from 'node:assert/strict'
import { test } from 'node:test'
import { withWorkspaceFixture } from '../../workspace/fixture.mjs'
import { component } from '../../fixtures/component.mjs'
import { panel } from '../panel.mjs'
import { button, draft, prepare } from './workspace.mjs'

test('W19-313/327/328/334 composer and plan report the same mode after a refusal, a switch and its dismissal', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, input, scope, path, plan, toggle, ready } = await prepare(ctx)
    const records = []
    await page.route(path + 'settings', (route) => {
      const data = route.request().postDataJSON()
      records.push(data)
      const state = records.length === 1 ? 'rejected' : 'confirmed'
      if (state === 'confirmed') {
        ctx.a.collaborationMode = data.collaborationMode
        ctx.a.modeRevision = String(records.length + 3).repeat(32)
      }
      const record = {
        ...scope,
        operationId: data.operationId,
        state,
        action: 'settings',
        updatedAt: records.length,
        reviewed: false,
      }
      ctx.commandRecords.push(record)
      return route.fulfill({ json: record })
    })
    const mode = page.getByRole('checkbox', { name: 'Plan 模式' })
    const enabled = page.locator('.composer-status .plan-mode input:enabled')
    await enabled.waitFor()
    assert.equal(await mode.isChecked(), false)
    await mode.press('Space')
    await page.getByText('未切换模式，请核对是否有活跃目标或待处理的交互。').first().waitFor()
    await enabled.waitFor()
    assert.equal(await mode.isChecked(), false)
    assert.equal(records.length, 1)
    await toggle.click()
    await ready.waitFor()
    await button(plan, '开启 Plan').click()
    const intro = page.getByText(/其他客户端也会切到 Plan/)
    await intro.waitFor()
    await button(plan, '关闭 Plan').waitFor()
    assert.ok(await mode.isChecked())
    await button(plan, '关闭工作计划').click()
    await button(page, '关闭模式提示').click()
    assert.equal(await intro.count(), 0)
    assert.ok(await mode.isChecked())
    await mode.press('Space')
    await page.locator('.composer-status input:enabled:not(:checked)').waitFor()
    await mode.press('Space')
    await page.locator('.composer-status input:enabled:checked').waitFor()
    assert.equal(await intro.count(), 0)
    assert.deepEqual(
      records.map((r) => [r.collaborationMode, r.expectedModeRevision]),
      [
        ['plan', '3'.repeat(32)],
        ['plan', '3'.repeat(32)],
        ['default', '5'.repeat(32)],
        ['plan', '6'.repeat(32)],
      ],
    )
    assert.deepEqual([ctx.commandWrites, await input.inputValue()], [[], draft])
  }))

test('W19-518 disabled controls are visible for a connected task but disappear on detach', async (t) => {
  const page = await panel(t)
  await page.evaluate(async () => {
    task.props.mode = undefined
    await task.resolve(0, {})
  })
  assert.ok(await button(page, '开启 Plan').isDisabled())
  await page.evaluate(async () => {
    await task.update({ attached: false })
    await task.resolve(1, {})
  })
  assert.equal(await page.locator('.plan-controls').count(), 0)
  assert.equal(await page.locator('.plan-tool').count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-533 a late confirmed change from another selection does not consume the first-use notice', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { usePlanMode } = await import('/src/application/commands/usePlanMode.ts')
    const { createApp, h, ref, nextTick } = window.Vue
    const scope = ref({ target: 'east', epoch: 'one', threadId: 'same' })
    const control = ref({
      thread: { modeRevision: 'one', collaborationMode: 'default', status: 'idle', flags: [] },
    })
    const writes = []
    const commands = {
      canSettings: ref(true),
      control,
      submit: (command, _, signal) => new Promise((resolve) => writes.push({ command, signal, resolve })),
    }
    let plan
    const app = createApp({
      setup() {
        plan = usePlanMode(commands, scope, () => true)
        return () => h('div')
      },
    })
    app.mount('#app')
    const old = plan.control.value
    old.toggle()
    await nextTick()
    scope.value = { target: 'west', epoch: 'two', threadId: 'same' }
    control.value.thread = { ...control.value.thread, modeRevision: 'two' }
    writes[0].resolve(true)
    await nextTick()
    old.toggle()
    await nextTick()
    const prior = [writes[0].signal.aborted, plan.notice.value, writes.length]
    plan.control.value.toggle()
    await nextTick()
    control.value.thread.collaborationMode = 'plan'
    writes[1].resolve(true)
    await nextTick()
    const firstNotice = plan.notice.value
    plan.dismissNotice()
    await nextTick()
    return [prior, writes.map((w) => w.command.expectedModeRevision), firstNotice, plan.notice.value]
  })
  assert.deepEqual(result[0], [true, '', 1])
  assert.deepEqual(result[1], ['one', 'two'])
  assert.match(result[2], /其他客户端也会切到 Plan/)
  assert.equal(result[3], '')
})

test('W19-168 legacy copy success and failure restore focus and selection without leaving the fallback field', async (t) => {
  const page = await panel(t)
  await page.evaluate(async () => {
    await task.resolve(0, {})
    Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })
  })
  const copy = button(page, '复制计划示例')
  for (const success of [true, false]) {
    const result = await copy.evaluate(async (el, success) => {
      el.focus()
      const selected = document.querySelector('.task-sample')
      const selection = getSelection()
      selection.selectAllChildren(selected)
      let field
      let captured
      document.execCommand = (command) => {
        field = document.activeElement
        captured = [
          command,
          field.readOnly,
          field.value === selected.textContent,
          field.selectionStart,
          field.selectionEnd === field.value.length,
        ]
        if (!success) throw new Error('copy unavailable')
        return true
      }
      el.click()
      await new Promise((resolve) => requestAnimationFrame(resolve))
      return [
        captured,
        !field.isConnected,
        document.activeElement === el,
        selection.toString() === selected.textContent,
      ]
    }, success)
    assert.deepEqual(result, [['copy', true, true, 0, true], true, true, true])
    assert.ok(
      await page
        .getByText(success ? '已复制，请回到对话粘贴。' : '请长按示例复制。', { exact: true })
        .isVisible(),
    )
  }
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})
