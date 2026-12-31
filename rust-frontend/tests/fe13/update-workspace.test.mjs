import assert from 'node:assert/strict'
import test from 'node:test'
import {
  button,
  current,
  endpoint,
  key,
  open,
  prior,
  receipt,
  repo,
  start,
  submit,
  view,
  visible,
  workspace,
} from './update-fixture.mjs'

test('W24-613 W24-627 an incomplete local commit cannot authorize installation', () =>
  workspace(
    async ({ page, writes }) => {
      const dialog = await open(page)
      await visible(dialog.getByText(/本地构建 v0.1.0/))
      assert.equal(await start(dialog).count(), 0)
      await visible(dialog.getByText(/暂无匹配当前构建的签名更新包/))
      await button(dialog, '关闭版本信息').click()
      const panel = await open(page, true)
      await visible(panel.getByText(/本地构建 v0.1.0/))
      assert.equal(await start(panel).count(), 0)
      await visible(panel.getByText(/暂无匹配当前构建的签名更新包/))
      assert.deepEqual(writes(), [])
    },
    { initial: { ...view, source: 'local', localCommit: null } },
  ))

test('W24-669 W24-671 a different check receipt cannot publish a stale install candidate', () =>
  workspace(async ({ page, calls, writes, model }) => {
    const dialog = await open(page)
    await visible(start(dialog))
    const held = Promise.withResolvers()
    model.reply = async (cmd) => {
      if (!cmd) await held.promise
      return { json: { ...view, state: 'completed', operationId: prior, latest: '3.5.1' } }
    }
    const check = button(dialog, '检查更新')
    try {
      await submit(check)
      await visible(dialog.getByText(/正在核对检查结果|3\.5\.1/))
      assert.equal(await dialog.getByText(/3\.5\.1/).count(), 0)
      assert.ok(await dialog.getByText('正在核对检查结果…').isVisible())
      assert.ok(await check.isDisabled())
      assert.equal(await start(dialog).count(), 0)
    } finally {
      held.resolve()
    }
    await visible(dialog.getByText('未核对到本次检查，请稍后再试。'))
    assert.ok(await check.isEnabled())
    assert.equal(await start(dialog).count(), 0)
    assert.equal(await dialog.locator('a[href*="releases/tag"]').count(), 0)
    assert.deepEqual(
      calls.map((x) => x.method),
      ['GET', 'POST', 'GET'],
    )
    assert.equal(writes()[0].action, 'check')
    assert.notEqual(writes()[0].operationId, prior)
  }))

test('W24-648 W24-650 a revisioned save cannot fall back to an unversioned acknowledgement', () =>
  workspace(async ({ page, writes, model }) => {
    const panel = await open(page, true)
    const period = panel.getByLabel('版本检测周期')
    await period.selectOption('weekly')
    model.reply = (cmd) => ({ json: { ...view, ...cmd.settings, revision: null } })
    await button(panel, '保存更新策略').click()
    await visible(panel.getByRole('alert').or(panel.getByText('更新策略已保存')))
    assert.equal(await panel.getByText('更新策略已保存').count(), 0)
    assert.match(await panel.getByRole('alert').textContent(), /未核对/)
    assert.equal(await period.inputValue(), 'weekly')
    assert.equal(writes().length, 1)
    assert.equal(writes()[0].settings.revision, prior)
  }))

for (const role of ['user', 'admin']) {
  test('W24-602 W24-615 W24-655 no management permission ' + role, () =>
    workspace(
      async ({ page, calls }) => {
        const version = await open(page)
        assert.match(await version.innerText(), /当前版本 v/)
        assert.equal(await version.getByRole('link', { name: /GitHub 仓库/ }).getAttribute('href'), repo)
        assert.equal(await button(version, '检查更新').count(), 0)
        assert.equal(await start(version).count(), 0)
        await button(version, '关闭版本信息').click()
        const panel = await open(page, true)
        await visible(panel.getByRole('group', { name: '项目与反馈' }))
        assert.match(await panel.innerText(), /当前版本 v/)
        for (const name of ['恢复默认', '保存设置', '立即检查', '保存更新策略', '开始更新'])
          assert.equal(await button(panel, name).count(), 0)
        assert.equal(await panel.getByLabel('版本检测周期').count(), 0)
        assert.equal(await page.getByTitle('有版本更新').count(), 0)
        assert.equal(await receipt(page), prior)
        assert.deepEqual(calls, [])
      },
      {
        enabled: false,
        before: (page) =>
          page.addInitScript(
            ({ role, key, prior }) => {
              sessionStorage.setItem(key, prior)
              // Change only the platform role on this synthetic session. The capability stays false.
              const original = window.fetch
              window.fetch = async function (url, options) {
                const result = await original.call(this, url, options)
                if (url !== '/api/v2/auth/session') return result
                const value = await result.clone().json()
                if (value.user) value.user.platformRole = role
                return Response.json(value)
              }
            },
            { role, key, prior },
          ),
      },
    ),
  )
}

