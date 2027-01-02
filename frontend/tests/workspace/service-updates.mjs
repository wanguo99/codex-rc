import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

for (const managed of [true, false])
  test('updates: settings tabs and service policy ' + managed, async () => {
    const updates = []
    await withWorkspaceFixture(
      async (ctx) => {
        await loginWorkspace(ctx)
        const { page } = ctx
        page.setDefaultTimeout(6000)
        await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const panel = page.getByRole('dialog', { name: '系统设置' })
        await panel.getByRole('tab', { name: '更新' }).click()
        const size = await panel.boundingBox()
        assert.ok(size.width >= 820 && size.height >= 520, JSON.stringify(size))
        const tabs = panel.getByRole('tablist')
        const firstTab = tabs.getByRole('tab').first()
        const layout = await firstTab.evaluate((tab) => {
          const x = tab.getBoundingClientRect().left
          return {
            inset: x - tab.closest('[role=dialog]').getBoundingClientRect().left,
            icon: tab.querySelector('svg').getBoundingClientRect().left - x,
            border: getComputedStyle(tab).borderLeftWidth,
          }
        })
        assert.ok(layout.inset <= 14 && layout.icon <= 16, JSON.stringify(layout))
        assert.equal(layout.border, '1px')
        assert.ok(await tabs.evaluate((el) => parseFloat(getComputedStyle(el).rowGap) <= 4))
        const period = panel.getByLabel('版本检测周期')
        const strategy = panel.getByLabel('升级操作')
        await period.selectOption('weekly')
        await panel.getByRole('tab', { name: '外观' }).click()
        await panel.getByRole('tab', { name: '更新' }).click()
        assert.equal(await period.inputValue(), 'weekly')
        const save = panel.getByRole('button', { name: '保存更新策略' })
        const visibleSave = () =>
          save.evaluate((button) => {
            const box = button.getBoundingClientRect()
            return [box.top + 2, box.bottom - 2].every((y) =>
              button.contains(document.elementFromPoint(box.left + box.width / 2, y)),
            )
          })
        assert.ok(await visibleSave())
        if (managed) {
          await strategy.selectOption('auto')
          assert.ok(await save.isDisabled())
          await panel.getByRole('checkbox', { name: /允许服务器/ }).check()
        } else {
          assert.ok(await strategy.locator('option[value=auto]').isDisabled())
          await strategy.selectOption('ignore')
        }
        await save.click()
        await panel.getByText('更新策略已保存').waitFor()
        assert.equal(updates.length, 1)
        assert.equal(updates[0].action, 'configure')
        assert.equal(updates[0].settings.confirmAutomatic, managed)
        assert.equal(updates[0].settings.period, 'weekly')
        if (!managed) {
          assert.equal(await page.getByTitle('有版本更新').count(), 0)
          await period.selectOption('off')
          await save.click()
          await panel.getByText('更新策略已保存').waitFor()
        }
        const checking = panel.getByRole('button', { name: '立即检查', exact: true })
        await checking.click()
        await panel.getByText(/发现新版 v0.1.0/).waitFor()
        await page.waitForFunction(() => !document.querySelector('.policy .outline')?.disabled)
        assert.equal(updates.at(-1).action, 'check')
        assert.equal(updates.filter((x) => x.action === 'install').length, 0)
        assert.equal(await period.inputValue(), managed ? 'weekly' : 'off')
        await page.setViewportSize({ width: 320, height: 640 })
        // The workspace applies the mobile viewport on the next animation frame.
        await page.waitForFunction(
          () => document.documentElement.style.getPropertyValue('--app-height') === '640px',
        )
        assert.ok(await visibleSave())
        assert.ok(await panel.getByRole('tabpanel').evaluate((el) => el.scrollHeight <= el.clientHeight + 1))
        await panel.getByText('预览诊断信息').scrollIntoViewIfNeeded()
        assert.ok(await visibleSave())
        assert.ok(
          await firstTab.evaluate((tab) => {
            const box = tab.getBoundingClientRect()
            const icon = tab.querySelector('svg').getBoundingClientRect()
            return (
              box.width >= 44 &&
              box.height >= 44 &&
              Math.abs(box.x + box.width / 2 - icon.x - icon.width / 2) < 1
            )
          }),
        )
        const start = panel.getByRole('button', { name: '开始更新' })
        await panel.getByLabel('更新通道').selectOption('preview')
        assert.equal(await start.count(), 0)
        await panel.getByLabel('更新通道').selectOption('stable')
        if (managed) {
          await start.click()
          await page.locator('.update-float').getByText('升级成功', { exact: true }).waitFor()
          assert.equal(await page.locator('.toast').filter({ hasText: '升级成功' }).count(), 0)
          assert.equal(updates.at(-1).target, '0.1.0')
          assert.equal(updates.filter((x) => x.action === 'install').length, 1)
        } else {
          assert.equal(await start.count(), 0)
          await panel.getByText(/尚未启用托管升级/).waitFor()
        }
        assert.ok(
          await panel.locator('[role=tablist]').evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
        )
      },
      { updates, managed, terminal: true, updateOutcome: 'completed' },
    )
  })
