import assert from 'node:assert/strict'
import test from 'node:test'
import {
  button,
  current,
  endpoint,
  open,
  prior,
  receipt,
  start,
  submit,
  view,
  visible,
  workspace,
} from './update-fixture.mjs'

test('W24-637 W24-638 save a new channel and bind only a freshly checked candidate', () =>
  workspace(async ({ page, model, writes, progress }) => {
    const panel = await open(page, true)
    const channel = panel.getByLabel('更新通道')
    const check = button(panel, '立即检查')
    await visible(start(panel))
    await channel.selectOption('preview')
    assert.equal(await start(panel).count(), 0)
    model.reply = (cmd) => ({
      json: {
        ...view,
        ...cmd.settings,
        revision: cmd.operationId,
        latest: null,
        checkedAt: null,
        installable: false,
      },
    })
    await button(panel, '保存更新策略').click()
    await visible(panel.getByText('更新策略已保存'))
    assert.equal(writes()[0].settings.revision, prior)
    assert.equal(writes()[0].settings.channel, 'preview')
    assert.equal(await channel.inputValue(), 'preview')
    assert.equal(await start(panel).count(), 0)
    assert.equal(await panel.locator('a[href*="releases/tag"]').count(), 0)
    await channel.selectOption('stable')
    assert.ok(await check.isDisabled())
    await channel.selectOption('preview')
    const next = '0.2.0-rc1'
    model.reply = (cmd) => ({
      json: {
        ...view,
        operationId: cmd.operationId,
        channel: 'preview',
        revision: writes()[0].operationId,
        latest: next,
      },
    })
    await check.click()
    await visible(panel.getByText('发现新版 v' + next + ' ↗'))
    model.reply = () => ({ status: 409, json: { detail: '候选已变化' } })
    await start(panel).click()
    await visible(progress.getByText('升级失败'))
    assert.deepEqual(
      writes().map((c) => c.action),
      ['configure', 'check', 'install'],
    )
    assert.equal(writes().at(-1).target, next)
    assert.equal(await receipt(page), null)
  }))

test('W24-675 W24-682 a reload adopts a new active operation and never replays the old install', () =>
  workspace(async ({ page, model, writes, progress, calls }) => {
    const version = await open(page)
    await visible(start(version))
    const replacement = Promise.withResolvers()
    let reloaded = false
    model.reply = async () => {
      if (!reloaded) return { json: { ...view, operationId: writes()[0].operationId, state: 'queued' } }
      await replacement.promise
      return { json: { ...view, operationId: prior, state: 'verifying' } }
    }
    await start(version).click()
    await visible(progress.getByText('正在准备更新…'))
    assert.equal(await receipt(page), writes()[0].operationId)
    try {
      await page.reload({ waitUntil: 'commit' })
      reloaded = true
      await visible(progress.getByText('正在核对更新状态…'))
      assert.equal(calls.at(-1).method, 'GET')
      assert.equal(await receipt(page), writes()[0].operationId)
    } finally {
      replacement.resolve()
    }
    await visible(progress.getByText('正在校验更新包'))
    assert.equal(await receipt(page), prior)
    assert.equal(writes().length, 1)
    assert.equal(await progress.getByText('升级成功').count(), 0)
  }))

for (const scenario of ['cached', 'empty', 'new revision with identical settings']) {
  test('INT-104 W24-781 keep the latest rejected save separate from polling: ' + scenario, () =>
    workspace(
      async ({ page, calls, model, writes }) => {
        const panel = await open(page, true)
        const save = button(panel, '保存更新策略')
        const consent = panel.getByRole('checkbox', { name: /允许服务器/ })
        const channel = panel.getByLabel('更新通道')
        const period = panel.getByLabel('版本检测周期')
        const strategy = panel.getByLabel('升级操作')
        const success = panel.getByText('更新策略已保存')
        const cached = '上次检查错误'
        const failure = '策略保存被拒绝'
        const alert = panel.getByRole('alert').filter({ hasText: failure })
        const changed = scenario.startsWith('new')
        await strategy.selectOption('auto')
        await period.selectOption('weekly')
        await consent.check()
        let saved
        model.reply = (cmd) => {
          saved = {
            ...view,
            ...cmd.settings,
            revision: cmd.operationId,
            error: scenario === 'empty' ? null : cached,
          }
          return { json: saved }
        }
        await submit(save)
        await visible(success)
        await consent.check()
        model.reply = () => ({ status: 409, json: { detail: failure } })
        await submit(save)
        await visible(alert)
        const held = Promise.withResolvers()
        model.reply = async () => {
          await held.promise
          return { json: changed ? { ...saved, revision: current } : saved }
        }
        const frame = () =>
          page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
        const observe = async () => {
          try {
            const [request] = await Promise.all([
              page.waitForRequest(endpoint),
              page.clock.fastForward(30100),
            ])
            assert.equal(request.method(), 'GET')
            await frame()
            assert.ok(await alert.isVisible())
            assert.equal(await success.count(), 0)
            assert.equal(await panel.getByText(cached).count(), 0)
            assert.ok(await consent.isChecked())
          } finally {
            held.resolve()
          }
        }
        const [response] = await Promise.all([page.waitForResponse(endpoint), observe()])
        assert.equal(response.status(), 200)
        await frame()
        assert.equal(await success.count(), 0)
        assert.equal(await period.inputValue(), 'weekly')
        assert.equal(await strategy.inputValue(), 'auto')
        assert.equal(await channel.inputValue(), 'stable')
        assert.deepEqual(writes()[1].settings, { ...writes()[0].settings, revision: saved.revision })
        if (changed) {
          const reload = button(panel, '设置已变更，重新读取')
          await visible(reload)
          assert.equal(await alert.count(), 0)
          assert.equal(await save.count(), 0)
          assert.ok(await period.isDisabled())
          await reload.click()
          assert.ok(!(await consent.isChecked()))
          assert.ok(await save.isDisabled())
        } else {
          assert.ok(await alert.isVisible())
          assert.ok(await consent.isChecked())
          assert.ok(await save.isEnabled())
          assert.equal(await panel.getByText(cached).count(), saved.error ? 1 : 0)
        }
        assert.deepEqual(
          calls.map((c) => c.cmd?.action ?? c.method),
          ['GET', 'configure', 'configure', 'GET'],
        )
        assert.equal(await receipt(page), null)
      },
      { before: (page) => page.clock.install() },
    ),
  )
}