test('W24-616 W24-617 W24-631 W24-633..645 W24-648..651 W24-780 W24-781 consent and conflict', async () => {
  const initial = Promise.withResolvers()
  await workspace(
    async ({ page, writes, calls, model }) => {
      const panel = await open(page, true)
      const save = button(panel, '保存更新策略')
      const saved = panel.getByText('更新策略已保存', { exact: true })
      const check = button(panel, '立即检查')
      const period = panel.getByLabel('版本检测周期')
      const strategy = panel.getByLabel('升级操作')
      const channel = panel.getByLabel('更新通道')
      const consent = panel.getByRole('checkbox', { name: /允许服务器/ })
      try {
        await visible(panel.getByText('正在读取更新策略…'))
        await visible(panel.getByRole('group', { name: '项目与反馈' }))
        assert.equal(await save.count(), 0)
      } finally {
        initial.resolve(view)
      }
      await visible(save)
      assert.match(await panel.innerText(), /自动检查 GitHub 和本地签名包。 策略对整台服务器生效/)
      assert.match(await panel.innerText(), /发现新版时显示红点/)
      assert.equal(await period.inputValue(), 'daily')
      assert.equal(await channel.inputValue(), 'stable')
      assert.equal(await strategy.inputValue(), 'notify')
      assert.equal(await button(panel, '恢复默认').count(), 0)
      assert.equal(await button(panel, '保存设置').count(), 0)
      await visible(page.getByTitle('有版本更新'))
      await strategy.selectOption('auto')
      assert.match(await panel.innerText(), /签名版本.*自动安装并重启.*连接会中断.*退出登录后授权仍有效/)
      assert.ok(await save.isDisabled())
      await consent.check()
      assert.ok(await save.isEnabled())
      await consent.uncheck()
      assert.ok(await save.isDisabled())
      for (const option of ['weekly', 'daily', 'monthly']) {
        await consent.check()
        await period.selectOption(option)
        assert.equal(await period.inputValue(), option)
        assert.equal(await consent.isChecked(), false)
        assert.ok(await save.isDisabled())
      }
      await panel.getByRole('tab', { name: '外观' }).click()
      await panel.getByRole('tab', { name: '更新' }).click()
      assert.equal(await period.inputValue(), 'monthly')
      await consent.check()
      await period.selectOption('off')
      assert.equal(await strategy.inputValue(), 'notify')
      assert.equal(await consent.count(), 0)
      assert.ok(await strategy.locator('option[value=auto]').isDisabled())
      assert.ok(await check.isEnabled())
      assert.match(await panel.innerText(), /停止定期检查。仍可手动检查/)
      await channel.selectOption('preview')
      assert.ok(await check.isDisabled())
      assert.equal(await start(panel).count(), 0)
      assert.equal(await panel.locator('a[href*="releases/tag"]').count(), 0)
      await visible(panel.getByText('请先保存更新通道。'))
      await channel.selectOption('stable')
      assert.ok(await check.isEnabled())
      await visible(start(panel))
      await period.selectOption('weekly')
      await strategy.selectOption('auto')
      await consent.check()
      assert.deepEqual(writes(), [])
      const held = Promise.withResolvers()
      model.reply = async (cmd) => {
        await held.promise
        return { json: { ...view, ...cmd.settings, revision: cmd.operationId } }
      }
      try {
        await submit(save)
        assert.ok(await check.isDisabled())
        assert.ok(await period.isDisabled())
        assert.ok(await save.isDisabled())
        assert.ok(await start(panel).isDisabled())
      } finally {
        held.resolve()
      }
      await visible(saved)
      const [first] = writes()
      assert.equal(writes().length, 1)
      assert.equal(first.action, 'configure')
      assert.deepEqual(first.settings, {
        period: 'weekly',
        strategy: 'auto',
        channel: 'stable',
        revision: prior,
        confirmAutomatic: true,
      })
      assert.equal(await consent.isChecked(), false)
      assert.ok(await save.isDisabled())
      await consent.check()
      assert.ok(await save.isEnabled())
      assert.ok(await saved.isVisible())
      assert.equal(writes().length, 1)
      model.reply = () => ({ status: 409, json: { detail: '模拟修订冲突' } })
      await save.click()
      await visible(panel.getByRole('alert').filter({ hasText: '模拟修订冲突' }))
      assert.equal(writes().length, 2)
      assert.equal(writes()[1].settings.revision, first.operationId)
      assert.equal(await saved.count(), 0)
      assert.ok(await consent.isChecked())
      assert.equal(await period.inputValue(), 'weekly')
      assert.equal(await start(panel).count(), 0)
      await period.selectOption('monthly')
      assert.equal(await consent.isChecked(), false)
      model.reply = (cmd) => ({
        json: { ...view, operationId: cmd.operationId, revision: current, strategy: 'auto', period: 'daily' },
      })
      await check.click()
      const reload = button(panel, '设置已变更，重新读取')
      await visible(reload)
      assert.equal(await period.inputValue(), 'monthly')
      assert.ok(await period.isDisabled())
      assert.equal(await save.count(), 0)
      const before = calls.length
      await reload.click()
      assert.equal(await period.inputValue(), 'daily')
      assert.equal(await consent.isChecked(), false)
      assert.ok(await save.isDisabled())
      assert.equal(calls.length, before)
      await strategy.selectOption('ignore')
      assert.match(await panel.innerText(), /仍按周期检查，隐藏版本红点/)
      model.reply = (cmd) => ({ json: { ...view, ...cmd.settings, revision: cmd.operationId } })
      await save.click()
      await visible(saved)
      assert.equal(writes().at(-1).settings.revision, current)
      assert.equal(writes().at(-1).settings.period, 'daily')
      assert.equal(writes().at(-1).settings.strategy, 'ignore')
      assert.equal(await page.getByTitle('有版本更新').count(), 0)
      assert.ok(await check.isEnabled())
      await period.selectOption('monthly')
      assert.equal(await saved.count(), 0)
      assert.deepEqual(
        writes().map((c) => c.action),
        ['configure', 'configure', 'check', 'configure'],
      )
    },
    { initial: initial.promise },
  )
})