for (const lost of [false, true])
  test('updates: checking gives feedback and only polls after submission, lost=' + lost, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        await loginWorkspace(ctx)
        await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
        await page.getByRole('button', { name: /^Codex RC v/ }).click()
        const dialog = page.getByRole('dialog', { name: '版本信息' })
        await dialog.getByRole('button', { name: '开始更新' }).waitFor()
        let posts = 0,
          reads = 0,
          operationId = ''
        await page.route('**/api/v2/admin/updates', async (route) => {
          const req = route.request()
          if (req.method() === 'POST') {
            posts++
            assert.equal(req.postDataJSON().action, 'check')
            operationId = req.postDataJSON().operationId
            if (lost) return route.abort()
          } else reads++
          return route.fulfill({
            json: {
              state: reads === 0 ? 'queued' : reads === 1 ? 'checking' : 'completed',
              operationId,
              latest: reads < 2 ? '0.1.0' : '0.2.0',
              checkedAt: 1700000000,
              managed: true,
              installable: true,
              channel: 'stable',
              error: null,
            },
          })
        })
        await dialog.getByRole('button', { name: '检查更新' }).click()
        await dialog.getByText(lost ? /正在核对检查结果/ : /正在检查更新/).waitFor({ timeout: 2500 })
        assert.equal(await dialog.getByRole('button', { name: '开始更新' }).count(), 0)
        await dialog.getByText(/正在检查更新/).waitFor({ timeout: 6000 })
        await dialog.getByText(/发现 v0.2.0/).waitFor({ timeout: 2500 })
        assert.equal(posts, 1)
        assert.equal(reads, 2)
        assert.ok(await dialog.getByRole('button', { name: '检查更新' }).isEnabled())
      },
      { updates: [] },
    )
  })

test('updates: both install entry points warn before a manual update that requires a refresh', async () => {
  const updates = []
  await withWorkspaceFixture(
    async (ctx) => {
      await loginWorkspace(ctx)
      const { page } = ctx
      await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
      await page.getByRole('button', { name: /^Codex RC v/ }).click()
      const version = page.getByRole('dialog', { name: '版本信息' })
      const warning = /保存草稿并结束内置终端中的工作，更新后刷新已打开的页面/
      const start = (dialog) => dialog.getByRole('button', { name: '开始更新', exact: true })
      await start(version).waitFor()
      assert.equal(await version.getByText(warning).count(), 0)
      await page.route(
        '**/api/v2/admin/updates',
        (route) => {
          const request = route.request().postDataJSON()
          assert.equal(request.action, 'check')
          return route.fulfill({
            status: 202,
            json: {
              operationId: request.operationId,
              state: 'completed',
              channel: 'stable',
              period: 'daily',
              strategy: 'notify',
              managed: true,
              installable: true,
              requiresRefresh: true,
              latest: '0.1.0',
              checkedAt: 1700000000,
            },
          })
        },
        { times: 1 },
      )
      await version.getByRole('button', { name: '检查更新' }).click()
      await version.getByText(warning).waitFor()
      assert.ok(await start(version).isEnabled())
      await version.getByRole('button', { name: '关闭版本信息' }).click()
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '系统设置' })
      await panel.getByRole('tab', { name: '更新' }).click()
      await panel.getByText(warning).waitFor()
      assert.ok(await start(panel).isEnabled())
      assert.equal(updates.length, 0)
      await panel.getByRole('button', { name: '立即检查' }).click()
      await panel.getByText(warning).waitFor({ state: 'detached' })
      await start(panel).waitFor()
      assert.equal(await panel.getByText(warning).count(), 0)
      assert.deepEqual(
        updates.map((request) => request.action),
        ['check'],
      )
    },
    { updates },
  )
})

