// 023 B. Extra user-visible controls, independent of the original FE13 test files.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './tests/workspace/fixture.mjs'
import { draft, prepare } from './tests/tasks/review/workspace.mjs'
import { button, current, endpoint, open, prior, receipt, submit, view, visible, workspace } from './tests/fe13/update-fixture.mjs'

function monitor(ctx, t) {
  const row = { version: ctx.page.context().browser().version(), pageErrors: 0, stage: 'start' }
  ctx.page.on('pageerror', () => row.pageErrors++)
  t.after(() => t.diagnostic('OBS ' + JSON.stringify(row)))
  return row
}

test('FE13-I113 child controls and keyboard limits', (t) =>
  withWorkspaceFixture(async (ctx) => {
    const row = monitor(ctx, t)
    Object.assign(ctx.a, { status: 'active', activeTurnId: 'current', planRevision: 'f'.repeat(64) })
    const { page, path, scope, toggle, plan, input, writes } = await prepare(ctx)
    const steps = ['completed', 'inProgress', 'pending'].map((status, i) => ({ status, step: '阶段 ' + i }))
    await page.route(path + 'details?*', (route) =>
      route.fulfill({ json: { ...scope, thread: ctx.a, plan: { turnId: 'current', steps } } }))
    await toggle.click()
    const select = plan.getByLabel('计划阶段顺序')
    await visible(select)
    const geometry = () => plan.evaluate((el) => [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight])
    row.initial = await geometry()
    row.stage = 'descendants'
    // A synthetic key can expose preventDefault without leaving a native popup open.
    const keys = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home']
    row.unconsumed = []
    for (const control of [select, button(plan, '关闭工作计划')]) {
      await control.focus()
      row.unconsumed.push(await control.evaluate((el, keys) => {
        if (el !== document.activeElement) return 0
        let count = 0
        for (const shiftKey of [false, true]) {
          for (const key of keys) {
            const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key, shiftKey })
            if (el.dispatchEvent(event)) count++
          }
        }
        return count
      }, keys))
      assert.deepEqual(await geometry(), row.initial)
    }
    assert.deepEqual(row.unconsumed, [10, 10])
    row.stage = 'panel'
    await plan.focus()
    await page.evaluate(() => {
      window.fixtureKeys = []
      window.addEventListener('keydown', (e) => {
        if (e.key.startsWith('Arrow') || e.key === 'Home') window.fixtureKeys.push(e.defaultPrevented)
      })
    })
    for (const combo of ['Shift+ArrowRight', 'Shift+ArrowUp']) {
      for (let i = 0; i < 12; i++) await page.keyboard.press(combo)
    }
    row.small = await geometry()
    assert.deepEqual(row.small.slice(2), [320, 210])
    await page.keyboard.press('Home')
    assert.deepEqual(await geometry(), row.initial)
    await page.keyboard.press('ArrowLeft')
    await page.keyboard.press('Shift+ArrowLeft')
    await page.keyboard.press('Shift+ArrowDown')
    row.modified = await geometry()
    const [x, y, w, h] = row.initial
    assert.deepEqual(row.modified, [x - 48, y, w + 24, h + 24])
    await page.keyboard.press('Home')
    assert.deepEqual(await geometry(), row.initial)
    row.prevented = await page.evaluate(() => window.fixtureKeys.filter(Boolean).length)
    assert.equal(row.prevented, 29)
    row.stage = 'focus'
    await page.keyboard.press('Escape')
    await plan.waitFor({ state: 'detached' })
    row.focus = await toggle.evaluate((el) => el === document.activeElement)
    row.draft = (await input.inputValue()) === draft
    row.writes = writes.length + ctx.commandWrites.length + ctx.lifecycleWrites.length
    assert.ok(row.draft && row.focus && row.writes === 0 && row.pageErrors === 0)
    row.stage = 'complete'
  }))

test('FE13-I114 recheck after refusal and confirmation of a replacement revision', (t) =>
  workspace(async (ctx) => {
    const { page, writes, calls, model } = ctx
    const row = monitor(ctx, t)
    const panel = await open(page, true)
    const consent = panel.getByRole('checkbox', { name: /允许服务器/ })
    const save = button(panel, '保存更新策略')
    const strategy = panel.getByLabel('升级操作')
    const period = panel.getByLabel('版本检测周期')
    const channel = panel.getByLabel('更新通道')
    const success = panel.getByText('更新策略已保存', { exact: true })
    const previous = '合成旧检查结果'
    const denied = '合成本次拒绝'
    const alert = panel.getByRole('alert').filter({ hasText: denied })
    const snapshot = async () => [
      await success.isVisible(), await alert.isVisible(), await panel.getByText(previous).isVisible(),
    ]
    row.stage = 'baseline'
    await strategy.selectOption('auto')
    await period.selectOption('weekly')
    await consent.check()
    model.reply = (cmd) => ({ json: { ...view, ...cmd.settings, revision: cmd.operationId, error: previous } })
    await submit(save)
    await visible(success)
    const [first] = writes()
    assert.equal(first.settings.revision, prior)
    await consent.check()
    row.stage = 'rejected'
    model.reply = () => ({ status: 409, json: { detail: denied } })
    await submit(save)
    await visible(alert)
    row.rejected = await snapshot()
    assert.deepEqual(row.rejected, [false, true, false])
    assert.deepEqual(writes()[1].settings, { ...first.settings, revision: first.operationId })
    assert.equal(await channel.inputValue(), 'stable')
    assert.equal(await period.inputValue(), 'weekly')
    assert.equal(await strategy.inputValue(), 'auto')
    assert.ok(await consent.isChecked())
    row.stage = 'poll'
    const held = Promise.withResolvers()
    model.reply = async (cmd) => {
      assert.equal(cmd, undefined)
      await held.promise
      return { json: { ...view, revision: current, strategy: 'auto', period: 'daily' } }
    }
    try {
      const request = page.waitForRequest(endpoint)
      await page.clock.fastForward(30100)
      row.poll = (await request).method()
      assert.equal(row.poll, 'GET')
      row.duringPoll = await snapshot()
      assert.equal(writes().length, 2)
    } finally {
      held.resolve()
    }
    row.stage = 'new-revision'
    const reload = button(panel, '设置已变更，重新读取')
    await visible(reload)
    row.changed = [await period.isDisabled(), await save.count()]
    assert.deepEqual(row.changed, [true, 0])
    await reload.click()
    assert.equal(await period.inputValue(), 'daily')
    row.beforeConsent = [await consent.isChecked(), await save.isDisabled(), writes().length]
    assert.deepEqual(row.beforeConsent, [false, true, 2])
    await consent.check()
    model.reply = (cmd) => ({ json: { ...view, ...cmd.settings, revision: cmd.operationId } })
    await submit(save)
    await visible(success)
    assert.equal(writes()[2].settings.revision, current)
    row.actions = writes().map((c) => c.action)
    row.distinct = new Set(writes().map((cmd) => cmd.operationId)).size
    row.reads = calls.filter((c) => c.method === 'GET').length
    row.install = (await receipt(page)) !== null
    assert.deepEqual(row.actions, ['configure', 'configure', 'configure'])
    assert.equal(row.distinct, 3)
    assert.equal(row.reads, 2)
    assert.equal(row.install, false)
    assert.equal(row.pageErrors, 0)
    row.stage = 'complete'
  }, { before: (page) => page.clock.install() }))