async function release(panel, name) {
  const link = panel.getByRole('link', { name })
  await visible(link)
  assert.equal(await link.getAttribute('href'), repo + '/releases/tag/v0.1.0')
  assert.equal(await link.getAttribute('target'), '_blank')
  assert.equal(await link.getAttribute('rel'), 'noopener noreferrer')
}

test('W24-603..611 W24-618..625 W24-629..632 W24-672 W24-694..695 candidate rendering in both panels', () =>
  workspace(
    async ({ page, calls, model, writes }) => {
      const version = await open(page)
      const stamp = await page.evaluate((n) => new Date(n * 1000).toLocaleString(), view.checkedAt)
      const versionCheck = button(version, '检查更新')
      const badge = page.getByTitle('有版本更新')
      const verifyUnavailable = async (panel, reason) => {
        await visible(panel.getByText(reason))
        assert.equal(await start(panel).count(), 0)
      }
      const unavailable = '暂无匹配当前构建的签名更新包。'
      const unmanaged = '服务器尚未启用托管升级。'
      const check = async (panel, response) => {
        model.reply = (cmd) =>
          response.status ? response : { json: { ...view, ...response, operationId: cmd.operationId } }
        const action = panel === version ? versionCheck : button(panel, '立即检查')
        const reply = page.waitForResponse(endpoint)
        await action.click()
        await reply
        await page.waitForFunction(
          () =>
            ![...document.querySelectorAll('button')].some(
              (b) => b.disabled && ['立即检查', '检查更新'].includes(b.textContent.trim()),
            ),
        )
      }
      await release(version, /发现 v0\.1\.0/)
      assert.match(await version.innerText(), /稳定版 · aaaaaaaa/)
      assert.ok((await version.innerText()).includes(stamp))
      await verifyUnavailable(version, unavailable)
      assert.ok(await badge.isVisible())
      assert.equal(calls.length, 1)
      await check(version, { channel: 'preview', checkedAt: null, latest: null, currentCommit: null })
      assert.match(await version.innerText(), /含预发布版/)
      assert.match(await version.innerText(), /尚未检查/)
      assert.doesNotMatch(await version.innerText(), /aaaaaaa|undefined|已是最新版本/)
      assert.equal(await badge.count(), 0)
      await check(version, { latest: null })
      await visible(version.getByText('已是最新版本'))
      await check(version, { error: '模拟候选异常' })
      await verifyUnavailable(version, '模拟候选异常')
      assert.equal(await version.locator('a[href*="releases/tag"]').count(), 0)
      await check(version, { status: 409, json: { detail: '模拟拒绝检查' } })
      await verifyUnavailable(version, '模拟拒绝检查')
      assert.equal(await version.getByText(/正在核对|模拟候选异常/).count(), 0)
      assert.equal(writes().length, 4)
      await check(version, { managed: false })
      await verifyUnavailable(version, unmanaged)
      await button(version, '关闭版本信息').click()
      const panel = await open(page, true)
      await release(panel, /发现新版 v0\.1\.0/)
      await verifyUnavailable(panel, unmanaged)
      assert.equal(await panel.getByText(/策略对整台服务器生效/).count(), 0)
      assert.ok(await panel.getByLabel('升级操作').locator('option[value=auto]').isDisabled())
      await check(panel, { installable: false })
      await verifyUnavailable(panel, unavailable)
      await check(panel, { latest: null })
      await visible(panel.getByText('已是最新版本'))
      assert.ok((await panel.innerText()).includes(stamp))
      await check(panel, { checkedAt: null, latest: null })
      assert.match(await panel.innerText(), /尚未检查/)
      assert.doesNotMatch(await panel.innerText(), /上次检查|已是最新版本/)
      await check(panel, { error: '模拟候选异常' })
      await verifyUnavailable(panel, '模拟候选异常')
      await check(panel, { status: 403, json: { detail: '此设备只读' } })
      await visible(panel.getByRole('alert').filter({ hasText: '此设备只读' }))
      assert.equal(await panel.locator('a[href*="releases/tag"]').count(), 0)
      await check(panel, { configurable: false })
      await visible(panel.getByText('请由服务所有者更新托管升级组件。'))
      await visible(start(panel))
      assert.equal(await panel.getByLabel('升级操作').count(), 0)
      assert.equal(await button(panel, '保存更新策略').count(), 0)
      assert.equal(writes().length, 11)
      for (const cmd of writes())
        assert.deepEqual(cmd, { action: 'check', operationId: cmd.operationId, target: null })
    },
    { initial: { ...view, installable: false } },
  ))