test('updates: automatic local selection binds installation to the displayed commit', () =>
  withWorkspaceFixture(
    async (ctx) => {
      await loginWorkspace(ctx)
      const { page } = ctx
      await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '系统设置' })
      await panel.getByRole('tab', { name: '更新' }).click()
      assert.equal(await panel.getByLabel('软件源').count(), 0)
      await panel.getByRole('button', { name: '立即检查' }).click()
      await panel.getByText(/本地构建 v0.1.0 · bbbbbbbb/).waitFor({ timeout: 5000 })
      assert.equal(await panel.locator('a[href*="releases/tag"]').count(), 0)
      const request = page.waitForRequest(
        (req) =>
          req.url().endsWith('/admin/updates') &&
          req.method() === 'POST' &&
          req.postDataJSON().action === 'install',
      )
      await panel.getByRole('button', { name: '开始更新' }).click()
      assert.equal((await request).postDataJSON().target, 'b'.repeat(40))
    },
    { updates: [], localSource: true },
  ))

test('updates: floating progress follows a lost install response without blocking settings or replaying', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      await loginWorkspace(ctx)
      await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '系统设置' })
      await panel.getByRole('tab', { name: '更新' }).click()
      const start = panel.getByRole('button', { name: '开始更新' })
      await start.waitFor()
      await page.setViewportSize({ width: 375, height: 650 })
      let id,
        posts = 0,
        step = 0
      await page.route('**/api/v2/admin/updates', async (route) => {
        if (route.request().method() === 'POST') {
          id = route.request().postDataJSON().operationId
          posts++
          return route.abort()
        }
        const state = ['downloading', 'verifying', 'switching', 'switching', 'completed'][step]
        return route.fulfill({
          json: {
            state,
            operationId: id,
            installPhase: ['downloading', 'verifying', 'installing', 'restarting', null][step],
            downloadedBytes: 500000,
            totalBytes: 2000000,
            managed: true,
            channel: 'stable',
            strategy: 'notify',
            period: 'daily',
          },
        })
      })
      await start.click()
      const floating = page.locator('.update-float')
      await floating.getByText(/25%/).waitFor({ timeout: 6000 })
      assert.equal(await floating.locator('progress').getAttribute('value'), '25')
      await panel.getByRole('tab', { name: '外观' }).click()
      await floating.getByRole('button').click()
      await panel.getByRole('tab', { name: '更新' }).click()
      await panel.getByRole('button', { name: '更新中', exact: true }).click()
      for (const label of [/校验/, /安装/, /重启/, /升级成功/]) {
        step++
        await floating.getByText(label).waitFor({ timeout: 6000 })
      }
      assert.equal(posts, 1)
    },
    { updates: [] },
  ))

