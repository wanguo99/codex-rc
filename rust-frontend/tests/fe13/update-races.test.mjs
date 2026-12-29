import assert from 'node:assert/strict'
import test from 'node:test'
import { button, open, prior, receipt, start, view, visible, workspace } from './update-fixture.mjs'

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
