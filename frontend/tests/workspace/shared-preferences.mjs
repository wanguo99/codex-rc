import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

test('appearance: desktop and phone share settings without sharing window state', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      const { page } = ctx
      await loginWorkspace(ctx)
      const divider = page.getByRole('separator', { name: '调整会话列表宽度' })
      await divider.press('ArrowRight')
      const width = await divider.getAttribute('aria-valuenow')
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByLabel('主题', { exact: true }).selectOption('dark')
      await dialog.getByRole('slider').fill('64')
      await dialog.getByRole('tab', { name: '交互', exact: true }).click()
      const order = dialog.getByRole('combobox', { name: '计划阶段顺序' })
      assert.equal(await order.inputValue(), 'reverse')
      assert.deepEqual(await order.locator('option').allTextContents(), ['倒序', '正序', '未完成优先'])
      await order.selectOption({ label: '正序' })
      await dialog.getByRole('tab', { name: '终端', exact: true }).click()
      await dialog.getByRole('switch', { name: '系统粘贴前提示' }).uncheck()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
      await dialog.waitFor({ state: 'detached' })
      assert.deepEqual(Object.keys(personal.settings).sort(), [
        'autoInteractionPopup',
        'chatWidth',
        'confirmSystemPaste',
        'mutedSessions',
        'notifications',
        'planStageOrder',
        'pushFollowsPopup',
        'renderAllMessages',
        'sessionMenuActions',
        'sessionMenuOrder',
        'statusFields',
        'syncReading',
        'terminalPasteEnter',
        'theme',
      ])
      assert.equal(personal.settings.planStageOrder, 'forward')
      await withWorkspaceFixture(
        async (phone) => {
          phone.updateAttention(false, undefined, false)
          await loginWorkspace(phone)
          const p = phone.page
          await p.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
          await p.getByRole('button', { name: '展开导航侧栏', exact: true }).click()
          await p.getByRole('dialog', { name: '导航侧栏' }).getByRole('button', { name: '系统设置' }).click()
          const settings = p.getByRole('dialog', { name: '系统设置' })
          assert.equal(await settings.getByRole('slider').inputValue(), '64')
          await settings.getByLabel('主题', { exact: true }).selectOption('light')
          await settings.getByRole('tab', { name: '交互', exact: true }).click()
          const phoneOrder = settings.getByRole('combobox', { name: '计划阶段顺序' })
          assert.equal(await phoneOrder.inputValue(), 'forward')
          await phoneOrder.selectOption({ label: '未完成优先' })
          await settings.getByRole('tab', { name: '终端', exact: true }).click()
          assert.equal(await settings.getByRole('switch', { name: '系统粘贴前提示' }).isChecked(), false)
          await settings.getByRole('button', { name: '保存设置' }).click()
          await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
          await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
          await settings.waitFor({ state: 'detached' })
        },
        { personal, terminal: true, viewport: { width: 375, height: 720 }, hasTouch: true },
      )
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await page.waitForFunction(() => document.documentElement.dataset.theme === 'light')
      assert.equal(await divider.getAttribute('aria-valuenow'), width)
      assert.equal(personal.settings.planStageOrder, 'unfinished')
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      await dialog.getByRole('tab', { name: '交互', exact: true }).click()
      assert.equal(await order.inputValue(), 'unfinished')
      await dialog.getByRole('button', { name: '恢复默认' }).click()
      assert.equal(await order.inputValue(), 'reverse')
      assert.equal(personal.revision, 2)
    },
    { personal, terminal: true },
  )
})

test('appearance: stale dialog cannot replace another device settings', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const { page } = ctx
      const open = () => page.getByRole('button', { name: '系统设置', exact: true }).click()
      await open()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByRole('slider').fill('64')
      personal.revision = 1
      personal.settings = {
        theme: 'dark',
        chatWidth: 88,
        statusFields: [],
        renderAllMessages: false,
        autoInteractionPopup: false,
        terminalPasteEnter: false,
        confirmSystemPaste: true,
      }
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('alert').filter({ hasText: '其他设备已修改设置' }).waitFor()
      assert.equal(personal.revision, 1)
      assert.equal(personal.settings.chatWidth, 88)
      await dialog.getByRole('button', { name: '关闭设置' }).click()
      await open()
      assert.equal(await dialog.getByRole('slider').inputValue(), '88')
    },
    { personal },
  )
})