test('updates: one click, no replay through restart, rollback reports failure', async () => {
  const updates = []
  await withWorkspaceFixture(
    async (ctx) => {
      await loginWorkspace(ctx)
      const { page } = ctx
      await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
      const version = page.getByRole('button', { name: /^Codex RC v/ })
      await version.getByTitle('有版本更新', { exact: true }).waitFor({ timeout: 5000 })
      await version.click()
      const dialog = page.getByRole('dialog', { name: '版本信息' })
      const start = dialog.getByRole('button', { name: '开始更新' })
      await start.click()
      const floating = page.locator('.update-float')
      await floating.getByText(/正在准备更新/).waitFor()
      await floating.getByRole('button', { name: '收起更新进度' }).click()
      await floating.waitFor({ state: 'hidden' })
      assert.equal(await start.count(), 0)
      await dialog.getByRole('button', { name: '更新中', exact: true }).click()
      await floating.waitFor()
      await dialog.getByRole('button', { name: '关闭版本信息' }).click()
      await floating.filter({ hasText: '升级失败' }).waitFor({ timeout: 10000 })
      assert.equal(updates.length, 1)
      assert.equal(updates[0].action, 'install')
      assert.equal(updates[0].target, '0.1.0')
      assert.match(updates[0].operationId, /^[0-9a-f-]{36}$/)
    },
    { updates, updateOutcome: 'rolledBack' },
  )
})

test('updates: rejected repeat save clears success and a newer revision requires fresh consent', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      await loginWorkspace(ctx)
      await page.getByRole('button', { name: '系统设置', exact: true }).press('Enter')
      const panel = page.getByRole('dialog', { name: '系统设置' })
      await panel.getByRole('tab', { name: '更新' }).click()
      const period = panel.getByLabel('版本检测周期')
      const strategy = panel.getByLabel('升级操作')
      const consent = panel.getByRole('checkbox', { name: /允许服务器/ })
      const save = panel.getByRole('button', { name: '保存更新策略' })
      const saved = panel.getByText('更新策略已保存')
      await period.selectOption('weekly')
      await strategy.selectOption('auto')
      await consent.check()
      const writes = []
      await page.route('**/api/v2/admin/updates', async (route) => {
        const body = route.request().postDataJSON()
        writes.push(body)
        if (writes.length === 2) return route.fulfill({ status: 409, json: { detail: '模拟修订冲突' } })
        return route.fulfill({
          status: 202,
          json: {
            ...writes[0].settings,
            managed: true,
            configurable: true,
            state: 'idle',
            operationId: null,
            revision: body.operationId,
          },
        })
      })
      await save.click()
      await saved.waitFor()
      assert.ok(await save.isDisabled())
      await consent.check()
      await save.click()
      await panel.getByRole('alert').filter({ hasText: '模拟修订冲突' }).waitFor()
      assert.equal(await saved.count(), 0)
      assert.equal(await period.inputValue(), 'weekly')
      assert.equal(await strategy.inputValue(), 'auto')
      assert.ok(await consent.isChecked())
      assert.ok(await save.isEnabled())
      assert.equal(writes.length, 2)
      assert.notEqual(writes[0].operationId, writes[1].operationId)
      assert.equal(writes[1].settings.revision, writes[0].operationId)
      await panel.getByRole('button', { name: '立即检查' }).click()
      await panel.getByRole('button', { name: '设置已变更，重新读取' }).click()
      assert.ok(!(await consent.isChecked()))
      assert.ok(await save.isDisabled())
      assert.deepEqual(
        writes.map((body) => body.action),
        ['configure', 'configure', 'check'],
      )
    },
    { updates: [] },
  ))

