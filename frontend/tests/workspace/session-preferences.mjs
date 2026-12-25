import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

for (const automatic of [true, false])
  test('appearance: session popup exception, default=' + automatic, async () => {
    const personal = { revision: 1, settings: { autoInteractionPopup: automatic, popupExceptions: [] } }
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, updateAttention, interactionWrites } = ctx
        updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const menu = page.getByRole('dialog', { name: '会话管理' })
        const toggle = menu.getByRole('switch', { name: automatic ? '忽略此会话弹窗' : '允许此会话弹窗' })
        const open = async () => {
          await page.getByRole('button', { name: '当前会话更多操作' }).click()
          await toggle.waitFor()
        }
        const close = () => menu.getByRole('button', { name: '关闭会话管理' }).click()
        const entry = sessionRow('项目 B')
        for (const muted of [!automatic, automatic]) {
          await entry.locator('.row-more').click()
          const panel = entry.locator('.row-quick-actions')
          await panel.getByRole('button', { name: muted ? '取消勿扰' : '勿扰', exact: true }).click()
          await entry.getByLabel('已勿扰').waitFor({ state: muted ? 'detached' : 'visible', timeout: 3000 })
          assert.equal(await panel.count(), 0)
        }
        assert.deepEqual(personal.settings.popupExceptions, [])
        await sessionRow('项目 B').locator('.thread-row').click()
        await open()
        await toggle.click()
        await menu.locator('input:checked').waitFor({ timeout: 3000 })
        await close()
        assert.deepEqual(personal.settings.popupExceptions, [{ target: 'west', threadId: 'shared' }])
        await sessionRow('项目 A').locator('.thread-row').click()
        await open()
        assert.equal(await toggle.isChecked(), false)
        await close()
        updateAttention(true)
        const stack = page.locator('.interaction-window-stack')
        const approve = stack.getByRole('button', { name: '同意本次', exact: true })
        if (automatic) {
          await sessionRow('项目 B').locator('.thread-row').click()
          await page
            .getByRole('group', { name: '待处理交互', exact: true })
            .getByText('合成审批', { exact: true })
            .waitFor({ timeout: 5000 })
          assert.equal(await approve.count(), 0)
        } else await approve.waitFor({ timeout: 5000 })
        updateAttention(false)
        await approve.waitFor({ state: 'detached' })
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '系统设置' })
        await dialog.getByRole('tab', { name: '交互', exact: true }).click()
        await dialog.getByText(/管理例外会话/).click()
        await dialog.getByText(/项目 B/).waitFor({ timeout: 3000 })
        await dialog.getByRole('button', { name: '移除', exact: true }).click()
        await dialog.getByRole('tab', { name: '通知', exact: true }).click()
        await dialog.getByRole('switch', { name: '系统推送跟随交互弹窗范围' }).check()
        await dialog.getByRole('button', { name: '保存设置' }).click()
        await dialog.getByText('已保存', { exact: true }).waitFor()
        assert.deepEqual(personal.settings.popupExceptions, [])
        assert.equal(personal.settings.pushFollowsPopup, true)
        assert.equal(interactionWrites.length, 0)
      },
      { personal },
    )
  })

test('appearance: independent status fields persist without model or quota', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByRole('tab', { name: '状态', exact: true }).click()
      for (const name of ['模型', '权限', '重置时间', '账户额度', '上下文', 'Git 分支', '连接状态']) {
        await dialog.getByRole('checkbox', { name, exact: true }).uncheck()
      }
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      assert.equal(await dialog.getByRole('tab', { name: '状态' }).getAttribute('aria-selected'), 'true')
      const permission = dialog.getByRole('checkbox', { name: '权限', exact: true })
      await permission.check()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      assert.ok(await dialog.getByRole('button', { name: '保存设置', exact: true }).isEnabled())
      await dialog.getByText('已保存', { exact: true }).waitFor({ state: 'detached', timeout: 4000 })
      assert.equal(personal.revision, 2)
      assert.ok(personal.settings.statusFields.includes('permission'))
      await permission.uncheck()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
      await dialog.waitFor({ state: 'detached' })
      assert.deepEqual(personal.settings.statusFields, ['effort', 'resetCountdown'])
      await sessionRow('项目 A').click()
      const strip = page.locator('.session-status-bar')
      await strip.locator('.quota-reset-control').filter({ hasText: '剩余' }).waitFor()
      assert.doesNotMatch(await strip.innerText(), /权限|额度|\d+:\d+/)
      assert.equal(await strip.getByRole('button', { name: /推理强度/ }).count(), 1)
    },
    { personal },
  )
})

test('chat: quota countdown fits a phone and recalculates on foreground', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, updateAttention } = ctx
    updateAttention(false, undefined, false)
    await page.setViewportSize({ width: 375, height: 750 })
    await loginWorkspace(ctx)
    const deadline = 2000000000 * 1000
    await page.clock.setFixedTime(new Date(deadline - 4800000))
    await sessionRow('项目 A').click()
    await page.locator('.status-fold').click()
    const reset = page.locator('.quota-reset-control')
    await reset.filter({ hasText: '（剩余1h 20m）' }).waitFor()
    assert.match(await reset.innerText(), /7d .* \(周[日一二三四五六]\) \d{2}:\d{2}（剩余7d 00h）/)
    assert.ok(
      await reset.evaluate(
        (el) => el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth,
      ),
    )
    await page.clock.setFixedTime(new Date(deadline))
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await reset.filter({ hasText: '（待更新）' }).waitFor()
    assert.match(await reset.innerText(), /7d .*（剩余6d 22h）/)
  })
})
