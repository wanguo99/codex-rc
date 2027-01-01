// INT-104. Do not change the current revision or edit the form after the rejected repeat.
import assert from 'node:assert/strict'
import { performance } from 'node:perf_hooks'
import test from 'node:test'
import { button, endpoint, open, receipt, view, visible, workspace } from './tests/fe13/update-fixture.mjs'

for (const name of ['cached', 'empty', 'wall']) {
  const wall = name === 'wall'
  test('INT-104 ' + name, async (t) => {
    const row = { name, pageErrors: 0, stage: 'setup' }
    t.after(() => t.diagnostic('OBS ' + JSON.stringify(row)))
    await workspace(async ({ page, calls, writes, model }) => {
      row.version = page.context().browser().version()
      page.on('pageerror', () => row.pageErrors++)
      const panel = await open(page, true)
      const consent = panel.getByRole('checkbox', { name: /允许服务器/ })
      const save = button(panel, '保存更新策略')
      const strategy = panel.getByLabel('升级操作')
      const period = panel.getByLabel('版本检测周期')
      const channel = panel.getByLabel('更新通道')
      const previous = '合成旧检查结果'
      const denied = '合成本次拒绝'
      const rejection = panel.getByRole('alert').filter({ hasText: denied })
      const success = panel.getByText('更新策略已保存', { exact: true })
      const state = async () => [
        await success.isVisible(), await rejection.isVisible(), await panel.getByText(previous).isVisible(),
      ]
      const frame = () => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
      row.stage = 'saved'
      await strategy.selectOption('auto')
      await period.selectOption('weekly')
      await consent.check()
      let stored
      model.reply = (cmd) => {
        stored = { ...view, ...cmd.settings, revision: cmd.operationId, error: name === 'empty' ? null : previous }
        return { json: stored }
      }
      await save.click()
      await visible(success)
      await consent.check()
      row.before = await state()
      row.stage = 'refusal'
      model.reply = () => ({ status: 409, json: { detail: denied } })
      const answer = page.waitForResponse(endpoint)
      await save.click()
      row.status = (await answer).status()
      const first = performance.now()
      await visible(rejection)
      row.refused = await state()
      assert.equal(row.status, 409)
      assert.deepEqual(row.refused, [false, true, false])
      const [seed, again] = writes()
      assert.notEqual(seed.operationId, again.operationId)
      assert.deepEqual(again.settings, { ...seed.settings, revision: seed.operationId })
      assert.equal(stored.revision, again.settings.revision)
      row.stage = 'auto-read'
      const held = Promise.withResolvers()
      model.reply = async (cmd) => {
        assert.equal(cmd, undefined)
        await held.promise
        return { json: stored }
      }
      const read = page.waitForResponse(endpoint, { timeout: 38000 })
      try {
        const request = page.waitForRequest(endpoint, { timeout: 36000 })
        if (!wall) await page.clock.fastForward(30100)
        assert.equal((await request).method(), 'GET')
        row.waitMs = wall ? Math.round(performance.now() - first) : null
        await frame()
        row.inFlight = await state()
        assert.equal(writes().length, 2)
      } finally {
        held.resolve()
      }
      const response = await read
      assert.equal(response.status(), 200)
      assert.equal((await response.json()).revision, again.settings.revision)
      row.sameRevision = true
      await frame()
      row.after = await state()
      row.confirmed = await consent.isChecked()
      row.unchanged = (await strategy.inputValue()) === 'auto' && (await period.inputValue()) === 'weekly' &&
        (await channel.inputValue()) === 'stable'
      row.actions = calls.map((c) => c.cmd?.action ?? c.method)
      row.installed = (await receipt(page)) !== null
      assert.deepEqual(row.actions, ['GET', 'configure', 'configure', 'GET'])
      assert.ok(row.confirmed && row.unchanged && !row.installed && row.pageErrors === 0)
      row.stage = 'complete'
    }, wall ? {} : { before: (page) => page.clock.install() })
    // The poll has no new status to show while its response is held.
    assert.equal(row.inFlight[2], false, 'Cached check error returned before H006 completed')
  })
}