test('W24-617 W24-618 unsupported state reads surface a recoverable error without edit controls', () =>
  workspace(
    async ({ page, model, calls }) => {
      const panel = await open(page, true)
      await visible(panel.getByRole('alert').filter({ hasText: '未核对到本次更新' }))
      assert.equal(await panel.getByText('正在读取更新策略…').count(), 0)
      assert.equal(await button(panel, '保存更新策略').count(), 0)
      model.reply = (cmd) => ({ json: { ...view, operationId: cmd.operationId } })
      await button(panel, '立即检查').click()
      await visible(start(panel))
      assert.equal(await panel.getByRole('alert').count(), 0)
      assert.equal(calls.length, 2)
    },
    { initial: { managed: false } },
  ))

test('FE13-I114 W24-781 a rejected resubmission replaces both success and cached check feedback', () =>
  workspace(async ({ page, writes, model }) => {
    const panel = await open(page, true)
    const consent = panel.getByRole('checkbox', { name: /允许服务器/ })
    const save = button(panel, '保存更新策略')
    const strategy = panel.getByLabel('升级操作')
    const success = panel.getByText('更新策略已保存', { exact: true })
    const previous = '上次检查失败'
    await strategy.selectOption('auto')
    await consent.check()
    model.reply = (cmd) => ({
      json: { ...view, ...cmd.settings, revision: cmd.operationId, error: previous },
    })
    await save.click()
    await visible(success)
    assert.ok(await save.isDisabled())
    await consent.check()
    const [first] = writes()
    const denied = ['本次保存未获允许', '修订冲突，请重新核对']
    for (const detail of denied) {
      model.reply = () => ({ status: 409, json: { detail } })
      await submit(save)
      await visible(panel.getByRole('alert').filter({ hasText: detail }))
      assert.equal(await success.count(), 0)
      assert.equal(await panel.getByText(previous).count(), 0)
      assert.equal(await strategy.inputValue(), 'auto')
      assert.ok(await consent.isChecked())
      assert.equal(writes().at(-1).settings.revision, first.operationId)
    }
    assert.equal(await panel.getByText(denied[0]).count(), 0)
    assert.deepEqual(
      writes().map((cmd) => cmd.action),
      ['configure', 'configure', 'configure'],
    )
    assert.deepEqual(writes()[1].settings, writes()[2].settings)
    assert.equal(await receipt(page), null)
  }))