for (const scenario of ['cached', 'empty', 'changed'])
  test('updates: INT-104 keeps the save rejection through polling, ' + scenario, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(5000)
        await page.clock.install()
        await loginWorkspace(ctx)
        await page.getByRole('button', { name: '系统设置', exact: true }).press('Enter')
        const panel = page.getByRole('dialog', { name: '系统设置' })
        await panel.getByRole('tab', { name: '更新' }).click()
        const period = panel.getByLabel('版本检测周期')
        const consent = panel.getByRole('checkbox', { name: /允许服务器/ })
        const save = panel.getByRole('button', { name: '保存更新策略' })
        await period.selectOption('weekly')
        await panel.getByLabel('升级操作').selectOption('auto')
        await consent.check()

        const path = '**/api/v2/admin/updates'
        const writes = []
        const release = Promise.withResolvers()
        let reads = 0
        const error = scenario === 'empty' ? null : '旧检查失败'
        await page.route(path, async (route) => {
          const request = route.request()
          const status = { managed: true, configurable: true, state: 'idle', operationId: null, error }
          if (request.method() === 'GET') {
            reads++
            await release.promise
            return route.fulfill({
              json: {
                ...status,
                ...writes[0].settings,
                revision: scenario === 'changed' ? 'new-revision' : writes[0].operationId,
                period: scenario === 'changed' ? 'monthly' : 'weekly',
              },
            })
          }
          const body = request.postDataJSON()
          writes.push(body)
          if (writes.length === 2 || (scenario === 'cached' && writes.length === 3))
            return route.fulfill({
              status: 409,
              json: { detail: writes.length === 2 ? '本次保存被拒' : '再次被拒' },
            })
          return route.fulfill({
            status: 202,
            json: { ...status, ...body.settings, revision: body.operationId },
          })
        })
        await save.click()
        const saved = panel.getByText('更新策略已保存')
        await saved.waitFor()
        if (error) await panel.getByText(error).waitFor()
        await consent.check()
        await save.click()
        const rejection = panel.getByRole('alert').filter({ hasText: '本次保存被拒' })
        await rejection.waitFor()
        const feedback = async () => {
          await page.evaluate(
            () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
          )
          assert.equal(await period.inputValue(), 'weekly')
          assert.equal(await panel.getByLabel('升级操作').inputValue(), 'auto')
          assert.equal(await panel.getByLabel('更新通道').inputValue(), 'stable')
          assert.ok(await consent.isChecked())
          return {
            saved: await saved.count(),
            oldCheck: await panel.getByText('旧检查失败').count(),
            alerts: await panel.getByRole('alert').allTextContents(),
          }
        }
        const refused = await feedback()
        await Promise.all([page.waitForRequest(path), page.clock.fastForward(30100)])
        const during = await feedback()
        const poll = page.waitForResponse(path)
        release.resolve()
        await (await poll).finished()
        const after = await feedback()
        const rejected = {
          saved: 0,
          oldCheck: 0,
          alerts: [`本次保存被拒（操作 ID：${writes[1].operationId}）`],
        }
        assert.deepEqual(
          { refused, during, after },
          {
            refused: rejected,
            during: rejected,
            after: scenario === 'changed' ? { saved: 0, oldCheck: 1, alerts: [] } : rejected,
          },
        )
        assert.equal(writes.length, 2)
        assert.equal(writes[1].settings.revision, writes[0].operationId)
        if (scenario === 'changed') {
          assert.ok(await period.isDisabled())
          assert.equal(await save.count(), 0)
          await panel.getByRole('button', { name: '设置已变更，重新读取' }).click()
          assert.equal(await period.inputValue(), 'monthly')
          assert.ok(!(await consent.isChecked()))
          assert.ok(await save.isDisabled())
          await consent.check()
          await save.click()
          await saved.waitFor()
          assert.equal(writes[2].settings.revision, 'new-revision')
          assert.equal(writes[2].settings.confirmAutomatic, true)
        } else {
          assert.ok(await save.isEnabled())
          if (scenario === 'cached') {
            await save.click()
            await panel.getByRole('alert').filter({ hasText: '再次被拒' }).waitFor()
            assert.deepEqual(await feedback(), {
              ...rejected,
              alerts: [`再次被拒（操作 ID：${writes[2].operationId}）`],
            })
            assert.deepEqual(writes[2].settings, writes[1].settings)
          }
        }
        assert.equal(reads, 1)
        assert.equal(writes.length, scenario === 'empty' ? 2 : 3)
        assert.ok(writes.every((body) => body.action === 'configure'))
        assert.equal(new Set(writes.map((body) => body.operationId)).size, writes.length)
      },
      { updates: [] },
    ),
  )
